"""Like-for-like comparisons of the runtime evidence saved in eval reports."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from math import isfinite
from statistics import mean
from typing import Literal

from mcph.eval.json_report import BatchEntry, CellEntry, CheckEntry, OutcomeEntry, RunReport, TraceEntry
from mcph.eval.measure import MCPFootprint, ToolListSize

_Number = int | float
MetricUnit = Literal["bytes", "tokens", "usd"]
_COSTS = (("cli_reported", "CLI-reported USD"), ("local_estimate", "locally estimated USD"))


@dataclass(frozen=True)
class _Reading:
    value: _Number | None = None
    note: str | None = None


@dataclass(frozen=True)
class Average:
    value: float | None
    known: int
    runs: int
    notes: tuple[str, ...]

    @property
    def complete(self) -> bool:
        return self.known == self.runs and self.runs > 0 and not self.notes


@dataclass(frozen=True)
class MetricChange:
    id: str
    label: str
    unit: MetricUnit
    base: Average
    head: Average
    differences: tuple[str, ...] = ()
    rubric: str | None = None

    @property
    def delta(self) -> float | None:
        if self.differences or not self.base.complete or not self.head.complete:
            return None
        if self.base.value is None or self.head.value is None:
            return None
        return self.head.value - self.base.value


@dataclass(frozen=True)
class RuntimeDiff:
    metrics: tuple[MetricChange, ...]
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class _Batch:
    provider: str
    status: str
    samples: int
    submitted: int


@dataclass(frozen=True)
class _Side:
    cell: CellEntry | None
    traces: list[tuple[int, TraceEntry]]
    runs: int
    batches: dict[tuple[int, str], _Batch]
    unlinked_batches: set[str]

    @property
    def entries(self) -> list[TraceEntry]:
        return [trace for _, trace in self.traces]


class RuntimeReport:
    """Index saved evidence once, including batch ownership by result index and check ID."""

    def __init__(self, report: RunReport) -> None:
        self._traces: dict[tuple[str | None, str | None, str | None], list[tuple[int, TraceEntry]]] = defaultdict(list)
        for index, trace in enumerate(report.results):
            self._traces[trace.suite, trace.task, trace.cell].append((index, trace))
        self._cells = {(cell.suite, cell.id): cell for cell in report.cells or ()}
        self._batches = {
            (target.result_index, target.check): _Batch(batch.provider, batch.status, len(work.sample_keys), len(work.submitted_keys))
            for batch in report.batches or () for work in batch.works or () for target in work.targets
        }
        self._unlinked_batches = {batch.judge for batch in report.batches or () if not batch.works}

    def side(self, outcome: OutcomeEntry) -> _Side:
        return _Side(self._cells.get((outcome.suite, outcome.cell)), self._traces.get((outcome.suite, outcome.task, outcome.cell), []),
                     outcome.runs, self._batches, self._unlinked_batches)


def _average(readings: Sequence[_Reading], runs: int) -> Average:
    values = [r.value for r in readings if r.value is not None and isfinite(r.value) and r.value >= 0]
    notes = dict.fromkeys(r.note for r in readings if r.note)
    if len(readings) != runs:
        notes["result count does not match the report"] = None
    if not notes and (len(values) != runs or not runs):
        notes["missing or partial measurements"] = None
    return Average(mean(values) if values else None, len(values), runs, tuple(notes))


def _metric[T](metric_id: str, label: str, unit: MetricUnit, sides: tuple[_Side, _Side],
               groups: tuple[Sequence[T], Sequence[T]], read: Callable[[T], _Reading],
               differences: tuple[str, ...], *, rubric: str | None = None) -> MetricChange:
    base, head = (_average([read(item) for item in group], side.runs) for side, group in zip(sides, groups, strict=True))
    return MetricChange(metric_id, label, unit, base, head, differences, rubric)


def _peak(footprint: MCPFootprint) -> ToolListSize | None:
    if (index := footprint.peak) is not None and 0 <= index < len(footprint.lists):
        observation = footprint.lists[index]
        if observation.complete and not observation.redacted:
            return observation
    return None


def _footprint(trace: TraceEntry, field: str) -> _Reading:
    if (footprint := trace.mcp_footprint) is None:
        return _Reading(note="MCP footprint not saved")
    if field == "replies":
        sizes = [reply.frame_bytes for reply in footprint.replies]
        if any(size is None for size in sizes):
            return _Reading(note="some tool calls have no saved reply size")
        return _Reading(sum(size for size in sizes if size is not None))
    if (peak := _peak(footprint)) is None:
        return _Reading(note="no complete unredacted tools/list")
    return _Reading(getattr(peak, field))


def _exposure(entries: Sequence[TraceEntry]) -> set[tuple[tuple[str, int | None, int | None], ...]]:
    return {
        tuple((tool.name, tool.serialized_bytes, tool.estimated_tokens)
              for tool in sorted(observation.definitions, key=lambda tool: tool.name))
        for trace in entries if trace.mcp_footprint is not None
        for observation in trace.mcp_footprint.lists if observation.complete and not observation.redacted
    }


def _agent(trace: TraceEntry, field: str, source: str | None) -> _Reading:
    if trace.run is None or (usage := trace.run.usage) is None:
        return _Reading(note="agent usage not saved")
    if usage.source == "replay":
        return _Reading(note="replay: original agent usage and spend unknown")
    if source is not None and usage.cost_source != source:
        return _Reading(note=_other_cost_source(usage.cost_usd, usage.cost_source))
    value = getattr(usage, field)
    if trace.run.timed_out or trace.run.problem is not None:
        return _Reading(value, "agent run did not complete normally")
    if usage.source == "unknown":
        return _Reading(value, "agent usage source unknown")
    return _Reading(value)


def _other_cost_source(value: float | None, source: str | None) -> str | None:
    if value is None:
        return None
    return "different cost source" if source else "cost provenance not saved"


def _agent_context(sides: tuple[_Side, _Side], entries: tuple[list[TraceEntry], list[TraceEntry]]) -> tuple[str, ...]:
    def model(side: _Side, trace: TraceEntry) -> str | None:
        usage = trace.run.usage if trace.run else None
        return (usage.model if usage else None) or (side.cell.model if side.cell else None)

    models = [{model(side, trace) for trace in group} for side, group in zip(sides, entries, strict=True)]
    # A replay command's argument is the recorded trace, not a change of agent setup.
    runners = [{(tuple(run.command[:1] if run.usage and run.usage.source == "replay" else run.command), run.prompt)
                for t in group if (run := t.run)} for group in entries]
    sources = [{t.run.usage.source for t in group if t.run and t.run.usage} for group in entries]
    caps = [{t.run.usage.budget_cap_usd for t in group if t.run and t.run.usage} for group in entries]
    notes = []
    for values, reason in ((runners, "agent command or task prompt changed"), (models, "agent model changed"),
                           (sources, "agent usage source changed"), (caps, "agent budget cap changed")):
        if values[0] and values[1] and values[0] != values[1]:
            notes.append(reason)
    if any(len(side - {None}) > 1 for side in models):
        notes.append("multiple agent models recorded")
    return tuple(notes)


@dataclass(frozen=True)
class _Judgment:
    check: CheckEntry | None
    batch: _Batch | None
    unlinked: bool


def _judgments(side: _Side, check_id: str) -> list[_Judgment]:
    return [
        _Judgment(check, side.batches.get((index, check_id)), bool(check and check.judge and check.judge.name in side.unlinked_batches))
        for index, trace in side.traces for check in (next((c for c in trace.checks if c.id == check_id), None),)
    ]


def _judge(item: _Judgment, field: str, source: str | None) -> _Reading:
    if not item.check or (judge := item.check.judge) is None:
        return _Reading(note="no recorded judgment")
    batch = item.batch
    if judge.pending or (batch and batch.status != "completed"):
        return _Reading(note="judge batch pending or not collected")
    matching_source = source is None or judge.cost_source == source
    value = getattr(judge, field) if matching_source else None
    if item.unlinked and batch is None:
        return _Reading(value, "batch evidence cannot be linked to this judgment")
    if batch and judge.samples < batch.samples:
        return _Reading(value, "judge batch returned incomplete samples")
    if not judge.samples:
        return _Reading(value, "judge gave no usable answers")
    if judge.cached:
        return _Reading(0 if source is None else None, "reused judgment: no new spend")
    if not matching_source:
        return _Reading(note=_other_cost_source(judge.cost_usd, judge.cost_source))
    if (batch.submitted if batch else judge.samples) > 1:
        return _Reading(value, "per-sample usage coverage not saved")
    return _Reading(value)


def _judge_context(groups: tuple[list[_Judgment], list[_Judgment]]) -> tuple[str, ...]:
    setups, modes = [], []
    for group in groups:
        setups.append({(judge.name, judge.kind, judge.model, judge.prompt_version, judge.samples, judge.budget_cap_usd,
                        check.rubric.hash if check.rubric else None)
                       for item in group if (check := item.check) and (judge := check.judge)})
        modes.append({(judge.cached, item.batch.provider if item.batch else None,
                       item.batch.submitted if item.batch else None)
                      for item in group if item.check and (judge := item.check.judge)})
    notes = []
    if setups[0] and setups[1] and setups[0] != setups[1]:
        notes.append("judge, rubric, or sample count changed")
    if any(len(side) > 1 for side in setups):
        notes.append("multiple judge setups recorded")
    if modes[0] and modes[1] and modes[0] != modes[1]:
        notes.append("judge cache reuse or batch mode changed")
    if any(len(side) > 1 for side in modes):
        notes.append("multiple judge cache or batch modes recorded")
    return tuple(notes)


def compare_runtime(base: _Side, head: _Side) -> RuntimeDiff | None:
    sides = base, head
    entries = base.entries, head.entries
    all_entries = [*entries[0], *entries[1]]
    footprint = any(t.mcp_footprint is not None for t in all_entries)
    agent = any(t.run and t.run.usage is not None for t in all_entries)
    checks = [check for trace in all_entries for check in trace.checks if check.judge is not None]
    measured_judge = any(c.judge and any(getattr(c.judge, field) is not None for field in (
        "pending", "tokens_in", "cached_input_tokens", "cost_source", "budget_cap_usd",
    )) for c in checks)
    if not (footprint or agent or measured_judge):
        return None  # Historical reports: keep the outcome/score-only output.

    context = []
    if base.cell and head.cell and base.cell.target != head.cell.target:
        context.append("matrix target changed")
    modes = [{t.run.usage.source == "replay" for t in group if t.run and t.run.usage} for group in entries]
    if modes[0] and modes[1] and modes[0] != modes[1]:
        context.append("live and replay evidence differ")
    before, after = map(_exposure, entries)
    exposure = ("observed tool names or definition sizes changed",) if before and after and before != after else ()
    shared = tuple(context)
    workload = (*shared, *exposure, *_agent_context(sides, entries))

    metrics = []
    if footprint:
        for field, metric_id, label, unit in (
            ("serialized_bytes", "mcp.peak_definition_bytes", "MCP peak definitions (estimated serialized bytes)", "bytes"),
            ("estimated_tokens", "mcp.peak_definition_tokens", "MCP peak definitions (heuristic tokens, not billed)", "tokens"),
            ("replies", "mcp.reply_frame_bytes", "MCP replies (original frame bytes)", "bytes"),
        ):
            metrics.append(_metric(metric_id, label, unit, sides, entries, lambda t: _footprint(t, field),
                                   workload if field == "replies" else shared))
    if agent:
        for field in ("input_tokens", "cached_input_tokens", "output_tokens"):
            metrics.append(_metric(f"agent.{field}", f"Agent reported {field.replace('_', ' ')}", "tokens",
                                   sides, entries, lambda t: _agent(t, field, None), workload))
        sources = {t.run.usage.cost_source for t in all_entries if t.run and t.run.usage} - {None}
        for source, label in ([(source, label) for source, label in _COSTS if source in sources]
                              if sources else [("unspecified", "USD cost")]):
            metrics.append(_metric(f"agent.cost.{source}", f"Agent {label}", "usd",
                                   sides, entries, lambda t: _agent(t, "cost_usd", source), workload))

    for check_id in dict.fromkeys(c.id for c in checks if c.id.startswith("rubric.")):
        groups = _judgments(base, check_id), _judgments(head, check_id)
        judge_context = (*workload, *_judge_context(groups))
        name = check_id.removeprefix("rubric.")
        for field, key in (("tokens_in", "input_tokens"), ("cached_input_tokens", "cached_input_tokens"), ("tokens_out", "output_tokens")):
            metrics.append(_metric(f"judge.{key}", f"Judge ({name}) reported {key.replace('_', ' ')}", "tokens",
                                   sides, groups, lambda j: _judge(j, field, None), judge_context, rubric=name))
        sources = {c.judge.cost_source for c in checks if c.id == check_id and c.judge}
        for source, label in [(source, label) for source, label in _COSTS if source in sources] or [("unspecified", "USD cost")]:
            metrics.append(_metric(f"judge.cost.{source}", f"Judge ({name}) {label}", "usd",
                                   sides, groups, lambda j: _judge(j, "cost_usd", source), judge_context, rubric=name))
    return RuntimeDiff(tuple(metrics), exposure)
