"""Flat metrics for GitLab, exported from a saved eval run report."""

import re

from mcph.eval.json_report import RunReport
from mcph.eval.suite import EvalError


def _component(value: str) -> str:
    # Escape underscores too: only the field separators may contain double underscores.
    return re.sub(
        r"[^A-Za-z0-9]",
        lambda match: "".join(f"_{byte:02x}" for byte in match[0].encode("utf-8", errors="surrogatepass")),
        value,
    )


def format_report_metrics(report: RunReport, *, by_task: bool = False) -> str:
    """Return the saved verdict, trace counts, and pass rates as flat metrics."""
    traces, failed = report.summary.traces, report.summary.failed_traces
    if not 0 <= failed <= traces:
        raise EvalError(f"invalid trace counts in report summary: {failed} failed out of {traces}")
    lines = [
        f"mcp_eval_passed {int(report.passed)}",
        f"mcp_eval_traces_count {traces}",
        f"mcp_eval_failed_traces_count {failed}",
    ]
    if traces:
        lines.append(f"mcp_eval_pass_rate {(traces - failed) / traces}")
    if not by_task:
        return "\n".join(lines)

    cells = {(cell.suite, cell.id): cell for cell in report.cells or ()}
    rates: dict[str, float] = {}
    for outcome in report.outcomes or ():
        where = f"task {outcome.task!r} in cell {outcome.cell!r} of suite {outcome.suite!r}"
        cell = cells.get((outcome.suite, outcome.cell))
        if cell is None:
            raise EvalError(f"the report has an outcome for {where}, but no such cell in its `cells`")
        if not 0 <= outcome.runs_passed <= outcome.runs or outcome.runs == 0:
            raise EvalError(f"invalid run counts for {where}: {outcome.runs_passed} passed out of {outcome.runs}")

        key = (
            f"mcp_eval_pass_rate__suite_{_component(outcome.suite)}"
            f"__task_{_component(outcome.task)}__runner_{_component(cell.runner)}"
        )
        if cell.model is not None:
            key += f"__model_{_component(cell.model)}"
        key += f"__target_{_component(cell.target)}"
        if key in rates:
            raise EvalError(f"duplicate pass-rate metric for {where}")
        rates[key] = outcome.runs_passed / outcome.runs

    lines.extend(f"{key} {rate}" for key, rate in sorted(rates.items()))
    return "\n".join(lines)
