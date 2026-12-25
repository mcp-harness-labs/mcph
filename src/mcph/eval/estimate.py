"""Inspect the targets of an eval plan without running its agents or judges."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from mcph.config import Config
from mcph.eval.live import Plan
from mcph.mcp_client import DEFAULT_TIMEOUT_SECONDS, ServerError, ServerSnapshot, ToolInfo, snapshot_server
from mcph.trace.text import plural


async def inspect_plan(
    config: Config,
    plan: Plan,
    *,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> dict[str, ServerSnapshot]:
    """Inspect each required server once; return snapshots for the targets the agent would see.

    Replay cells do not need a live target and are absent from ``plan.targets``. The gateway's
    exposed names are derived from the upstream snapshots as in ``mcph server inspect``.
    """
    names = {
        server.name for server in config.servers
        if any(target.gateway or target.entry == server.name for target in plan.targets.values())
    }
    upstreams: dict[str, ServerSnapshot] = {}
    for server in config.servers:
        if server.name in names:
            try:
                upstreams[server.name] = await snapshot_server(server, cwd=config.base_dir, timeout=timeout)
            except ServerError as exc:
                raise ServerError(f"{server.name}: {exc.message}", exc.stderr_tail) from exc

    targets = {}
    for name, target in plan.targets.items():
        if not target.gateway:
            targets[name] = upstreams[name]
            continue
        tools = tuple(
            ToolInfo(
                name=f"{server.name}_{tool.name}" if len(config.servers) > 1 else tool.name,
                description=tool.description,
                input_schema=tool.input_schema,
            )
            for server in config.servers
            for tool in upstreams[server.name].tools
        )
        targets[name] = ServerSnapshot(None, None, None, 0.0, tools, transport="gateway")
    return targets


@dataclass(frozen=True)
class CellPlan:
    """The planned runs of one cell of a suite."""

    suite: str
    cell: str
    runs: int
    tasks: int
    judgments: int
    """The most the judge can be asked."""
    judge: str | None
    snapshot: ServerSnapshot | None
    """The tools of the target; ``None`` for a replay."""


def plan_cells(plan: Plan, targets: dict[str, ServerSnapshot]) -> list[CellPlan]:
    by_cell = defaultdict(list)
    for run in plan.runs:
        by_cell[run.cell.suite, run.cell.id].append(run)
    cells = []
    for (suite, cell), runs in by_cell.items():
        chosen = plan.judges.get(suite)
        judgments = sum(len(run.rubrics) for run in runs) * chosen.judge.samples if chosen else 0
        cells.append(CellPlan(
            suite, cell, len(runs), len({run.task.id for run in runs}), judgments,
            chosen.name if chosen else None, targets.get(runs[0].cell.target),
        ))
    return cells


def format_estimate(plan: Plan, targets: dict[str, ServerSnapshot]) -> str:
    """Show exact plan counts and heuristic tool-definition footprints, not forecast spend."""
    lines = [plan.describe()]
    if targets:
        lines.append("Current tool definitions (heuristic, per tools/list; not billed tokens):")
        for name, snapshot in targets.items():
            lines.append(f"  {name}: {plural(len(snapshot.tools), 'tool')}, ~{snapshot.tools_tokens} schema tokens")
    else:
        lines.append("No live targets to inspect (replay only).")

    lines.append("Planned cells:")
    for cell in plan_cells(plan, targets):
        footprint = f", ~{cell.snapshot.tools_tokens} schema tokens per tools/list" if cell.snapshot else " (replay)"
        judge = f", up to {plural(cell.judgments, 'judgment')} by {cell.judge}" if cell.judgments else ""
        lines.append(f"  {cell.suite} / {cell.cell}: {plural(cell.runs, 'run')}, {plural(cell.tasks, 'task')}{footprint}{judge}")
    lines.append("Judgment counts are upper bounds; caches, deduplication and missing material can reduce actual calls.")
    lines.append("Inspection contacts/starts the selected MCP servers. No agent or judge runs; no USD forecast or report is produced.")
    return "\n".join(lines)
