"""Judging the rubrics of the runs: a phase of its own, after the runs, that turns the answers of a judge into checks.

``mcph eval`` makes every run first. Then, for each run whose task names rubrics, a request is built for each rubric
(``mcph.eval.judge_request``), and all of them are judged together, so that

* a request that is the same as another (the same run twice, or the same rubric on the same material) is asked once;
* an answer that is in the cache (``mcph.eval.judge_cache``) is not asked at all;
* the rest are asked of the judge, ``concurrency`` at a time (``mcph.eval.judge_backend``), as many times as its
  ``samples`` say;
* an answer that is not valid (``mcph.eval.judge_answer``) is asked for once more, with what was wrong with it, and a
  judge that fails again, or times out, or exits with an error, leaves the rubric skipped with the reason: a judge that
  cannot judge is no regression of the server;
* what is left are the judgments, and ``mcph.eval.score`` makes the check of each rubric of them.

A judge that has more tools than it may stops it all (:class:`~mcph.eval.agent.SandboxViolation`).
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from mcph.eval.checks import CheckResult, JudgeRecord, Subject
from mcph.eval.config import EvalConfig, SuiteConfig
from mcph.eval.http_judge import (
    anthropic_batch_submit,
    default_url_for,
    openai_batch_submit,
    resolve_api_key,
)
from mcph.eval.judge import Judge
if TYPE_CHECKING:
    from mcph.config import Config
    from mcph.eval.json_report import BatchEntry, RunReport
from mcph.eval.judge_answer import AnswerError, parse_answer, vote
from mcph.eval.judge_backend import Ask, Backend, Reply, backend_for
from mcph.eval.judge_cache import JudgeCache, Kept, cache_key
from mcph.eval.judge_request import PROMPT_VERSION, Request, RequestError, build_request
from mcph.eval.rubric import Need, ResolvedRubric
from mcph.eval.score import fail_if_skipped, missing_material, score_rubric, unjudged
from mcph.eval.suite import EvalError, Task
from mcph.trace.text import plural

_AGAIN = "\n\nYour previous answer was not valid: {error}.\nAnswer again, with the JSON object only.\n"
"""What is added to the prompt when a judge is asked again."""


@dataclass(frozen=True)
class Chosen:
    """The judge that a suite is judged by: its name in ``eval: judges:``, and how it is set."""

    name: str
    judge: Judge


def choose_judge(config: Config | EvalConfig, option: str | None = None, suite: SuiteConfig | None = None) -> Chosen | None:
    """The judge for ``suite``: the one the command line names, else the one the suite names, else the default of ``eval``.

    ``None`` when none of them is set. Raises :class:`EvalError` when the one that is named is not among ``judges``.
    """
    eval_config = config.eval if hasattr(config, "eval") else config
    name = option or (suite.judge if suite is not None else None) or eval_config.judge
    if name is None:
        return None
    available = config.judges() if hasattr(config, "judges") and callable(config.judges) else eval_config.judges
    if name not in available:
        where = "`agents:` or `eval: judges:`" if hasattr(config, "agents") else "`eval: judges:`"
        known = f"(known: {', '.join(available)})" if available else f"(there are none: add them under {where} in mcph.yaml)"
        raise EvalError(f"no judge named {name!r} {known}")
    return Chosen(name, available[name])


@dataclass(frozen=True)
class ToJudge:
    """One run (or one recorded trace) whose rubrics are to be judged, and who judges them."""

    subject: Subject
    task: Task
    rubrics: Mapping[str, ResolvedRubric]
    """The rubrics that the task names, found, by the name the task gives each."""
    judge: Chosen
    label: str = ""
    """Which run it is, for the progress."""


@dataclass(kw_only=True)
class _Usage:
    """Usage supplied by replies to an ask, including unsuccessful attempts."""

    tokens_out: int | None = None
    tokens_in: int | None = None
    cached_input_tokens: int | None = None
    cost_usd: float | None = None
    cost_source: str | None = None


@dataclass
class _Pending(_Usage):
    """One request to one judge, which every run that has it shares."""

    request: Request
    chosen: Chosen
    label: str
    answers: dict[int, Kept] = field(default_factory=dict)
    """By sample: the answers that there are, from the cache or asked."""
    problems: dict[int, str] = field(default_factory=dict)
    """By sample: why there is no answer."""
    asked: bool = False
    """Whether any answer had to be asked for."""
    batch_id: str | None = None
    claimed: bool = False
    """Whether the first run that has the request took what it cost."""


async def judge_runs(
    items: Sequence[ToJudge],
    cache_dir: Path,
    *,
    use_cache: bool = True,
    progress: Callable[[str], None] = lambda message: None,
    backends: Callable[[Judge], Backend] = backend_for,
) -> list[dict[str, CheckResult]]:
    """For each of ``items``, the check of each rubric of its task, by the name the task gives it.

    The answers are kept in ``cache_dir`` and looked up there unless ``use_cache`` is false (they are kept either way).
    ``progress`` is told what is being done, and ``backends`` gives the backend that runs a judge. Raises
    :class:`~mcph.eval.agent.SandboxViolation` when a judge breaks its sandbox; nothing is returned then.
    """
    cache = JudgeCache(cache_dir)
    results: list[dict[str, CheckResult]] = [{} for _ in items]
    pendings: dict[tuple[str, str], _Pending] = {}
    slots: list[tuple[int, str, ResolvedRubric, dict[Need, str], _Pending]] = []
    for index, item in enumerate(items):
        missing = missing_material(item.subject, item.task)
        for name in item.task.rubrics:
            resolved = item.rubrics[name]
            try:
                request = build_request(
                    item.subject, item.task, resolved.rubric, missing, max_result_chars=item.judge.judge.max_result_chars
                )
            except RequestError as exc:
                results[index][name] = unjudged(name, str(exc), resolved.origin, _record(item.judge, 0, None, None, cached=False), resolved.rubric)
                continue
            if request is None:  # nothing that this run has can be asked: every criterion is skipped
                results[index][name] = score_rubric(name, resolved.rubric, {}, missing, resolved.origin)
                continue
            pending = pendings.setdefault((item.judge.name, request.digest), _Pending(request, item.judge, item.label))
            slots.append((index, name, resolved, missing, pending))

    by_judge: dict[str, list[_Pending]] = defaultdict(list)
    for pending in pendings.values():
        by_judge[pending.chosen.name].append(pending)
    for group in by_judge.values():
        await _ask_group(group, cache, use_cache, progress, backends)

    for index, name, resolved, missing, pending in slots:
        results[index][name] = _result(name, resolved, missing, pending)
    return results


async def _ask_group(
    group: list[_Pending],
    cache: JudgeCache,
    use_cache: bool,
    progress: Callable[[str], None],
    backends: Callable[[Judge], Backend],
) -> None:
    """Get the answers to the requests that one judge is to answer: from the cache, or by asking."""
    chosen = group[0].chosen
    judge = chosen.judge
    owners: dict[str, tuple[_Pending, int]] = {}
    asks: list[Ask] = []
    kept = 0
    for pending in group:
        for sample in range(judge.samples):
            key = cache_key(pending.request.digest, judge, sample)
            found = cache.get(key, pending.request.criteria) if use_cache else None
            if found is not None:
                pending.answers[sample] = found
                kept += 1
                continue
            pending.asked = True
            owners[key] = (pending, sample)
            asks.append(Ask(key, pending.request.prompt))
    if not asks:
        progress(f"judging with {chosen.name}: {plural(kept, 'judgment')} in the cache, none to ask")
        return
    progress(f"judging with {chosen.name}: {plural(len(asks), 'judgment')} to ask" + (f", {kept} in the cache" if kept else ""))
    backend = backends(judge)
    retries = await _ask_all(asks, owners, backend, cache, progress, chosen.name, again=False)
    if retries:
        progress(f"judging with {chosen.name}: asking again for {plural(len(retries), 'answer')} that {'was' if len(retries) == 1 else 'were'} not valid")
        await _ask_all(retries, owners, backend, cache, progress, chosen.name, again=True)


async def _ask_all(
    asks: list[Ask],
    owners: dict[str, tuple[_Pending, int]],
    backend: Backend,
    cache: JudgeCache,
    progress: Callable[[str], None],
    judge_name: str,
    *,
    again: bool,
) -> list[Ask]:
    """Ask, and take the answers: what is valid is kept, and the asks to be repeated (an answer that was not valid, the first
    time) are returned."""
    total, count = len(asks), 0

    def done(ask: Ask, reply: Reply) -> None:
        nonlocal count
        count += 1
        pending, _ = owners[ask.key]
        how = "answered" if reply.problem is None else f"failed: {reply.problem}"
        progress(f"[{count}/{total}] {judge_name}: {pending.label}: {how}")

    replies = await backend.run(asks, done)
    retries: list[Ask] = []
    for ask, reply in zip(asks, replies, strict=True):
        pending, sample = owners[ask.key]
        _count(pending, reply)
        if reply.problem is not None:
            pending.problems[sample] = reply.problem
            continue
        try:
            judgments = parse_answer(reply.text or "", pending.request.criteria)
        except AnswerError as exc:
            if again:
                pending.problems[sample] = f"{exc} (asked twice)"
            else:
                retries.append(Ask(ask.key, pending.request.prompt + _AGAIN.format(error=exc)))
            continue
        answer = Kept(judgments, reply.model)
        pending.answers[sample] = answer
        cache.put(ask.key, answer)
    return retries


def _count(pending: _Usage, reply: Reply) -> None:
    """Add what a reply cost to what the request has cost so far (``None`` while no reply has said)."""
    if reply.tokens_out is not None:
        pending.tokens_out = (pending.tokens_out or 0) + reply.tokens_out
    if reply.tokens_in is not None:
        pending.tokens_in = (pending.tokens_in or 0) + reply.tokens_in
    if reply.cached_input_tokens is not None:
        pending.cached_input_tokens = (pending.cached_input_tokens or 0) + reply.cached_input_tokens
    if reply.cost_usd is not None:
        pending.cost_usd = (pending.cost_usd or 0.0) + reply.cost_usd
        pending.cost_source = reply.cost_source


def _result(name: str, resolved: ResolvedRubric, missing: Mapping[Need, str], pending: _Pending) -> CheckResult:
    """The check of a rubric, from what became of its request. What the request cost is the first run's; for the others
    that have it, nothing was asked."""
    first = not pending.claimed
    pending.claimed = True
    tokens_out, cost_usd = (pending.tokens_out, pending.cost_usd) if first else (None, None)
    usage = dict(
        tokens_in=pending.tokens_in if first else None,
        cached_input_tokens=pending.cached_input_tokens if first else None,
        cost_source=pending.cost_source if first else None,
        pending=True if pending.batch_id is not None else None,
    )
    answers = [pending.answers[sample] for sample in sorted(pending.answers)]
    cached = not (first and pending.asked)
    if not answers:
        reason = next(iter(pending.problems.values()), "no answer")
        record = _record(pending.chosen, 0, tokens_out, cost_usd, cached=not first, **usage)
        return unjudged(name, f"the judge failed: {reason}", resolved.origin, record, resolved.rubric)
    model = next((kept.model for kept in answers if kept.model), pending.chosen.judge.model)
    record = _record(pending.chosen, len(answers), tokens_out, cost_usd, cached=cached, model=model, **usage)
    return score_rubric(name, resolved.rubric, vote([kept.judgments for kept in answers]), missing, resolved.origin, record)


async def submit_batch_runs(
    items: Sequence[ToJudge],
    cache_dir: Path,
    *,
    indices: Sequence[int] | None = None,
    use_cache: bool = True,
    progress: Callable[[str], None] = lambda message: None,
) -> tuple[list[dict[str, CheckResult]], list[BatchEntry]]:
    """Submit uncached rubric judgments as provider batches and return partial check results and batch entries."""
    cache = JudgeCache(cache_dir)
    results: list[dict[str, CheckResult]] = [{} for _ in items]
    pendings: dict[tuple[str, str], _Pending] = {}
    slots: list[tuple[int, str, ResolvedRubric, dict[Need, str], _Pending]] = []
    for index, item in enumerate(items):
        missing = missing_material(item.subject, item.task)
        for name in item.task.rubrics:
            resolved = item.rubrics[name]
            try:
                request = build_request(
                    item.subject, item.task, resolved.rubric, missing, max_result_chars=item.judge.judge.max_result_chars
                )
            except RequestError as exc:
                results[index][name] = unjudged(name, str(exc), resolved.origin, _record(item.judge, 0, None, None, cached=False), resolved.rubric)
                continue
            if request is None:
                results[index][name] = score_rubric(name, resolved.rubric, {}, missing, resolved.origin)
                continue
            pending = pendings.setdefault((item.judge.name, request.digest), _Pending(request, item.judge, item.label))
            slots.append((index, name, resolved, missing, pending))

    by_judge: dict[str, list[_Pending]] = defaultdict(list)
    for pending in pendings.values():
        by_judge[pending.chosen.name].append(pending)

    from mcph.eval.json_report import BatchEntry, BatchTarget, BatchWork

    result_indices = indices if indices is not None else range(len(items))
    if len(result_indices) != len(items):
        raise ValueError("indices must match the submitted items")
    batches: list[BatchEntry] = []
    for group in by_judge.values():
        chosen = group[0].chosen
        judge = chosen.judge
        if judge.preset not in ("openai", "anthropic"):
            raise EvalError(
                f"--batch-submit requires a provider batch judge (preset: openai or anthropic), "
                f"but judge {chosen.name!r} uses {judge.kind}"
            )
        owners: dict[str, tuple[_Pending, int]] = {}
        asks: list[Ask] = []
        kept = 0
        for pending in group:
            for sample in range(judge.samples):
                key = cache_key(pending.request.digest, judge, sample)
                found = cache.get(key, pending.request.criteria) if use_cache else None
                if found is not None:
                    pending.answers[sample] = found
                    kept += 1
                    continue
                pending.asked = True
                owners[key] = (pending, sample)
                asks.append(Ask(key, pending.request.prompt))
        if not asks:
            progress(f"judging with {chosen.name}: {plural(kept, 'judgment')} in the cache, none to submit")
            continue
        model = judge.model or ""
        url = default_url_for(judge.preset, judge.url)
        api_key = resolve_api_key(judge.preset, judge.api_key)
        if judge.preset == "anthropic":
            batch_id = await anthropic_batch_submit(asks, model, url, api_key, judge.timeout)
        else:
            batch_id = await openai_batch_submit(asks, model, url, api_key, judge.timeout)
        progress(f"submitted {plural(len(asks), 'judgment')} to {chosen.name} ({judge.preset}) in batch {batch_id}")
        works = []
        for pending in group:
            if not pending.asked:
                continue
            matching = [(result_indices[index], name, resolved, missing) for index, name, resolved, missing, p in slots if p is pending]
            if not matching:
                continue
            works.append(BatchWork(
                targets=[BatchTarget(
                    result_index=index, check=f"rubric.{name}",
                    rubric=resolved.rubric.model_dump(mode="json"),
                    missing={need.value: reason for need, reason in missing.items()},
                ) for index, name, resolved, missing in matching],
                sample_keys=[cache_key(pending.request.digest, judge, sample) for sample in range(judge.samples)],
                submitted_keys=[ask.key for ask in asks if owners[ask.key][0] is pending],
                asked=list(pending.request.criteria),
            ))
            pending.batch_id = batch_id
        batches.append(
            BatchEntry(
                id=batch_id,
                provider=judge.preset,
                judge=chosen.name,
                model=model,
                url=url,
                status="submitted",
                submitted_at=datetime.now(UTC),
                asks_count=len(asks),
                works=works,
            )
        )
        for ask in asks:
            pending, sample = owners[ask.key]
            pending.problems[sample] = f"submitted in batch {batch_id}"

    for index, name, resolved, missing, pending in slots:
        results[index][name] = _result(name, resolved, missing, pending)
    return results, batches


def _record(
    chosen: Chosen,
    samples: int,
    tokens_out: int | None,
    cost_usd: float | None,
    *,
    cached: bool,
    model: str | None = None,
    tokens_in: int | None = None,
    cached_input_tokens: int | None = None,
    cost_source: str | None = None,
    pending: bool | None = None,
) -> JudgeRecord:
    cost = None if cost_usd is None else round(cost_usd, 6)
    return JudgeRecord(
        chosen.name, chosen.judge.kind, model or chosen.judge.model, PROMPT_VERSION, samples, tokens_out, cost, cached,
        tokens_in, cached_input_tokens, cost_source, pending,
        chosen.judge.max_budget_usd if chosen.judge.kind == "claude" else None,
    )


async def collect_batch_report(
    report: RunReport,
    cache_dir: Path,
    *,
    timeout: float = 3600.0,
    progress: Callable[[str], None] = lambda message: None,
) -> RunReport:
    """Poll provider Batch APIs for pending batches, download results, populate cache, and update the report."""
    if not report.batches:
        raise EvalError("report has no submitted batches to judge")

    from mcph.eval.http_judge import (
        anthropic_batch_poll,
        anthropic_batch_results,
        openai_batch_poll,
        openai_batch_results,
    )
    from dataclasses import replace

    from mcph.eval.checks import Verdict
    from mcph.eval.json_report import build_run_report, report_results
    from mcph.eval.rubric import Rubric

    raw_results = report_results(report)
    if any(batch.status != "completed" and batch.works is None for batch in report.batches) and any(
        check.judge is not None and (
            check.judge.pending or check.verdict is Verdict.SKIPPED or "submitted in batch" in check.reason
            or any("submitted in batch" in problem for problem in check.problems)
        )
        for result in raw_results for check in result.checks
    ):
        raise EvalError("this batch report predates saved ask keys; cannot safely attribute replies to rubrics: rerun with a newer mcph")
    cache = JudgeCache(cache_dir)
    updated_batches = []
    replies_by_batch: dict[str, dict[str, Reply]] = {}

    for batch in report.batches:
        if batch.status == "completed":
            updated_batches.append(batch)
            continue

        model = batch.model or ""
        url = default_url_for(batch.provider, batch.url)
        api_key = resolve_api_key(batch.provider, None)
        interval = 2.0
        elapsed = 0.0

        progress(f"polling batch {batch.id} ({batch.provider})...")
        while elapsed < timeout:
            if batch.provider == "anthropic":
                status = await anthropic_batch_poll(batch.id, url, api_key, timeout)
            else:
                status = await openai_batch_poll(batch.id, url, api_key, timeout)

            if status.is_done:
                if not status.is_successful:
                    raise EvalError(f"batch {batch.id} ({batch.provider}) failed: {status.error_message or status.status}")
                # Download results
                progress(f"batch {batch.id} completed: downloading results...")
                if batch.provider == "anthropic":
                    replies = await anthropic_batch_results(batch.id, model, url, api_key, timeout)
                else:
                    if not status.output_file_id:
                        raise EvalError(f"batch {batch.id} completed but no output_file_id was returned")
                    replies = await openai_batch_results(status.output_file_id, model, url, api_key, timeout)

                known_keys = {key for work in batch.works or [] for key in work.submitted_keys}
                unexpected = set(replies) - known_keys if batch.works is not None else set()
                if unexpected:
                    raise EvalError(f"batch {batch.id} returned unknown ask keys: {len(unexpected)} unmatched replies")
                replies_by_batch[batch.id] = replies
                updated_batches.append(batch.model_copy(update={"status": "completed", "output_file_id": status.output_file_id}))
                break

            progress(f"batch {batch.id} in progress ({status.completed}/{status.total} completed, elapsed {elapsed:.0f}s)...")
            await asyncio.sleep(interval)
            elapsed += interval
            interval = min(interval * 1.5, 30.0)
        else:
            raise EvalError(f"batch {batch.id} ({batch.provider}) timed out after {timeout}s")

    changed: dict[int, dict[str, CheckResult]] = defaultdict(dict)
    for batch in report.batches:
        if batch.status == "completed":
            continue  # results and usage of an already collected batch are already in the report
        for work in batch.works or []:
            answers: list[Kept] = []
            usage = _Usage()
            problems: list[str] = []
            for key in work.sample_keys:
                if key in work.submitted_keys:
                    reply = replies_by_batch[batch.id].get(key)
                    if reply is None:
                        problems.append("batch returned no reply")
                        continue
                    _count(usage, reply)  # count usage even for a paid failure or an invalid answer
                    if reply.problem:
                        problems.append(reply.problem)
                        continue
                    try:
                        judgments = parse_answer(reply.text or "", work.asked)
                    except AnswerError as exc:
                        problems.append(str(exc))
                        continue
                    kept = Kept(judgments, reply.model)
                    cache.put(key, kept)
                else:
                    kept = cache.get(key, work.asked)
                    if kept is None:
                        problems.append("the cached judgment is no longer available")
                        continue
                answers.append(kept)
            for position, target in enumerate(work.targets):
                if target.result_index >= len(raw_results):
                    raise EvalError(f"batch {batch.id} refers to missing result {target.result_index}")
                original = next((c for c in raw_results[target.result_index].checks if c.id == target.check), None)
                if original is None or original.judge is None or original.rubric is None:
                    raise EvalError(f"batch {batch.id} refers to missing check {target.check!r}")
                owner = position == 0
                rubric = Rubric.model_validate(target.rubric)
                missing = {Need(name): reason for name, reason in target.missing.items()}
                record = replace(
                    original.judge,
                    model=next((a.model for a in answers if a.model), original.judge.model),
                    samples=len(answers),
                    tokens_out=usage.tokens_out if owner else None,
                    tokens_in=usage.tokens_in if owner else None,
                    cached_input_tokens=usage.cached_input_tokens if owner else None,
                    cost_usd=round(usage.cost_usd, 6) if owner and usage.cost_usd is not None else None,
                    cost_source=usage.cost_source if owner else None,
                    cached=not owner,
                    pending=None,
                )
                if answers:
                    updated = score_rubric(
                        target.check.removeprefix("rubric."), rubric, vote([a.judgments for a in answers]),
                        missing, original.rubric, record,
                    )
                else:
                    updated = unjudged(
                        target.check.removeprefix("rubric."),
                        f"the judge failed: {problems[0] if problems else 'no answer'}",
                        original.rubric, record, rubric,
                    )
                changed[target.result_index][target.check] = (
                    fail_if_skipped(updated) if original.verdict is Verdict.FAIL and original.judge.pending else updated
                )

    rescored = [replace(result, checks=tuple(changed[index].get(check.id, check) for check in result.checks))
                for index, result in enumerate(raw_results)]
    return build_run_report(rescored, now=report.created, batches=updated_batches)
