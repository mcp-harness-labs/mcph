"""Runtime comparisons use matched, persisted evidence, not traces or budgets."""

import json
from dataclasses import replace

import pytest
from result_builders import SONNET, report_of, runs, scored_runs
from typer.testing import CliRunner

from mcph.cli import app
from mcph.eval.diff import diff_reports
from mcph.eval.json_report import BatchEntry, BatchTarget, BatchWork, format_run_report
from mcph.eval.measure import DefinitionSize, MCPFootprint, ModelUsage, ToolListSize, ToolReplySize


def _footprint(size=30, reply=40, name="lookup"):
    return MCPFootprint(
        lists=[ToolListSize(seq=1, complete=True, definitions=[DefinitionSize(name=name, serialized_bytes=size)],
                            serialized_bytes=size, estimated_tokens=size // 3)],
        peak=0, list_requests=1,
        replies=[ToolReplySize(seq=2, name=name, outcome="ok", frame_bytes=reply, redacted=True, non_text=True)],
    )


def _usage(tokens=10, **kwargs):
    return ModelUsage(**{"source": "cli", "model": "test-model", "input_tokens": tokens, "output_tokens": 0,
                         "cost_usd": .001, "cost_source": "cli_reported", "budget_cap_usd": 25, **kwargs})


def _measured(footprints, usages=(), **kwargs):
    return [replace(trace, mcp_footprint=footprint, agent_usage=usages[i] if usages else None)
            for i, (trace, footprint) in enumerate(zip(runs([True] * len(footprints), **kwargs), footprints, strict=True))]


def _runtime(base, head, **options):
    outcome, = diff_reports(base, head, **options).compared
    assert outcome.runtime is not None
    return outcome.runtime


def _metric(runtime, label):
    metric, = [m for m in runtime.metrics if label == m.label]
    return metric


@pytest.mark.parametrize("markdown", [False, True])
def test_averages_use_repeats_not_totals_and_do_not_gate_cli(tmp_path, markdown):
    base = report_of(_measured([_footprint()], [_usage()]))
    head = report_of(_measured([_footprint(reply=50), _footprint(reply=70)], [_usage(12), _usage(16)]))
    runtime = _runtime(base, head)
    replies = _metric(runtime, "MCP replies (original frame bytes)")
    assert (replies.base.value, replies.head.value, replies.delta) == (40, 60, 20)
    assert (replies.head.known, replies.head.runs) == (2, 2)
    assert _metric(runtime, "Agent reported input tokens").delta == 4
    assert _metric(runtime, "Agent reported output tokens").delta == 0  # reported zero is known
    assert _metric(runtime, "Agent CLI-reported USD").delta == 0

    paths = [tmp_path / "base.json", tmp_path / "head.json"]
    for path, report in zip(paths, (base, head), strict=True):
        path.write_text(format_run_report(report))
    opts = ["--markdown"] if markdown else []
    out = CliRunner().invoke(app, ["eval", "report", "diff", *map(str, paths), "--fail-on-regression", *opts])
    assert out.exit_code == 0, out.output
    assert "Runtime measurements (per-run averages; informational)" in out.stdout
    assert all(part in out.stdout for part in ("40 (1/1)", "60 (2/2)", "+20"))
    assert "| Metric | Base | Head | Change |" in out.stdout if markdown else "| Metric |" not in out.stdout
    assert "$25.00" not in out.stdout


def test_json_runtime_includes_units_coverage_and_why_a_delta_is_unavailable(tmp_path):
    base = report_of(_measured([_footprint()], [_usage()]))
    head = report_of(_measured([_footprint(size=42), _footprint(size=42, reply=None)], [_usage(), _usage(tokens=None)]))
    paths = [tmp_path / "base.json", tmp_path / "head.json"]
    for path, report in zip(paths, (base, head), strict=True):
        path.write_text(format_run_report(report))
    out = CliRunner().invoke(app, ["eval", "report", "diff", *map(str, paths), "--json", "--fail-on-regression"])
    assert out.exit_code == 0 and out.stderr == "", out.output
    runtime = json.loads(out.stdout)["outcomes"][0]["runtime"]
    assert runtime["notes"] == ["observed tool names or definition sizes changed"]
    metrics = {metric["id"]: metric for metric in runtime["metrics"]}
    definitions = metrics["mcp.peak_definition_bytes"]
    assert (definitions["unit"], definitions["delta"], definitions["rubric"]) == ("bytes", 12, None)
    replies = metrics["mcp.reply_frame_bytes"]
    assert replies["delta"] is None and replies["differences"] == runtime["notes"]
    assert replies["head"] == {"value": 40, "known": 1, "runs": 2, "notes": ["some tool calls have no saved reply size"]}
    assert metrics["agent.input_tokens"]["head"]["notes"] == ["missing or partial measurements"]
    assert metrics["agent.output_tokens"]["head"]["value"] == 0  # observed zero is not null
    assert metrics["agent.cached_input_tokens"]["head"]["value"] is None
    assert metrics["agent.cost.cli_reported"]["unit"] == "usd"


def test_new_vs_old_and_partial_fields_do_not_supply_deltas():
    old = report_of(runs([True]))
    head = report_of(_measured([_footprint(), _footprint(reply=None)], [_usage(), _usage(tokens=None)]))
    runtime = _runtime(old, head)
    replies = _metric(runtime, "MCP replies (original frame bytes)")
    assert replies.base.value is replies.delta is None
    assert replies.base.notes == ("MCP footprint not saved",)
    assert replies.head.value == 40
    assert replies.head.notes == ("some tool calls have no saved reply size",)
    agent = _metric(runtime, "Agent reported input tokens")
    assert agent.head.known == 1 and agent.head.runs == 2 and agent.delta is None
    assert diff_reports(old, old).compared[0].runtime is None


def test_empty_replies_are_zero_but_redacted_lists_are_unknown():
    trace = _footprint().model_copy(update={"replies": [], "lists": [ToolListSize(seq=1, complete=True, redacted=True, definitions=[])]})
    report = report_of(_measured([trace]))
    runtime = _runtime(report, report)
    assert _metric(runtime, "MCP replies (original frame bytes)").delta == 0
    definitions = _metric(runtime, "MCP peak definitions (estimated serialized bytes)")
    assert definitions.head.value is definitions.delta is None
    assert definitions.head.notes == ("no complete unredacted tools/list",)


def test_exposure_deltas_only_for_definitions_and_filter_by_cell():
    base = report_of(_measured([_footprint()], [_usage()]), _measured([_footprint()], runner="another"))
    head = report_of(_measured([_footprint(size=42, name="order_status")], [_usage()]))
    runtime = _runtime(base, head, cells=["sonnet/orders"])
    assert runtime.notes == ("observed tool names or definition sizes changed",)
    assert _metric(runtime, "MCP peak definitions (heuristic tokens, not billed)").delta == 4
    assert _metric(runtime, "MCP replies (original frame bytes)").delta is None
    assert _metric(runtime, "Agent reported input tokens").delta is None
    assert diff_reports(base, head).only_base[0].cell == "another/orders"


@pytest.mark.parametrize("change,reason", [("model", "agent model changed"), ("target", "matrix target changed"),
                                           ("replay", "live and replay evidence differ"), ("budget", "agent budget cap changed")])
def test_incompatible_agent_context(change, reason):
    base = report_of(_measured([_footprint()], [_usage()]))
    usage_changes = {"model": {"model": "different"}, "replay": {"source": "replay"}, "budget": {"budget_cap_usd": 1}}
    head = report_of(_measured([_footprint()], [_usage(**usage_changes.get(change, {}))]))
    if change == "target":
        head.cells[0].target = "different"
    agent = _metric(_runtime(base, head), "Agent reported input tokens")
    assert agent.delta is None and reason in agent.differences
    if change == "replay":
        assert agent.head.value is None
        assert agent.head.notes == ("replay: original agent usage and spend unknown",)


def test_different_replay_paths_do_not_change_the_runner_setup():
    def report(path, reply):
        trace, = _measured([_footprint(reply=reply)], [ModelUsage(source="replay")])
        return report_of([replace(trace, run=replace(trace.run, command=("replay", path)))])

    runtime = _runtime(report("base.jsonl", 40), report("head.jsonl", 60))
    assert _metric(runtime, "MCP replies (original frame bytes)").delta == 20
    assert _metric(runtime, "Agent reported input tokens").delta is None


def test_even_matching_sets_of_mixed_models_do_not_support_a_usage_delta():
    a, b = _usage(), _usage(model="other")
    base = report_of(_measured([_footprint()] * 3, [a, a, b]))
    head = report_of(_measured([_footprint()] * 3, [a, b, b]))
    agent = _metric(_runtime(base, head), "Agent reported input tokens")
    assert agent.delta is None and agent.differences == ("multiple agent models recorded",)


def test_cost_provenance_is_never_blended_and_cap_is_not_spend():
    base = report_of(_measured([_footprint()], [_usage()]))
    head = report_of(_measured([_footprint()], [_usage(cost_source="local_estimate", cost_usd=.002)]))
    runtime = _runtime(base, head)
    charge = _metric(runtime, "Agent CLI-reported USD")
    estimate = _metric(runtime, "Agent locally estimated USD")
    assert (charge.base.value, charge.head.value, charge.delta) == (.001, None, None)
    assert charge.head.notes == ("different cost source",)
    assert (estimate.base.value, estimate.head.value, estimate.delta) == (None, .002, None)
    missing = report_of(_measured([_footprint()], [_usage(cost_source=None, cost_usd=None)]))
    assert _metric(_runtime(missing, missing), "Agent USD cost").head.value is None


def _judge_report(batch=None, *, batch_samples=1, judge_changes=None):
    judge = replace(SONNET, tokens_in=21, cost_source="local_estimate", **(judge_changes or {}))
    report = report_of(scored_runs([None if judge.samples == 0 else {}], judge=judge))
    if batch:
        assert batch in {"submitted", "completed", "unlinked"}
        work = BatchWork(targets=[BatchTarget(result_index=0, check="rubric.order-handling", rubric={}, missing={})],
                         sample_keys=[f"key-{i}" for i in range(batch_samples)], submitted_keys=[f"key-{i}" for i in range(batch_samples)], asked=[])
        report.batches = [BatchEntry(id="example", provider="openai", judge="sonnet", status=batch,
                                     works=None if batch == "unlinked" else [work])]
    return report


def test_judge_can_compare_compatible_collected_usage_without_reclassifying_cost():
    base = _judge_report("completed")
    head = _judge_report("completed", judge_changes={"tokens_out": 130, "cost_usd": .015})
    runtime = _runtime(base, head)
    assert _metric(runtime, "Judge (order-handling) reported output tokens").delta == 30
    assert _metric(runtime, "Judge (order-handling) locally estimated USD").delta == pytest.approx(.005)


@pytest.mark.parametrize(("batch", "batch_samples", "judge", "note", "value"), [
    ("submitted", 1, {"pending": True}, "judge batch pending or not collected", None),
    ("completed", 2, {}, "judge batch returned incomplete samples", 100),
    ("completed", 2, {"samples": 2}, "per-sample usage coverage not saved", 100),
    ("unlinked", 1, {}, "batch evidence cannot be linked to this judgment", 100),
    (None, 1, {"samples": 0}, "judge gave no usable answers", 100),
    (None, 1, {"cached": True}, "reused judgment: no new spend", 0),
])
def test_judge_explains_unavailable_deltas(batch, batch_samples, judge, note, value):
    runtime = _runtime(_judge_report(), _judge_report(batch, batch_samples=batch_samples, judge_changes=judge))
    metric = _metric(runtime, "Judge (order-handling) reported output tokens")
    assert metric.head.value == value
    assert metric.head.notes == (note,)
    assert metric.delta is None


def test_different_judge_or_batch_mode_is_not_comparable():
    runtime = _runtime(_judge_report(), _judge_report("completed", judge_changes={"model": "different"}))
    estimate = _metric(runtime, "Judge (order-handling) locally estimated USD")
    assert estimate.base.value == estimate.head.value == .01
    assert estimate.delta is None
    assert estimate.differences == ("judge, rubric, or sample count changed", "judge cache reuse or batch mode changed")
