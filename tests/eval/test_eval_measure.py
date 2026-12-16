"""Runtime measurements come from observed traffic, not planned definitions or billed tokens."""

from dataclasses import replace

from result_builders import record
from trace_builders import analysis_of, c2s, call, error, gateway, request, result, s2c, servers_of, text, tool, write_trace

from mcph.eval import CheckSettings, Task, build_run_report, format_results, format_run_report, report_results
from mcph.eval.checks import Subject
from mcph.eval.measure import agent_usage, measure_mcp
from mcph.eval.replay import replay_task
from mcph.eval.run import check_subject


def test_lists_are_folded_by_cursor_and_peak_survives_a_later_smaller_list(tmp_path):
    analysis = analysis_of(tmp_path, [
        c2s(request(1, "tools/list")),
        s2c(result(1, {"tools": [tool("a", description="long " * 40)], "nextCursor": "page2"})),
        c2s(request(2, "tools/list", {"cursor": "page2"})),
        s2c(result(2, {"tools": [tool("b", title="extra")]})),
        c2s(request(3, "tools/list")),
        s2c(result(3, {"tools": [tool("c")]})),
    ], upstream=servers_of("orders")[0])
    measured = measure_mcp(analysis)
    assert [len(entry.definitions) for entry in measured.lists] == [2, 1]
    assert measured.peak == 0
    assert measured.lists[0].definitions[1].name == "b"
    assert measured.lists[0].definitions[1].serialized_bytes > 0
    assert measured.list_requests == 3
    assert measured.lists[0].serialized_bytes > measured.lists[1].serialized_bytes


def test_redacted_list_cannot_claim_an_exact_definition_size(tmp_path):
    analysis = analysis_of(tmp_path, [
        c2s(request(1, "tools/list")),
        s2c(result(1, {"tools": [tool("a", metadata={"access_token": "sensitive"})]})),
    ], upstream=servers_of("orders")[0])
    measured = measure_mcp(analysis)
    assert measured.lists[0].redacted
    assert measured.lists[0].serialized_bytes is None and measured.peak is None
    assert measured.lists[0].definitions[0].estimated_tokens is None


def test_gateway_counts_only_the_offered_names_and_unanswered_lists_are_unknown(tmp_path):
    analysis = gateway(tmp_path, announced={"orders": ["get"], "payments": ["pay"]}, listed=["orders_get", "payments_pay"])
    measured = measure_mcp(analysis)
    assert [definition.name for definition in measured.lists[0].definitions] == ["orders_get", "payments_pay"]
    assert len(measured.lists) == 1
    assert measured.peak == 0
    incomplete = analysis_of(tmp_path, [c2s(request(1, "tools/list"))], upstream=servers_of("orders")[0])
    assert measure_mcp(incomplete).peak is None
    assert measure_mcp(incomplete).list_requests == 1


def test_frame_sizes_precede_redaction_and_nontext_is_not_estimated(tmp_path):
    analysis = analysis_of(tmp_path, [
        c2s(request(1, "tools/list")), s2c(result(1, {"tools": [tool("get")]})),
        c2s(call(2, "get")), s2c(result(2, {"content": [{"type": "text", "text": "hi"}], "access_token": "secret"})),
        c2s(call(3, "get")), s2c(result(3, {"content": [{"type": "image", "data": "aGVsbG8="}]})),
        c2s(call(4, "get")), s2c(error(4, -1, "unavailable")),
        c2s(call(5, "get")),
    ], upstream=servers_of("orders")[0])
    replies = measure_mcp(analysis).replies
    assert replies[0].redacted and replies[0].frame_bytes == analysis.calls[0].response_bytes
    assert replies[0].text_tokens is None
    assert replies[1].non_text and replies[1].text_tokens is None and replies[1].frame_bytes is not None
    assert replies[2].outcome == "protocol_error" and replies[2].text_tokens is not None
    assert replies[3].frame_bytes is None and replies[3].text_tokens is None


def test_run_report_reproduces_observations_after_trace_is_gone(tmp_path):
    analysis = analysis_of(tmp_path, [
        c2s(request(1, "tools/list")), s2c(result(1, {"tools": [tool("get")]})),
        c2s(call(2, "get")), s2c(result(2, text("hello"))),
    ], upstream=servers_of("orders")[0])
    checked = check_subject(str(tmp_path / "missing.jsonl"), Subject(analysis), CheckSettings(), None)
    checked = replace(checked, run=record(agent={"agent": "claude", "cost_usd": 0.23}),
                      agent_usage=agent_usage({"agent": "claude", "cost_usd": 0.23}, budget_cap_usd=1.0))
    report = build_run_report([checked])
    assert report.results[0].mcp_footprint.peak == 0
    assert report.results[0].run.usage.cost_source == "cli_reported"
    assert report.results[0].run.usage.budget_cap_usd == 1.0
    assert format_results(report_results(report)) == format_results([checked])
    assert '"mcp_footprint"' in format_run_report(report)
    assert "original frame bytes" in format_results(report_results(report))


def test_replayed_trace_has_same_mcp_footprint_but_no_original_agent_spend(tmp_path):
    frames = [
        c2s(request(1, "tools/list")), s2c(result(1, {"tools": [tool("get")]})),
        c2s(call(2, "get")), s2c(result(2, text("hello"))),
    ]
    path = write_trace(tmp_path, frames, upstream=servers_of("orders")[0])
    task = Task(id="lookup")
    subject, _ = replay_task(task, path)
    replayed = check_subject(str(path), subject, CheckSettings(), task)
    observed = check_subject(str(path), Subject(analysis_of(tmp_path, frames, upstream=servers_of("orders")[0])), CheckSettings(), task)
    assert replayed.mcp_footprint == observed.mcp_footprint
    assert replayed.agent_usage.source == "replay" and replayed.agent_usage.cost_usd is None


def test_agent_usage_preserves_reported_counts_and_distinguishes_replay_and_caps():
    usage = agent_usage({"agent": "claude", "cost_usd": 0.23, "usage": {"input_tokens": 90, "output_tokens": 7, "cache_read_input_tokens": 45}}, budget_cap_usd=1.0)
    assert usage.input_tokens == 90 and usage.output_tokens == 7
    assert usage.cached_input_tokens == 45
    assert usage.cost_source == "cli_reported" and usage.budget_cap_usd == 1.0
    assert agent_usage({"agent": "codex", "tokens": {"output_tokens": 2}}).input_tokens is None
    assert agent_usage({"preset": "replay"}).source == "replay"
    assert agent_usage({"agent": "custom", "cost_usd": None}).cost_usd is None
