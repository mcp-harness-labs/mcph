"""Redacted eval results and run plans carry numbers and keyed IDs, never names or text."""

import json
from pathlib import Path

import pytest
from jsonschema import validate
from typer.testing import CliRunner

from mcph import cli
from mcph.eval import estimate
from mcph.mcp_client import ServerSnapshot, ToolInfo
from mcph.telemetry import KEY_ENV, eval_estimate_telemetry_json_schema, eval_telemetry_json_schema

runner = CliRunner()
KEY = "12" * 32


def invoke(args, *, key=KEY):
    return runner.invoke(cli.app, args, env={KEY_ENV: key})


def payload(result, schema):
    assert result.exit_code == 0, (result.output, result.exception)
    value = json.loads(result.stdout)
    validate(value, schema())
    assert "private-" not in result.stdout
    return value


def check(name, verdict, *, score=None, cost=None, cached=False):
    entry = {"id": name, "verdict": verdict}
    if verdict == "fail":
        entry["problems"] = ["private-problem"]
    if score is not None:
        entry |= {
            "score": score,
            "rubric": {"hash": "private-hash"},
            "judge": {"name": "private-judge", "kind": "claude", "prompt_version": 1, "samples": 1, "cached": cached},
            "criteria": [{"id": "private-criterion", "weight": 1, "verdict": "met", "evidence": "private-evidence"}],
        }
        if cost is not None:
            entry["judge"]["cost_usd"] = cost
    return entry


def trace(repeat, checks, *, cost):
    usage = {"source": "cli", "input_tokens": 10, "output_tokens": 5}
    if cost is not None:
        usage |= {"cost_usd": cost, "cost_source": "cli_reported"}
    return {
        "trace": "private-trace.jsonl", "session_id": "private-session", "started": "2026-12-01T00:00:00Z",
        "duration_ms": 1, "suite": "private-suite", "task": "private-task", "cell": "private-cell", "repeat": repeat,
        "passed": True, "counts": {}, "settings": {}, "checks": checks,
        "run": {"prompt": "private-prompt", "command": ["private-command"], "duration_ms": 1,
                "answer": "private-answer", "usage": usage},
    }


def report(tmp_path: Path, *, second_cost: float | None = 0.25) -> Path:
    path = tmp_path / "report.json"
    path.write_text(json.dumps({
        "schema_version": 1, "mcph_version": "1.2.1", "created": "2026-12-01T00:00:00Z", "passed": False,
        "cells": [{"suite": "private-suite", "id": "private-cell", "runner": "private-runner", "target": "private-target"}],
        "outcomes": [{
            "suite": "private-suite", "task": "private-task", "cell": "private-cell", "runs": 2, "runs_passed": 1,
            "pass_rate": 0.5, "pass_k": False, "required": 1, "passed": False,
            "scores": [{"rubric": "private-rubric", "scored": 2, "mean": 0.75}],
        }],
        "summary": {"traces": 2, "failed_traces": 1, "checks": {}},
        "results": [
            trace(1, [check("rubric.private-rubric", "pass", score=1, cost=0.5)], cost=0.25),
            trace(2, [check("private-check", "fail"), check("rubric.private-rubric", "pass", score=0.5, cached=True)],
                  cost=second_cost),
        ],
    }))
    return path


def export(path: Path, *extra: str):
    return invoke(["eval", "report", "print", str(path), "--json", "--redact", *extra])


def test_report_export_keeps_results_and_totals_without_text(tmp_path):
    lookup = tmp_path / "names.json"

    value = payload(export(report(tmp_path), "--local-lookup", str(lookup)), eval_telemetry_json_schema)

    outcome, = value["outcomes"]
    score, = outcome["scores"]
    failed, = outcome["failed_checks"]
    assert (outcome["runs"], outcome["runs_passed"], outcome["passed"]) == (2, 1, False)
    assert (score["scored"], score["mean"], failed["runs"]) == (2, 0.75, 1)
    assert outcome["agent_cost_usd"] == 0.5
    assert outcome["judge_cost_usd"] == 0.5  # the reused judgment costs nothing
    assert (outcome["input_tokens"], outcome["output_tokens"]) == (20, 10)
    assert json.loads(lookup.read_text()) == {
        "suite": {outcome["suite_id"]: "private-suite"},
        "task": {outcome["task_id"]: "private-task"},
        "cell": {outcome["cell_id"]: "private-cell"},
        "rubric": {score["rubric_id"]: "private-rubric"},
        "check": {failed["check_id"]: "private-check"},
    }


def test_a_total_with_a_missing_value_is_unknown(tmp_path):
    value = payload(export(report(tmp_path, second_cost=None)), eval_telemetry_json_schema)

    assert value["outcomes"][0]["agent_cost_usd"] is None


def test_report_export_refuses_a_report_without_runs(tmp_path):
    path = report(tmp_path)
    data = json.loads(path.read_text())
    del data["outcomes"]
    path.write_text(json.dumps(data))

    result = export(path)

    assert result.exit_code == 2 and result.stdout == ""
    assert "no runs that mcph eval made" in result.stderr


def test_report_export_refuses_a_file_that_is_no_report(tmp_path):
    path = tmp_path / "report.json"
    path.write_text("private-text")

    result = export(path)

    assert result.exit_code == 2 and result.stdout == ""
    assert "not a run report" in result.stderr


def test_estimate_export_counts_the_plan_and_tool_schemas(tmp_path, monkeypatch):
    (tmp_path / "private-suite.yaml").write_text(
        "rubrics:\n  private-rubric:\n    criteria: [{id: good, question: 'private-question'}]\n"
        "tasks:\n  - {id: private-task, prompt: private-prompt, rubrics: [private-rubric]}\n"
    )
    config = tmp_path / "mcph.yaml"
    config.write_text(
        "servers:\n  - {name: private-server, transport: stdio, command: python}\n"
        "agents:\n  private-runner: {command: [python, '{mcp_config}']}\n"
        "eval:\n  judges:\n    private-judge: {command: [python, '{prompt}']}\n  judge: private-judge\n"
        "  suites:\n    - {name: private-suite, path: private-suite.yaml, target: private-server, "
        "runner: private-runner, repeat: 3}\n"
    )

    async def inspect(server, **kwargs):
        print("private-server-output")
        return ServerSnapshot(server.name, "1", "2024-11-05", 0.1, (ToolInfo("private-tool", "private-description"),))

    monkeypatch.setattr(estimate, "snapshot_server", inspect)

    value = payload(invoke(["-c", str(config), "eval", "estimate", "--json", "--redact"]), eval_estimate_telemetry_json_schema)

    cell, = value["cells"]
    assert (cell["runs"], cell["tasks"], cell["judgments"], cell["tools_count"]) == (3, 1, 3, 1)
    assert cell["tools_tokens"] > 0


@pytest.mark.parametrize(("options", "message"), [
    (["--json"], "--json requires --redact"),
    (["--redact"], "--redact requires --json"),
    (["--local-lookup", "names.json"], "--local-lookup requires --redact"),
])
@pytest.mark.parametrize("command", ["estimate", "print"])
def test_export_options_fail_closed(tmp_path, command, options, message):
    args = ["eval", "estimate"] if command == "estimate" else ["eval", "report", "print", str(report(tmp_path))]

    result = invoke([*args, *options])

    assert result.exit_code == 2 and result.stdout == ""
    assert message in result.stderr


def test_json_and_metrics_cannot_be_combined(tmp_path):
    result = export(report(tmp_path), "--metrics")

    assert result.exit_code == 2
    assert "cannot be used together" in result.stderr
