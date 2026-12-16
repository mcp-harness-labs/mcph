"""The text of ``mcph eval``: a line for each check and each problem, and a summary, as in ``mcph doctor``."""

from __future__ import annotations

import textwrap
from collections.abc import Sequence
from pathlib import Path

from mcph.eval.checks import CheckResult, CriterionVerdict, Verdict
from mcph.eval.judge_totals import JudgeTotal, judge_totals
from mcph.eval.measure import MCPFootprint, ModelUsage
from mcph.eval.outcome import Outcome, outcomes
from mcph.eval.record import RunRecord
from mcph.eval.run import TraceResult
from mcph.eval.score import EVIDENCE, format_mean, format_score
from mcph.trace import Analysis, format_analysis
from mcph.trace.text import clip, format_duration, plural

_LABELS = {Verdict.PASS: "OK", Verdict.FAIL: "FAIL", Verdict.SKIPPED: "SKIP", Verdict.OFF: "OFF"}

_MAX_PROBLEMS = 10
"""How many problems of one check are written out; the rest are counted."""


def format_results(results: Sequence[TraceResult]) -> str:
    """The text for the traces that were checked: one block each, a grid for each suite that was run in
    several cells or repeated, and a last line when there are several traces.

    A run that passed, of a task that is repeated, is not written out check by check: there are many.
    """
    text = "\n\n".join(_block(result) for result in results)
    for grid in _grids(results):
        text += "\n\n" + grid
    if len(results) > 1:
        if summary := _measurement_summary(results):
            text += "\n\n" + summary
    if totals := judge_totals(results):
        text += "\n\n" + "\n".join(_judged(total) for total in totals)
    if len(results) > 1:
        failed = sum(1 for result in results if result.failed)
        text += "\n\n" + (
            f"{failed} of {plural(len(results), 'trace')} failed." if failed else f"All {len(results)} traces passed."
        )
    return text


def _judged(total: JudgeTotal) -> str:
    """What a judge did, with the provenance and coverage of known new spend."""
    notes = []
    if total.cached:
        notes.append(f"{total.cached} from the cache")
    if total.failed:
        notes.append(f"{total.failed} failed")
    if total.pending:
        notes.append(f"{total.pending} pending")
    line = f"Judge {total.name}: {plural(total.rubrics, 'rubric')} judged" + (f" ({', '.join(notes)})" if notes else "")
    if total.cost_usd is not None:
        source = {"cli_reported": "CLI-reported", "local_estimate": "locally estimated", "mixed": "mixed sources"}.get(total.cost_source)
        line += f", ${total.cost_usd:.4f}" + (f" ({source}, {total.cost_coverage} chargeable rubrics)" if source else "")
    if total.tokens_in is not None:
        line += f", {total.tokens_in:,} tokens in" + (
            f" ({total.input_coverage} chargeable rubrics)" if _partial_coverage(total.input_coverage) else ""
        )
    if total.cached_input_tokens:
        line += f", {total.cached_input_tokens:,} cached input tokens"
    if total.tokens_out is not None:
        line += f", {total.tokens_out:,} tokens out" + (
            f" ({total.output_coverage} chargeable rubrics)" if _partial_coverage(total.output_coverage) else ""
        )
    return line + "."


def _partial_coverage(coverage: str | None) -> bool:
    return bool(coverage and coverage.split("/")[0] != coverage.split("/")[1])


def format_prompt_result(result: TraceResult, analysis: Analysis) -> str:
    """The text of ``mcph agent test``: how the run went, the whole answer, the session as ``mcph trace print``
    shows it, and the checks that failed or were skipped, with the count of those that ran."""
    assert result.run is not None, "a prompt is run by mcph"
    run = result.run
    how = _how_it_went(run)
    lines = [how[0].upper() + how[1:], "", "Answer:"]
    lines += textwrap.indent(run.answer, "  ").splitlines() if run.answer else ["  (the agent gave no answer)"]
    lines += ["", format_analysis(analysis, path=result.path), ""]
    shown = [line for check in result.checks if check.verdict in (Verdict.FAIL, Verdict.SKIPPED) for line in _check_lines(check)]
    if shown:
        lines += ["Checks that failed or were skipped:", *shown, ""]
    return "\n".join([*lines, _summary(result)])


def _title(result: TraceResult) -> str:
    if result.cell is not None:  # a run that mcph made
        details = [f"suite {result.suite}", f"task {result.task}", f"cell {result.cell.id}"]
        if result.repetition is not None and result.repetition.of > 1:
            details.append(f"run {result.repetition.index} of {result.repetition.of}")
    else:
        details = [f"task {result.task}"] if result.task else []
    return f"Checks of {result.path}" + (f" ({', '.join(details)})" if details else "")


def _grids(results: Sequence[TraceResult]) -> list[str]:
    """How each task did in each cell, side by side: one grid for each suite that was run in several cells,
    or whose tasks were run several times (then a task in a cell is ``passed/runs``). When the tasks name rubrics,
    a grid of their mean scores follows."""
    found = outcomes(results)
    grids = []
    for suite in dict.fromkeys(outcome.suite for outcome in found):
        mine = [outcome for outcome in found if outcome.suite == suite]
        cells = list(dict.fromkeys(outcome.cell for outcome in mine))
        if len(cells) < 2 and all(outcome.runs == 1 for outcome in mine):
            continue
        tasks = list(dict.fromkeys(outcome.task for outcome in mine))
        marks = {(outcome.task, outcome.cell): _mark(outcome) for outcome in mine}

        def mark(task: str, cell: str) -> str:
            return marks.get((task, cell), "-")  # `mcph eval` runs every task in every cell, but a report may come from elsewhere

        width = max(len(task) for task in tasks)
        widths = [max(len(cell), 4, *(len(mark(task, cell)) for task in tasks)) for cell in cells]
        lines = [f"Results of each task of {suite} in each cell:", _row("", [(cell, w) for cell, w in zip(cells, widths, strict=True)], width)]
        for task in tasks:
            lines.append(_row(task, [(mark(task, cell), w) for cell, w in zip(cells, widths, strict=True)], width))
        grids.append("\n".join(lines))
        if scores := _score_grid(suite, mine, cells, tasks):
            grids.append(scores)
    return grids


def _score_grid(suite: str, mine: Sequence[Outcome], cells: Sequence[str], tasks: Sequence[str]) -> str | None:
    """The mean score of each rubric of each task in each cell, side by side, or ``None`` when no task of the suite names a rubric.

    A mean over some of the runs, because the judge gave no score for the others, is followed by how many: ``0.84 (4/5)``."""
    found = {(outcome.task, outcome.cell): outcome for outcome in mine}
    rows = [(task, rubric) for task in tasks for rubric in dict.fromkeys(s.rubric for o in mine if o.task == task for s in o.scores)]
    if not rows:
        return None

    def mean(task: str, rubric: str, cell: str) -> str:
        outcome = found.get((task, cell))
        if outcome is None:
            return "-"  # the task was not run in this cell
        score = next((s for s in outcome.scores if s.rubric == rubric), None)
        return "-" if score is None else format_mean(score.mean, score.scored, outcome.runs)  # None: the task does not name this rubric

    task_width = max(len(task) for task, _ in rows)
    rubric_width = max(len(rubric) for _, rubric in rows)
    widths = [max(len(cell), 4, *(len(mean(task, rubric, cell)) for task, rubric in rows)) for cell in cells]

    def line(task: str, rubric: str, texts: Sequence[str]) -> str:
        return f"  {task:<{task_width}}  {rubric:<{rubric_width}}  " + "  ".join(f"{text:<{w}}" for text, w in zip(texts, widths, strict=True)).rstrip()

    lines = [f"Mean scores of each task of {suite} in each cell:", line("", "", cells)]
    lines += [line(task, rubric, [mean(task, rubric, cell) for cell in cells]) for task, rubric in rows]
    return "\n".join(lines)


def _mark(outcome: Outcome) -> str:
    """``OK`` or ``FAIL`` for a task that was run once, else how many of the runs passed, and ``FAIL`` when that is too few."""
    if outcome.runs == 1:
        return "OK" if outcome.passed else "FAIL"
    return f"{outcome.runs_passed}/{outcome.runs}" + ("" if outcome.passed else " FAIL")


def _row(label: str, columns: list[tuple[str, int]], width: int) -> str:
    return f"  {label:<{width}}  " + "  ".join(f"{text:<{size}}" for text, size in columns).rstrip()


def _block(result: TraceResult) -> str:
    lines = [_title(result), *_run_lines(result.run)]
    if not (result.repetition is not None and result.repetition.of > 1 and not result.failed):
        for check in result.checks:
            lines += _check_lines(check)
    lines += _measurement_lines(result.mcp_footprint, result.agent_usage)
    lines += _judge_usage_lines(result)
    return "\n".join([*lines, "", _summary(result)])


def _run_lines(run: RunRecord | None) -> list[str]:
    """For a trace that mcph made with an agent: how the run went, and what the agent answered."""
    if run is None:
        return []
    lines = [f"  {_how_it_went(run)}"]
    if run.answer:
        lines.append(f"  answer: {clip(run.answer, 200)}")
    return lines


def _how_it_went(run: RunRecord) -> str:
    how = f"ran {Path(run.command[0]).name} in {format_duration(run.duration_ms)}"
    if run.timed_out:
        how += ", did not finish in time"
    elif run.exit_code is None:
        how += ", was stopped"
    else:
        how += f", exit code {run.exit_code}"
    if (turns := run.agent.get("turns")) is not None:
        how += f", {plural(turns, 'turn')}"
    if (cost := run.agent.get("cost_usd")) is not None:
        how += f", ${cost:.4f}"
    tokens = run.agent.get("tokens")
    if isinstance(tokens, dict) and tokens:  # what codex reported; missing counters are not zero
        inputs, outputs = tokens.get("input_tokens"), tokens.get("output_tokens")
        if isinstance(inputs, int) and isinstance(outputs, int):
            how += f", {inputs:,} tokens in and {outputs:,} out"
        elif isinstance(inputs, int):
            how += f", {inputs:,} tokens in"
        elif isinstance(outputs, int):
            how += f", {outputs:,} tokens out"
    return how


def _measurement_lines(mcp: MCPFootprint | None, usage: ModelUsage | None) -> list[str]:
    lines: list[str] = []
    if mcp is not None:
        if mcp.peak is None:
            lines.append(f"  MCP definitions: no complete unredacted tools/list ({mcp.list_requests} requests)")
        else:
            peak = mcp.lists[mcp.peak]
            lines.append(
                f"  MCP definitions: peak {plural(len(peak.definitions), 'tool')}, "
                f"~{peak.serialized_bytes:,} serialized bytes, ~{peak.estimated_tokens:,} heuristic tokens "
                f"({plural(len(mcp.lists), 'observation')}; not billed input)"
            )
            for item in sorted(peak.definitions, key=lambda d: d.serialized_bytes or 0, reverse=True)[:3]:
                lines.append(f"    {item.name}: ~{item.serialized_bytes:,} bytes, ~{item.estimated_tokens:,} tokens")
        known = [reply for reply in mcp.replies if reply.frame_bytes is not None]
        if mcp.replies:
            lines.append(
                f"  MCP replies: {sum(reply.frame_bytes for reply in known):,} original frame bytes "
                f"({len(known)}/{len(mcp.replies)} replies; redacted/non-text estimates omitted)"
            )
            for reply in sorted(known, key=lambda r: r.frame_bytes or 0, reverse=True)[:3]:
                note = "redacted" if reply.redacted else "includes non-text" if reply.non_text else (
                    f"~{reply.text_tokens:,} text tokens" if reply.text_tokens is not None else "text unknown"
                )
                lines.append(f"    seq {reply.seq} {reply.name}: {reply.frame_bytes:,} bytes ({reply.outcome}; {note})")
    if usage is not None:
        if usage.source == "replay":
            lines.append("  Agent usage: replay; original agent usage and spend unknown")
        else:
            counts = [
                f"{value:,} {label}" for value, label in (
                    (usage.input_tokens, "input tokens"),
                    (usage.cached_input_tokens, "cached input tokens"),
                    (usage.output_tokens, "output tokens"),
                ) if value is not None
            ]
            if usage.cost_usd is not None:
                counts.append(f"${usage.cost_usd:.4f} ({'CLI-reported' if usage.cost_source == 'cli_reported' else 'locally estimated'})")
            if usage.budget_cap_usd is not None:
                counts.append(f"${usage.budget_cap_usd:.2f} configured budget cap (not spend)")
            lines.append("  Agent usage: " + (", ".join(counts) if counts else "not reported"))
    return lines


def _judge_usage_lines(result: TraceResult) -> list[str]:
    records = [check.judge for check in result.checks if check.judge is not None]
    if not any(record.tokens_in is not None or record.cost_source or record.pending or record.budget_cap_usd for record in records):
        return []  # old reports have no provenance fields; preserve their printed output
    paid = [record for record in records if not record.cached and not record.pending]
    parts = []
    for field, label in (("tokens_in", "tokens in"), ("cached_input_tokens", "cached input tokens"), ("tokens_out", "tokens out")):
        known = [getattr(record, field) for record in records if getattr(record, field) is not None]
        if known:
            parts.append(f"{sum(known):,} {label}")
    for source, label in (("cli_reported", "CLI-reported"), ("local_estimate", "locally estimated")):
        costs = [record.cost_usd for record in records if record.cost_source == source and record.cost_usd is not None]
        if costs:
            parts.append(f"${sum(costs):.4f} {label} ({len(costs)}/{len(paid)} charged rubrics)")
    if paid and not any(record.cost_usd is not None for record in paid):
        parts.append("USD cost unknown")
    caps = sorted({record.budget_cap_usd for record in records if record.budget_cap_usd is not None})
    if caps:
        parts.append("/".join(f"${cap:.2f}" for cap in caps) + " configured cap per CLI judgment (not spend)")
    if pending := sum(bool(record.pending) for record in records):
        parts.append(f"{pending} pending (cost unknown)")
    return ["  Judge usage: " + (", ".join(parts) if parts else "unknown")]


def _measurement_summary(results: Sequence[TraceResult]) -> str:
    measured = [result.mcp_footprint for result in results if result.mcp_footprint is not None]
    if not measured:
        return ""
    lists = sum(any(item.complete and not item.redacted for item in mcp.lists) for mcp in measured)
    replies = [reply for mcp in measured for reply in mcp.replies]
    known = [reply.frame_bytes for reply in replies if reply.frame_bytes is not None]
    lines = [
        f"Observed MCP: complete unredacted lists in {lists}/{len(results)} traces; "
        f"{sum(known):,} original tool reply frame bytes ({len(known)}/{len(replies)} answered)."
    ]
    usages = [result.agent_usage for result in results if result.agent_usage is not None and result.agent_usage.source != "replay"]
    for field, label in (("input_tokens", "input"), ("cached_input_tokens", "cached input"), ("output_tokens", "output")):
        counts = [getattr(usage, field) for usage in usages if getattr(usage, field) is not None]
        if counts:
            lines.append(f"Agent reported {label} tokens: {sum(counts):,} ({len(counts)}/{len(usages)} runs; missing is unknown).")
    for source, label in (("cli_reported", "CLI-reported"), ("local_estimate", "locally estimated")):
        costs = [u.cost_usd for u in usages if u.cost_source == source and u.cost_usd is not None]
        if costs:
            lines.append(f"Agent {label} spend: ${sum(costs):.4f} ({len(costs)}/{len(usages)} runs; missing is unknown).")
    return "\n".join(lines)


def _check_lines(check: CheckResult) -> list[str]:
    """The lines of one check; for a rubric, then one for each criterion that was not answered."""
    return [*_verdict_lines(check), *_unanswered_lines(check)]


def _verdict_lines(check: CheckResult) -> list[str]:
    if check.verdict is Verdict.FAIL:
        shown = check.problems[:_MAX_PROBLEMS]
        lines = [_line(Verdict.FAIL, f"{check.id}: {problem}") for problem in shown]
        if len(check.problems) > len(shown):
            lines.append(_line(Verdict.FAIL, f"{check.id}: and {len(check.problems) - len(shown)} more"))
        return lines
    if check.verdict is Verdict.SKIPPED:
        return [_line(Verdict.SKIPPED, f"{check.id}: {check.reason}")]
    if check.verdict is Verdict.PASS and check.score is not None:  # a rubric: its score, and that it gates nothing
        gated = check.threshold is not None or any(criterion.required for criterion in check.criteria)
        return [_line(Verdict.PASS, f"{check.id}: {format_score(check.score)}" + ("" if gated else " (not gated)"))]
    return [_line(check.verdict, check.id)]


def _unanswered_lines(check: CheckResult) -> list[str]:
    """The criteria of a rubric that were left out of its score: mcph did not ask, or the judge could not tell."""
    lines = []
    for criterion in check.criteria:
        name = f"{criterion.id} (required)" if criterion.required else criterion.id
        if criterion.verdict is CriterionVerdict.SKIPPED:
            lines.append(_line(Verdict.SKIPPED, f"{check.id}: {name}: not asked, {criterion.reason}"))
        elif criterion.verdict is CriterionVerdict.CANNOT_TELL:
            evidence = clip(criterion.evidence, EVIDENCE)
            lines.append(_line(Verdict.SKIPPED, f"{check.id}: {name}: cannot tell." + (f" {evidence}" if evidence else "")))
    return lines


def _line(verdict: Verdict, text: str) -> str:
    return f"  {_LABELS[verdict]:<5}  {text}"


def _summary(result: TraceResult) -> str:
    failed = result.count(Verdict.FAIL)
    ran = failed + result.count(Verdict.PASS)
    if failed:
        text = f"{failed} of {plural(ran, 'check')} failed"
    elif ran:
        text = f"{plural(ran, 'check')} passed"
    else:
        text = "No check ran"
    for verdict, word in ((Verdict.SKIPPED, "skipped"), (Verdict.OFF, "off")):
        if count := result.count(verdict):
            text += f", {count} {word}"
    return text + "."
