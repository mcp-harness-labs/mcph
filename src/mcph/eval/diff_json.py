"""Versioned machine-readable output for ``mcph eval report diff``."""

from collections import Counter
from typing import Any, Literal

from pydantic import BaseModel, FiniteFloat, ValidationError

from mcph.eval.diff import Change, CheckChange, Diff, OutcomeDiff, ScoreChange
from mcph.eval.diff_runtime import MetricUnit
from mcph.eval.suite import EvalError


class OutcomeKey(BaseModel):
    suite: str
    task: str
    cell: str


class ScoreKey(OutcomeKey):
    rubric: str


class PassResult(BaseModel):
    runs: int
    runs_passed: int
    pass_rate: FiniteFloat
    required: FiniteFloat
    passed: bool


class Measurement(BaseModel):
    value: FiniteFloat | None
    known: int
    runs: int
    notes: tuple[str, ...]


class MetricComparison(BaseModel):
    id: str
    label: str
    unit: MetricUnit
    rubric: str | None
    base: Measurement
    head: Measurement
    delta: FiniteFloat | None
    differences: tuple[str, ...]


class RuntimeComparison(BaseModel):
    metrics: tuple[MetricComparison, ...]
    notes: tuple[str, ...]


class OutcomeComparison(OutcomeKey):
    base: PassResult
    head: PassResult
    change: Change
    pass_rate_delta: FiniteFloat
    checks: tuple[CheckChange, ...]
    runtime: RuntimeComparison | None


class ScoreResult(BaseModel):
    mean: FiniteFloat | None
    scored: int
    runs: int


class ScoreComparison(ScoreKey):
    base: ScoreResult
    head: ScoreResult
    comparable: bool
    delta: FiniteFloat | None
    differences: tuple[str, ...]
    drop: bool


class SkippedScore(ScoreKey):
    repeats: tuple[int | None, ...]
    reason: str


class DiffSummary(BaseModel):
    compared: int
    regressions: int
    improvements: int
    moved: int
    unchanged: int
    score_drops: int
    unscored_head: int


class EvalDiffReport(BaseModel):
    schema_version: Literal[1]
    base_file: str
    head_file: str
    summary: DiffSummary
    outcomes: list[OutcomeComparison]
    only_base: list[OutcomeKey]
    only_head: list[OutcomeKey]
    scores: list[ScoreComparison]
    scores_only_base: list[ScoreKey]
    scores_only_head: list[ScoreKey]
    score_drop_threshold: FiniteFloat | None
    unscored_head: list[SkippedScore]


def eval_diff_json_schema() -> dict[str, Any]:
    return EvalDiffReport.model_json_schema()


def _outcome(item: OutcomeDiff) -> OutcomeComparison:
    return OutcomeComparison(
        **item.where._asdict(),
        base=PassResult.model_validate(item.base, from_attributes=True),
        head=PassResult.model_validate(item.head, from_attributes=True),
        change=item.change,
        pass_rate_delta=item.head.pass_rate - item.base.pass_rate,
        checks=item.checks,
        runtime=RuntimeComparison.model_validate(item.runtime, from_attributes=True) if item.runtime is not None else None,
    )


def _score(item: ScoreChange) -> ScoreComparison:
    delta = item.delta if item.comparable else None
    return ScoreComparison(
        **item.at._asdict(),
        base=ScoreResult(mean=item.base.mean, scored=item.base.scored, runs=item.base_runs),
        head=ScoreResult(mean=item.head.mean, scored=item.head.scored, runs=item.head_runs),
        comparable=delta is not None,
        delta=delta,
        differences=item.differences,
        drop=item.drop,
    )


def format_diff_json(diff: Diff) -> str:
    """Serialize the comparison, without copying the underlying run reports."""
    counts = Counter(item.change for item in diff.compared)
    try:
        report = EvalDiffReport(
            schema_version=1,
            base_file=diff.base_name,
            head_file=diff.head_name,
            summary=DiffSummary(
                compared=len(diff.compared),
                regressions=counts[Change.REGRESSION],
                improvements=counts[Change.IMPROVEMENT],
                moved=counts[Change.MOVED],
                unchanged=counts[Change.SAME],
                score_drops=len(diff.score_drops),
                unscored_head=len(diff.unscored),
            ),
            outcomes=[_outcome(item) for item in diff.compared],
            only_base=[OutcomeKey(**where._asdict()) for where in diff.only_base],
            only_head=[OutcomeKey(**where._asdict()) for where in diff.only_head],
            scores=[_score(item) for item in diff.scores],
            scores_only_base=[ScoreKey(**where._asdict()) for where in diff.scores_only_base],
            scores_only_head=[ScoreKey(**where._asdict()) for where in diff.scores_only_head],
            score_drop_threshold=diff.score_drop,
            unscored_head=[SkippedScore(**item.at._asdict(), repeats=item.repeats, reason=item.reason) for item in diff.unscored],
        )
    except ValidationError as exc:
        raise EvalError("could not write the eval diff as JSON: " + exc.errors()[0]["msg"]) from exc
    return report.model_dump_json(indent=2)
