"""What the judges did for a set of results, added up: for the line of text, and for the summary of the report."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from mcph.eval.checks import CheckResult
from mcph.eval.run import TraceResult


@dataclass(frozen=True)
class JudgeTotal:
    """What one judge did: how many rubrics it judged, and what that took."""

    name: str
    rubrics: int
    """How many rubrics of the results were judged by it, or were to be and it failed."""
    cached: int
    """How many of them were not asked: the answer was known."""
    failed: int
    """How many it gave no answer for (it failed, or the run was too large to give it)."""
    tokens_out: int | None
    """What it reported to have written, over what was asked now; ``None`` when it reported none."""
    cost_usd: float | None
    """Known new spend (possibly partial), never the historical cost of cache hits."""
    tokens_in: int | None = None
    cached_input_tokens: int | None = None
    cost_source: str | None = None
    pending: int | None = None
    cost_coverage: str | None = None
    input_coverage: str | None = None
    output_coverage: str | None = None


def judge_totals(results: Sequence[TraceResult]) -> list[JudgeTotal]:
    """The total of each judge that was asked about a rubric of the results, in the order they first come."""
    by_name: dict[str, list[CheckResult]] = {}
    for result in results:
        for check in result.checks:
            if check.judge is not None:
                by_name.setdefault(check.judge.name, []).append(check)
    totals = []
    for name, checks in by_name.items():
        records = [check.judge for check in checks if check.judge is not None]
        tokens = [record.tokens_out for record in records if record.tokens_out is not None]
        costs = [record.cost_usd for record in records if record.cost_usd is not None]
        inputs = [record.tokens_in for record in records if record.tokens_in is not None]
        cached_inputs = [record.cached_input_tokens for record in records if record.cached_input_tokens is not None]
        sources = {record.cost_source for record in records if record.cost_usd is not None and record.cost_source}
        chargeable = [record for record in records if not record.cached and not record.pending]
        pending = sum(bool(record.pending) for record in records)
        totals.append(
            JudgeTotal(
                name=name,
                rubrics=len(records),
                cached=sum(1 for record in records if record.cached and record.samples),
                failed=sum(1 for record in records if not record.samples and not record.pending),
                tokens_out=sum(tokens) if tokens else None,
                cost_usd=round(sum(costs), 6) if costs else None,
                tokens_in=sum(inputs) if inputs else None,
                cached_input_tokens=sum(cached_inputs) if cached_inputs else None,
                cost_source=next(iter(sources)) if len(sources) == 1 else "mixed" if sources else None,
                pending=pending or None,
                cost_coverage=f"{sum(r.cost_usd is not None for r in chargeable)}/{len(chargeable)}" if sources else None,
                input_coverage=f"{sum(r.tokens_in is not None for r in chargeable)}/{len(chargeable)}" if inputs else None,
                output_coverage=f"{sum(r.tokens_out is not None for r in chargeable)}/{len(chargeable)}" if inputs or sources else None,
            )
        )
    return totals
