"""A pre-flight estimate inspects tools, but never executes an eval."""

import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

from mcph import cli
from mcph.eval import estimate
from mcph.mcp_client import DEFAULT_TIMEOUT_SECONDS, ServerError, ServerSnapshot, ToolInfo
from mcph.tokens import estimate_tool_tokens


runner = CliRunner()


def project(tmp_path: Path, *, gateway: bool = False) -> Path:
    (tmp_path / "suite.yaml").write_text(
        """rubrics:
  useful:
    criteria: [{id: good, question: 'Is it good?'}]
tasks:
  - {id: a, prompt: Check A, rubrics: [useful], repeat: 3}
  - {id: b, prompt: Check B}
"""
    )
    servers = "  - {name: orders, transport: stdio, command: python}\n"
    if gateway:
        servers += "  - {name: billing, transport: stdio, command: python}\n"
    config = tmp_path / "mcph.yaml"
    config.write_text(
        "servers:\n" + servers +
        "agents:\n  local: {command: [python, '{mcp_config}']}\n"
        "eval:\n"
        "  judges:\n    review: {command: [python, '{prompt}'], samples: 2}\n"
        "  judge: review\n"
        "  suites:\n    - name: shopping\n      path: suite.yaml\n"
        f"      target: {'gateway' if gateway else 'orders'}\n"
        "      runner: local\n      repeat: 2\n"
    )
    return config


def snapshots(monkeypatch):
    seen = []

    async def inspect(server, *, cwd, timeout):
        seen.append((server.name, cwd, timeout))
        tool = ToolInfo("find", "Find an order", input_schema={"type": "object", "properties": {"id": {"type": "string"}}})
        return ServerSnapshot(server.name, "1", "2024-11-05", 0.1, (tool,))

    monkeypatch.setattr(estimate, "snapshot_server", inspect)
    monkeypatch.setattr(cli, "run_plan", lambda *a, **k: pytest.fail("agent or judge ran"))
    return seen


def test_estimate_inspects_current_tools_and_counts_task_repeats_and_judge_samples(tmp_path, monkeypatch):
    config = project(tmp_path)
    seen = snapshots(monkeypatch)

    result = runner.invoke(cli.app, ["-c", str(config), "eval", "estimate", "shopping"])

    assert result.exit_code == 0, result.output
    assert "5 runs" in result.output  # 3 repeats for a, 2 for b
    assert "up to 6 judgments by review" in result.output  # a: 3 runs x 1 rubric x 2 samples
    assert "5 runs, 2 tasks, ~" in result.output
    assert "orders: 1 tool, ~" in result.output
    assert "not billed tokens" in result.output
    assert "no USD forecast" in result.output
    assert result.output.rstrip().endswith("To tune this plan, use `mcph eval run --dry-run` with the run options.")
    assert seen == [("orders", tmp_path, DEFAULT_TIMEOUT_SECONDS)]
    assert not (tmp_path / ".mcph").exists()


def test_estimate_has_no_tuning_options(tmp_path):
    config = project(tmp_path)

    result = runner.invoke(cli.app, ["-c", str(config), "eval", "estimate", "--repeat", "4"])

    assert result.exit_code == 2
    assert "No such option: --repeat" in re.sub(r"\x1b\[[0-9;]*m", "", result.output)


def test_dry_run_uses_same_plan_and_does_not_write_a_report(tmp_path, monkeypatch):
    config = project(tmp_path)
    seen = snapshots(monkeypatch)

    result = runner.invoke(cli.app, ["-c", str(config), "eval", "run", "shopping", "--dry-run", "--task", "b", "--repeat", "4", "--no-judge", "--timeout", "3"])

    assert result.exit_code == 0, result.output
    assert "4 runs" in result.output
    assert "4 runs, 1 task" in result.output
    assert "judgment by" not in result.output
    assert seen == [("orders", tmp_path, 3.0)]
    assert "To tune this plan" not in result.output
    assert not (tmp_path / ".mcph").exists()


def test_agent_override_expands_cells_without_reinspecting_the_same_target(tmp_path, monkeypatch):
    config = project(tmp_path)
    config.write_text(config.read_text().replace(
        "local: {command: [python, '{mcp_config}']}",
        "local: {command: [python, '{mcp_config}']}\n  other: {command: [python, '{mcp_config}']}",
    ))
    seen = snapshots(monkeypatch)

    result = runner.invoke(cli.app, ["-c", str(config), "eval", "run", "--dry-run", "--agent", "local,other"])

    assert result.exit_code == 0, result.output
    assert "10 runs" in result.output
    assert "shopping / local/orders: 5 runs" in result.output
    assert "shopping / other/orders: 5 runs" in result.output
    assert "up to 12 judgments by review" in result.output
    assert len(seen) == 1


def test_gateway_schema_uses_client_visible_names_and_inspects_upstreams_once(tmp_path, monkeypatch):
    config = project(tmp_path, gateway=True)
    config.write_text(config.read_text().replace("      target: gateway", "      matrix:\n        target: [orders, gateway]"))
    seen = snapshots(monkeypatch)

    result = runner.invoke(cli.app, ["-c", str(config), "eval", "estimate"])

    assert result.exit_code == 0, result.output
    assert [entry[0] for entry in seen] == ["orders", "billing"]
    single = estimate_tool_tokens("find", "Find an order", {"type": "object", "properties": {"id": {"type": "string"}}})
    gateway = estimate_tool_tokens("orders_find", "Find an order", {"type": "object", "properties": {"id": {"type": "string"}}}) + estimate_tool_tokens(
        "billing_find", "Find an order", {"type": "object", "properties": {"id": {"type": "string"}}}
    )
    assert f"orders: 1 tool, ~{single} schema tokens" in result.output
    assert f"gateway: 2 tools, ~{gateway} schema tokens" in result.output


@pytest.mark.parametrize("stderr_tail", ["", "startup failed on the server"])
def test_failed_inspection_is_an_error_and_never_prints_an_incomplete_estimate(tmp_path, monkeypatch, stderr_tail):
    config = project(tmp_path)

    async def broken(*args, **kwargs):
        raise ServerError("server did not answer", stderr_tail)

    monkeypatch.setattr(estimate, "snapshot_server", broken)
    result = runner.invoke(cli.app, ["-c", str(config), "eval", "estimate"])

    assert result.exit_code == 2
    assert "could not inspect eval targets: orders: server did not answer" in result.output
    if stderr_tail:
        assert stderr_tail in result.output
    assert "Planned cells" not in result.output


def test_unknown_suite_is_an_error_before_server_inspection(tmp_path, monkeypatch):
    config = project(tmp_path)
    seen = snapshots(monkeypatch)

    result = runner.invoke(cli.app, ["-c", str(config), "eval", "estimate", "unknown"])

    assert result.exit_code == 2
    assert "no suite named 'unknown'" in result.output
    assert seen == []


@pytest.mark.parametrize("flag", [["--trace", "suite.yaml"], ["--report", "out.json"], ["--junit", "out.xml"]])
def test_dry_run_rejects_trace_and_output_flags(tmp_path, flag):
    config = project(tmp_path)

    if flag[0] == "--trace":
        flag = ["--trace", str(tmp_path / "suite.yaml")]
    result = runner.invoke(cli.app, ["-c", str(config), "eval", "run", "--dry-run", *flag])

    assert result.exit_code == 2
    assert "--dry-run cannot be used with" in result.output


def test_inspection_timeout_only_applies_to_dry_run(tmp_path):
    config = project(tmp_path)

    result = runner.invoke(cli.app, ["-c", str(config), "eval", "run", "--timeout", "2"])

    assert result.exit_code == 2
    assert "--timeout: only for server inspection with --dry-run" in result.output


def test_estimate_replay_does_not_start_unused_servers(tmp_path, monkeypatch):
    config = project(tmp_path)
    data = config.read_text().replace("local: {command: [python, '{mcp_config}']}", "local: {preset: replay}")
    config.write_text(data)
    seen = snapshots(monkeypatch)

    result = runner.invoke(cli.app, ["-c", str(config), "eval", "estimate"])

    assert result.exit_code == 0, result.output
    assert "No live targets to inspect (replay only)" in result.output
    assert seen == []
