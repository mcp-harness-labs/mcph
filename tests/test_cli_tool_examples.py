"""Direct examples and live inspector profiles against an in-memory MCP server."""

import asyncio
import json

import pytest
import yaml
from fastmcp import FastMCP
from fastmcp.client.transports import FastMCPTransport
from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import Middleware
from mcp import types as mcp_types
from mcp.client.session import ClientSession
from mcp.shared.exceptions import MCPError
from typer.testing import CliRunner

from mcph import mcp_client
from mcph.cli import app


@pytest.fixture
def demo(tmp_path, monkeypatch):
    config_dir = tmp_path / "project"
    config_dir.mkdir()
    config = config_dir / "mcph.yaml"
    config.write_text(
        "servers:\n  - name: inventory\n    transport: stdio\n    command: ignored\n"
        "    examples: examples.yaml\n",
        encoding="utf-8",
    )
    examples = config_dir / "examples.yaml"
    methods = []
    inputs = []
    connections = []

    class Recorder(Middleware):
        async def on_request(self, context, call_next):
            methods.append(context.method)
            return await call_next(context)

    server = FastMCP("inventory-demo", middleware=[Recorder()])

    @server.tool
    def lookup(item_id: str) -> dict:
        inputs.append(item_id)
        if item_id == "missing":
            raise ToolError("Item not found")
        return {"item": {"id": item_id, "status": "available", "timestamp": "ignored"}}

    @server.tool
    def other() -> str:
        return "not profiled"

    def transport(**kwargs):
        assert kwargs["cwd"] == str(config_dir)
        connections.append(1)
        return FastMCPTransport(server)

    monkeypatch.setattr(mcp_client, "StdioTransport", transport)

    def run(*args):
        return CliRunner().invoke(app, ["-c", str(config), "server", *args])

    return run, examples, inputs, methods, connections


def _case(name, item_id, *, expect=None, profile=False):
    case = {"name": name, "tool": "lookup", "arguments": {"item_id": item_id}}
    if expect is not None:
        case["expect"] = expect
    if profile:
        case["profile"] = True
    return case


def _write(path, *cases):
    path.write_text(yaml.safe_dump({"examples": list(cases)}, sort_keys=False), encoding="utf-8")


def test_check_uses_config_relative_to_project_and_checks_tool_errors(demo):
    run, file, inputs, methods, connections = demo
    _write(file, _case("found", "SKU-123", expect={"structured_content": {"item": {"status": "available"}}}),
           _case("not-found", "missing", expect={"is_error": True}))

    result = run("example", "check", "inventory")

    assert result.exit_code == 0, result.output
    assert "PASS   found (lookup)" in result.output
    assert "PASS   not-found (lookup)" in result.output
    assert inputs == ["SKU-123", "missing"]
    assert methods.count("tools/call") == 2
    assert "tools/list" not in methods
    assert connections == [1]


def test_check_reports_mismatch_and_honors_file_override(demo, tmp_path):
    run, _, inputs, _, _ = demo
    override = tmp_path / "override.yaml"
    _write(override, _case("wrong-status", "SKU-123", expect={"structured_content": {"item": {"status": "sold"}}}))

    result = run("example", "check", "inventory", "--file", str(override))

    assert result.exit_code == 1
    assert "wrong-status (lookup): structuredContent.item.status" in result.output
    assert "sold" not in result.output
    assert inputs == ["SKU-123"]


def test_check_validates_all_assertions_before_connecting(demo):
    run, file, inputs, _, connections = demo
    _write(file, _case("found", "SKU-123", expect={"is_error": False}), _case("unasserted", "SKU-456"))

    result = run("example", "check", "inventory")

    assert result.exit_code == 2
    assert "'unasserted' needs an `expect` block" in result.output
    assert inputs == connections == []


def test_protocol_error_does_not_satisfy_expected_tool_error(demo, monkeypatch):
    run, file, inputs, _, _ = demo
    send_request = ClientSession.send_request

    async def with_protocol_error(self, request, *args, **kwargs):
        if isinstance(request, mcp_types.CallToolRequest) and request.params.arguments == {"item_id": "protocol"}:
            raise MCPError(code=-32601, message="DETAIL NOT FOR STDOUT")
        return await send_request(self, request, *args, **kwargs)

    monkeypatch.setattr(ClientSession, "send_request", with_protocol_error)
    _write(file, _case("bad-rpc", "protocol", expect={"is_error": True}),
           _case("found", "SKU-123", expect={"is_error": False}))

    result = run("example", "check", "inventory")

    assert result.exit_code == 1
    assert "ERROR  bad-rpc (lookup): MCP request error (code -32601)" in result.output
    assert "DETAIL NOT FOR STDOUT" not in result.output
    assert "PASS   found (lookup)" in result.output
    assert inputs == ["SKU-123"]


def test_check_times_out_a_call_and_does_not_retry_it(demo, monkeypatch):
    run, file, inputs, methods, _ = demo
    send_request = ClientSession.send_request
    attempts = []

    async def delay_request(self, request, *args, **kwargs):
        if isinstance(request, mcp_types.CallToolRequest) and request.params.arguments == {"item_id": "slow"}:
            attempts.append(1)
            await asyncio.Future()  # Only cancellation can finish this request.
        return await send_request(self, request, *args, **kwargs)

    monkeypatch.setattr(ClientSession, "send_request", delay_request)
    _write(file, _case("slow", "slow", expect={"is_error": False}),
           _case("found", "SKU-123", expect={"is_error": False}))

    result = run("example", "check", "inventory", "--timeout", "0.5")

    assert result.exit_code == 1
    assert "ERROR  slow (lookup): timed out after 0.5 s" in result.output
    assert "PASS   found (lookup)" in result.output
    assert attempts == [1]
    assert inputs == ["SKU-123"]
    assert "tools/list" not in methods


def test_capture_ignores_assertions_preserves_error_results_and_preflights_all_paths(demo, tmp_path):
    run, file, inputs, _, connections = demo
    _write(file, _case("found", "SKU-123"), _case("not-found", "missing", expect={"is_error": False}))
    output = tmp_path / "capture"

    result = run("example", "capture", "inventory", "--output-dir", str(output))

    assert result.exit_code == 0, result.output
    found = json.loads((output / "found.json").read_bytes())
    assert found["request"] == {"method": "tools/call", "params": {"name": "lookup", "arguments": {"item_id": "SKU-123"}}}
    assert found["result"]["structuredContent"]["item"]["id"] == "SKU-123"
    not_found = (output / "not-found.json").read_bytes()
    assert json.loads(not_found)["result"]["isError"] is True
    (output / "found.json").unlink()

    result = run("example", "capture", "inventory", "--output-dir", str(output))

    assert result.exit_code == 2
    assert "not-found.json already exists" in result.output
    assert inputs == ["SKU-123", "missing"]
    assert connections == [1]
    assert not (output / "found.json").exists()
    assert (output / "not-found.json").read_bytes() == not_found


def test_capture_force_replaces_results_but_keeps_previous_capture_when_call_fails(demo, tmp_path, monkeypatch):
    run, file, _, _, _ = demo
    output = tmp_path / "captures"
    _write(file, _case("kept", "SKU-123"), _case("replaced", "SKU-456"))
    args = ("example", "capture", "inventory", "--output-dir", str(output))
    assert run(*args).exit_code == 0
    previous = (output / "kept.json").read_bytes()
    send_request = ClientSession.send_request

    async def fail_one_call(self, request, *args, **kwargs):
        if isinstance(request, mcp_types.CallToolRequest) and request.params.arguments == {"item_id": "protocol-error"}:
            raise MCPError(code=-32601, message="tool not found")
        return await send_request(self, request, *args, **kwargs)

    monkeypatch.setattr(ClientSession, "send_request", fail_one_call)
    _write(file, _case("kept", "protocol-error"), _case("replaced", "SKU-789"), _case("new", "SKU-001"))
    result = run(*args, "--force")

    assert result.exit_code == 1, result.output
    assert "ERROR  kept" in result.output
    assert (output / "kept.json").read_bytes() == previous
    assert json.loads((output / "replaced.json").read_bytes())["result"]["structuredContent"]["item"]["id"] == "SKU-789"
    assert (output / "new.json").is_file()


def test_text_profile_runs_only_opted_in_cases_in_the_inspection_session(demo):
    run, file, inputs, methods, connections = demo
    _write(file, _case("sample", "SKU-123", expect={"structured_content": {"unasserted": True}}, profile=True),
           _case("regression-only", "SKU-456", expect={"is_error": False}),
           _case("sample-failed", "missing", expect={"is_error": False}, profile=True))

    result = run("inspect", "inventory", "--profile")

    assert result.exit_code == 0, result.output
    assert "Token Profile:" in result.output
    tool_blocks = result.output.strip().split("\n\n")
    lookup = next(block for block in tool_blocks if ". lookup " in block)
    assert "reply tokens (1 of 2 samples)" in lookup.splitlines()[0]
    assert "├─ input_schema:" in lookup
    assert "├─ reply:        sample: ~" in lookup and "tokens," in lookup and "bytes," in lookup
    assert "└─ reply:        sample-failed: FAILED — tool returned isError: true" in lookup
    other = next(block for block in tool_blocks if ". other " in block)
    assert "└─ input_schema:" in other
    assert "reply:" not in other
    assert "Response Profile" not in result.output
    assert "regression-only" not in result.output
    assert methods.count("tools/list") == 1
    assert methods.count("tools/call") == 2
    assert methods.index("tools/list") < methods.index("tools/call")
    assert inputs == ["SKU-123", "missing"]
    assert connections == [1]


def test_profile_examples_file_overrides_named_servers_configured_examples(demo, tmp_path):
    run, configured, inputs, _, _ = demo
    configured.write_text("invalid: [", encoding="utf-8")
    override = tmp_path / "override.yaml"
    _write(override, _case(
        "override-sample", "SKU-123", expect={"structured_content": {"item": {"id": "SKU-123"}}}, profile=True,
    ))

    result = run("inspect", "inventory", "--profile", "--examples-file", str(override))

    assert result.exit_code == 0, result.output
    assert "override-sample: ~" in result.output
    assert inputs == ["SKU-123"]


@pytest.mark.parametrize("args", [
    ("inventory",),
    ("inventory", "--metrics"),
    ("inventory", "--profile", "--json"),
    ("inventory", "--profile", "--schema"),
    ("gateway", "--profile"),
], ids=["no-profile", "metrics-no-profile", "json", "schema", "gateway"])
def test_examples_file_requires_single_server_text_or_metrics_profile(demo, args):
    run, file, inputs, _, connections = demo

    result = run("inspect", *args, "--examples-file", str(file))

    assert result.exit_code == 2, result.output
    assert "--examples-file requires --profile in text or metrics output for a single server" in result.stderr
    assert inputs == connections == []


@pytest.mark.parametrize(("estimates", "suffix"), [
    ({"SKU-123": 0}, " + ~0 reply tokens"),
    ({"SKU-123": 6, "SKU-456": 14}, " + ~10 reply tokens (avg of 2)"),
    ({"SKU-123": 6, "SKU-456": 14, "SKU-789": None}, " + ~10 reply tokens (avg of 2 of 3 samples)"),
    ({"SKU-123": None}, " + reply tokens unavailable"),
])
def test_profile_tool_header_summarizes_only_available_reply_estimates(demo, monkeypatch, estimates, suffix):
    run, file, _, _, _ = demo
    _write(file, *(_case(sku, sku, expect={"is_error": False}, profile=True) for sku in estimates))
    monkeypatch.setattr(
        "mcph.cli.estimate_reply_tokens", lambda result: estimates[result["structuredContent"]["item"]["id"]],
    )

    static = run("inspect", "gateway", "--profile")
    live = run("inspect", "inventory", "--profile")

    assert static.exit_code == live.exit_code == 0
    static_header = next(line for line in static.output.splitlines() if ". lookup " in line)
    live_header = next(line for line in live.output.splitlines() if ". lookup " in line)
    assert live_header == static_header + suffix


@pytest.mark.parametrize("args", [
    ("inventory",),
    ("inventory", "--profile", "--json"),
    ("inventory", "--profile", "--schema"),
    ("gateway", "--profile"),
    ("inventory", "--metrics"),
    ("gateway", "--metrics", "--profile"),
])
def test_metadata_inspection_does_not_read_or_execute_examples(demo, args):
    run, file, inputs, methods, _ = demo
    file.write_text("invalid: [", encoding="utf-8")

    result = run("inspect", *args)

    assert result.exit_code == 0, result.output
    assert "reply:" not in result.output
    assert "tools/list" in methods
    assert "tools/call" not in methods
    assert inputs == []


@pytest.mark.parametrize("flag", ["--json", "--schema"])
def test_metrics_rejects_other_export_formats_before_connecting(demo, flag):
    run, _, _, _, connections = demo

    result = run("inspect", "inventory", "--metrics", flag)

    assert result.exit_code == 2
    assert result.stdout == ""
    assert "--metrics cannot be combined with --json or --schema" in result.stderr
    assert not connections


def test_metrics_profile_sums_selected_examples_and_groups_metrics_by_tool(demo, tmp_path, monkeypatch):
    run, configured, inputs, _, connections = demo
    configured.write_text("invalid: [", encoding="utf-8")
    override = tmp_path / "override.yaml"
    success = {"is_error": False}
    _write(override, _case("first", "SKU-123", expect=success, profile=True),
           _case("second", "SKU-456", expect=success, profile=True), _case("skip", "SKU-789"))
    estimates = {"SKU-123": 6, "SKU-456": 14}
    monkeypatch.setattr(
        "mcph.cli.estimate_reply_tokens", lambda result: estimates[result["structuredContent"]["item"]["id"]],
    )

    static = run("inspect", "inventory", "--metrics")
    live = run("inspect", "inventory", "--metrics", "--profile", "--examples-file", str(override))

    assert static.exit_code == live.exit_code == 0, live.output
    count, total, lookup, other = static.stdout.splitlines()
    assert count == "mcp_tools_count 2"
    assert total.startswith("mcp_tools_definition_tokens ")
    assert lookup.startswith("mcp_tool_lookup_definition_tokens ")
    assert other.startswith("mcp_tool_other_definition_tokens ")
    assert live.stdout.splitlines() == [count, total, "mcp_profiled_reply_tokens 20", lookup,
                                       "mcp_tool_lookup_reply_tokens 20", other]
    assert not live.stderr
    assert inputs == ["SKU-123", "SKU-456"]
    assert connections == [1, 1]


@pytest.mark.parametrize("incomplete_sku", ["missing", "no-estimate"])
def test_metrics_profile_omits_incomplete_totals_and_warns_on_stderr(demo, monkeypatch, incomplete_sku):
    run, file, _, _, _ = demo
    success = {"is_error": False}
    _write(file, _case("complete", "SKU-123", expect=success, profile=True),
           _case("incomplete", incomplete_sku, expect=success, profile=True),
           {"name": "other-complete", "tool": "other", "expect": success, "profile": True})

    def estimate(result):
        item = result.get("structuredContent", {}).get("item", {})
        return None if item.get("id") == "no-estimate" else 5

    monkeypatch.setattr("mcph.cli.estimate_reply_tokens", estimate)

    result = run("inspect", "inventory", "--metrics", "--profile")

    assert result.exit_code == 0, result.output
    assert "mcp_tool_lookup_definition_tokens " in result.stdout
    assert "mcp_tool_lookup_reply_tokens" not in result.stdout
    assert "mcp_profiled_reply_tokens" not in result.stdout
    assert "mcp_tool_other_reply_tokens 5\n" in result.stdout
    assert "Warning: Incomplete reply profile for tool 'lookup'" in result.stderr
    assert "Warning" not in result.stdout


def test_metrics_profile_with_no_marked_examples_matches_static_metrics(demo):
    run, file, inputs, _, _ = demo
    _write(file, _case("not-profiled", "SKU-123"))

    static = run("inspect", "inventory", "--metrics")
    live = run("inspect", "inventory", "--metrics", "--profile")

    assert live.exit_code == static.exit_code == 0, live.output
    assert live.stdout == static.stdout
    assert not live.stderr
    assert not inputs
