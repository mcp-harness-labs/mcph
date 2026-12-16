"""Server inspection snapshot models, versioned JSON schema, reader, and snapshot diffing."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from mcph.tokens import estimate_tool_tokens

SCHEMA_VERSION: Literal[1] = 1


class InspectError(Exception):
    """An inspect snapshot file could not be read, parsed, or compared."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class _Model(BaseModel):
    model_config = ConfigDict(extra="ignore")


class StatsEntry(_Model):
    chars: int = 0
    words: int = 0
    tokens: int = 0
    tokens_min: int = 0
    tokens_max: int = 0


class AnnotationsEntry(_Model):
    read_only_hint: bool | None = None
    destructive_hint: bool | None = None
    idempotent_hint: bool | None = None
    open_world_hint: bool | None = None

    def active_hints(self) -> list[str]:
        hints: list[str] = []
        if self.read_only_hint:
            hints.append("read-only")
        if self.destructive_hint:
            hints.append("destructive")
        if self.idempotent_hint:
            hints.append("idempotent")
        if self.open_world_hint:
            hints.append("open-world")
        return hints


class ToolEntry(_Model):
    name: str
    description: str | None = None
    title: str | None = None
    estimated_tokens: int = 0
    stats: StatsEntry | None = None
    annotations: AnnotationsEntry = Field(default_factory=AnnotationsEntry)
    input_schema: dict[str, Any] = Field(default_factory=dict)
    output_schema: dict[str, Any] | None = None


class InspectSnapshot(_Model):
    schema_version: Literal[1] = SCHEMA_VERSION
    server: str
    transport: str = "stdio"
    server_name: str | None = None
    server_version: str | None = None
    protocol_version: str | None = None
    startup_seconds: float = 0.0
    tools_count: int = 0
    tools_tokens: int = 0
    stats: StatsEntry | None = None
    tools: list[ToolEntry] = Field(default_factory=list)


def inspect_snapshot_json_schema() -> dict[str, Any]:
    """Return the JSON Schema for inspect snapshot JSON artifacts."""
    return InspectSnapshot.model_json_schema()


def read_inspect_snapshot(path: str | os.PathLike[str]) -> InspectSnapshot:
    """Read and validate a server inspect snapshot from a JSON file.

    Supports both versioned snapshots (`schema_version: 1`) and legacy unversioned
    snapshots produced by `mcph server inspect SERVER --json`.
    """
    snap_path = Path(path)
    try:
        text = snap_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise InspectError(f"Snapshot not found: {snap_path}") from None
    except UnicodeDecodeError:
        raise InspectError(f"{snap_path} is not an inspect snapshot: it is not text (UTF-8)") from None
    except OSError as exc:
        raise InspectError(f"Cannot read snapshot {snap_path}: {exc.strerror or exc}") from exc

    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise InspectError(
            f"{snap_path} is not an inspect snapshot: it is not JSON ({exc.msg}, line {exc.lineno}, column {exc.colno})"
        ) from exc

    if not isinstance(data, dict):
        raise InspectError(f"{snap_path} is not an inspect snapshot: top level is not a JSON object")

    if "schema_version" in data:
        if data["schema_version"] != SCHEMA_VERSION:
            raise InspectError(
                f"{snap_path} is of version {data['schema_version']!r} of the inspect snapshot, and this mcph reads version {SCHEMA_VERSION}"
            )
    else:
        # Backward compatibility for unversioned inspect snapshots:
        if "server" not in data or "tools" not in data or not isinstance(data.get("tools"), list):
            raise InspectError(f"{snap_path} is not an inspect snapshot: missing 'server' or 'tools'")
        data["schema_version"] = SCHEMA_VERSION

    try:
        snapshot = InspectSnapshot.model_validate(data)
    except Exception as exc:
        raise InspectError(f"{snap_path} is not a valid inspect snapshot: {exc}") from exc

    # Ensure estimated_tokens is populated
    computed_tools: list[ToolEntry] = []
    for tool in snapshot.tools:
        est = tool.estimated_tokens
        if not est and (tool.name or tool.description or tool.input_schema):
            est = estimate_tool_tokens(tool.name, tool.description, tool.input_schema)
        computed_tools.append(tool.model_copy(update={"estimated_tokens": est}))

    total_tokens = snapshot.tools_tokens
    if not total_tokens and computed_tools:
        total_tokens = sum(t.estimated_tokens for t in computed_tools)

    return snapshot.model_copy(
        update={
            "tools": computed_tools,
            "tools_count": len(computed_tools),
            "tools_tokens": total_tokens,
        }
    )


def normalize_schema(val: Any) -> Any:
    """Recursively sort dictionary keys in JSON Schema structures for key-order-agnostic comparisons."""
    if isinstance(val, dict):
        return {k: normalize_schema(v) for k, v in sorted(val.items())}
    if isinstance(val, list):
        return [normalize_schema(item) for item in val]
    return val


@dataclass(frozen=True)
class ParamDiff:
    name: str
    kind: Literal["added", "removed", "modified"]
    details: tuple[str, ...] = ()


@dataclass(frozen=True)
class ToolDiff:
    name: str
    base_tokens: int
    head_tokens: int
    token_delta: int
    title_change: tuple[str | None, str | None] | None = None
    description_change: tuple[str | None, str | None] | None = None
    param_diffs: tuple[ParamDiff, ...] = ()
    schema_notes: tuple[str, ...] = ()
    output_schema_change: str | None = None
    annotations_added: tuple[str, ...] = ()
    annotations_removed: tuple[str, ...] = ()

    @property
    def is_changed(self) -> bool:
        return bool(
            self.title_change
            or self.description_change
            or self.param_diffs
            or self.schema_notes
            or self.output_schema_change
            or self.annotations_added
            or self.annotations_removed
        )


@dataclass(frozen=True)
class ServerDiff:
    base_name: str
    head_name: str
    base: InspectSnapshot
    head: InspectSnapshot
    server_name_differs: bool
    added_tools: tuple[ToolEntry, ...]
    removed_tools: tuple[ToolEntry, ...]
    modified_tools: tuple[ToolDiff, ...]
    unchanged_tools: tuple[str, ...]
    base_tokens: int
    head_tokens: int
    tokens_delta: int

    @property
    def has_changes(self) -> bool:
        return bool(self.added_tools or self.removed_tools or self.modified_tools)


def _diff_input_schemas(
    base_schema: dict[str, Any],
    head_schema: dict[str, Any],
) -> tuple[tuple[ParamDiff, ...], tuple[str, ...]]:
    param_diffs: list[ParamDiff] = []
    schema_notes: list[str] = []

    base_norm = normalize_schema(base_schema)
    head_norm = normalize_schema(head_schema)
    if base_norm == head_norm:
        return (), ()

    if isinstance(base_schema, dict) and isinstance(head_schema, dict):
        base_props = base_schema.get("properties", {})
        head_props = head_schema.get("properties", {})
        base_req = set(base_schema.get("required", []))
        head_req = set(head_schema.get("required", []))

        if isinstance(base_props, dict) and isinstance(head_props, dict):
            # Added params
            for name in head_props:
                if name not in base_props:
                    p_schema = head_props[name]
                    p_type = p_schema.get("type", "any") if isinstance(p_schema, dict) else "any"
                    is_req = name in head_req
                    req_str = "required" if is_req else "optional"
                    param_diffs.append(ParamDiff(name=name, kind="added", details=(f"{p_type}, {req_str}",)))

            # Removed params
            for name in base_props:
                if name not in head_props:
                    param_diffs.append(ParamDiff(name=name, kind="removed", details=()))

            # Modified params
            for name in base_props:
                if name in head_props:
                    b_p = base_props[name]
                    h_p = head_props[name]
                    if normalize_schema(b_p) != normalize_schema(h_p):
                        details: list[str] = []
                        if isinstance(b_p, dict) and isinstance(h_p, dict):
                            if b_p.get("type") != h_p.get("type"):
                                details.append(f"type: {b_p.get('type', 'any')} -> {h_p.get('type', 'any')}")
                            if b_p.get("description") != h_p.get("description"):
                                details.append("description changed")
                            if b_p.get("enum") != h_p.get("enum"):
                                details.append("enum changed")
                            if b_p.get("default") != h_p.get("default"):
                                details.append(f"default: {b_p.get('default')!r} -> {h_p.get('default')!r}")
                            if not details:
                                details.append("schema constraints modified")
                        else:
                            details.append("schema modified")
                        param_diffs.append(ParamDiff(name=name, kind="modified", details=tuple(details)))

            # Required changes for common parameters
            req_added = [p for p in head_req if p not in base_req and p in base_props and p in head_props]
            req_removed = [p for p in base_req if p not in head_req and p in base_props and p in head_props]
            if req_added:
                schema_notes.append(f"required parameters added: {', '.join(repr(p) for p in req_added)}")
            if req_removed:
                schema_notes.append(f"required parameters removed: {', '.join(repr(p) for p in req_removed)}")

        # Check other top-level keys
        b_top = {k: v for k, v in base_schema.items() if k not in ("properties", "required")}
        h_top = {k: v for k, v in head_schema.items() if k not in ("properties", "required")}
        if normalize_schema(b_top) != normalize_schema(h_top):
            schema_notes.append("top-level schema constraints modified")

    if not param_diffs and not schema_notes:
        schema_notes.append("input schema modified")

    return tuple(param_diffs), tuple(schema_notes)


def _diff_annotations(
    base_ann: AnnotationsEntry,
    head_ann: AnnotationsEntry,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    base_hints = set(base_ann.active_hints())
    head_hints = set(head_ann.active_hints())
    added = tuple(sorted(head_hints - base_hints))
    removed = tuple(sorted(base_hints - head_hints))
    return added, removed


def _diff_output_schemas(
    base_schema: dict[str, Any] | None,
    head_schema: dict[str, Any] | None,
) -> str | None:
    if base_schema is None and head_schema is not None:
        return "added"
    if base_schema is not None and head_schema is None:
        return "removed"
    if base_schema is not None and head_schema is not None:
        if normalize_schema(base_schema) != normalize_schema(head_schema):
            return "modified"
    return None


def diff_server_snapshots(
    base: InspectSnapshot,
    head: InspectSnapshot,
    *,
    base_name: str = "BASE",
    head_name: str = "HEAD",
) -> ServerDiff:
    """Compare two server inspect snapshots and identify tool additions, removals, and modifications."""
    base_tools = {t.name: t for t in base.tools}
    head_tools = {t.name: t for t in head.tools}

    added = tuple(head_tools[name] for name in head_tools if name not in base_tools)
    removed = tuple(base_tools[name] for name in base_tools if name not in head_tools)

    modified: list[ToolDiff] = []
    unchanged: list[str] = []

    for name in head_tools:
        if name in base_tools:
            b = base_tools[name]
            h = head_tools[name]

            title_change = (b.title, h.title) if b.title != h.title else None
            desc_change = (b.description, h.description) if b.description != h.description else None
            p_diffs, s_notes = _diff_input_schemas(b.input_schema, h.input_schema)
            out_change = _diff_output_schemas(b.output_schema, h.output_schema)
            ann_added, ann_removed = _diff_annotations(b.annotations, h.annotations)
            tok_delta = h.estimated_tokens - b.estimated_tokens

            diff_entry = ToolDiff(
                name=name,
                base_tokens=b.estimated_tokens,
                head_tokens=h.estimated_tokens,
                token_delta=tok_delta,
                title_change=title_change,
                description_change=desc_change,
                param_diffs=p_diffs,
                schema_notes=s_notes,
                output_schema_change=out_change,
                annotations_added=ann_added,
                annotations_removed=ann_removed,
            )

            if diff_entry.is_changed:
                modified.append(diff_entry)
            else:
                unchanged.append(name)

    base_tokens = base.tools_tokens
    head_tokens = head.tools_tokens
    tokens_delta = head_tokens - base_tokens

    return ServerDiff(
        base_name=base_name,
        head_name=head_name,
        base=base,
        head=head,
        server_name_differs=(base.server != head.server),
        added_tools=added,
        removed_tools=removed,
        modified_tools=tuple(modified),
        unchanged_tools=tuple(unchanged),
        base_tokens=base_tokens,
        head_tokens=head_tokens,
        tokens_delta=tokens_delta,
    )


def format_server_diff(diff: ServerDiff) -> str:
    """Format a ServerDiff into clean human-readable terminal text."""
    lines: list[str] = []

    def _format_meta(snap: InspectSnapshot) -> str:
        parts = [snap.server]
        if snap.server_version:
            parts.append(f"version {snap.server_version}")
        parts.append(snap.transport)
        count = snap.tools_count
        parts.append(f"{count} {'tool' if count == 1 else 'tools'}")
        parts.append(f"~{snap.tools_tokens:,} estimated tokens")
        return ", ".join(parts)

    lines.append(f"Base: {diff.base_name} ({_format_meta(diff.base)})")
    lines.append(f"Head: {diff.head_name} ({_format_meta(diff.head)})")

    if diff.server_name_differs:
        lines.append(
            f"Warning: server name differs: base is {diff.base.server!r}, head is {diff.head.server!r}"
        )

    if diff.base_tokens > 0:
        pct = (diff.tokens_delta / diff.base_tokens) * 100
        sign = "+" if diff.tokens_delta > 0 else ""
        pct_sign = "+" if pct > 0 else ""
        tok_str = f"{sign}{diff.tokens_delta} ({pct_sign}{pct:.1f}%)"
    elif diff.head_tokens == 0:
        tok_str = "+0 (+0.0%)"
    else:
        tok_str = f"+{diff.tokens_delta}"

    summary = (
        f"Summary: {len(diff.added_tools)} added, {len(diff.removed_tools)} removed, "
        f"{len(diff.modified_tools)} modified, {len(diff.unchanged_tools)} unchanged; "
        f"estimated definition tokens: {tok_str}"
    )
    lines.append("")
    lines.append(summary)

    if not diff.has_changes:
        lines.append("")
        if not diff.base.tools and not diff.head.tools:
            lines.append("No tools in either snapshot.")
        else:
            lines.append("No tool definition changes detected.")
        if diff.unchanged_tools:
            lines.append("")
            lines.append(f"Unchanged tools ({len(diff.unchanged_tools)}):")
            lines.append(f"  {', '.join(diff.unchanged_tools)}")
        return "\n".join(lines)

    # Added tools
    if diff.added_tools:
        lines.append("")
        lines.append(f"Added tools ({len(diff.added_tools)}):")
        for tool in diff.added_tools:
            hints = f" [{', '.join(tool.annotations.active_hints())}]" if tool.annotations.active_hints() else ""
            lines.append(f"  + {tool.name} (~{tool.estimated_tokens} tokens){hints}")
            if tool.description:
                desc = tool.description.strip()
                if "\n" in desc:
                    desc_lines = desc.splitlines()
                    lines.append(f"      {desc_lines[0]} ...")
                else:
                    lines.append(f"      {desc}")

    # Removed tools
    if diff.removed_tools:
        lines.append("")
        lines.append(f"Removed tools ({len(diff.removed_tools)}):")
        for tool in diff.removed_tools:
            hints = f" [{', '.join(tool.annotations.active_hints())}]" if tool.annotations.active_hints() else ""
            lines.append(f"  - {tool.name} (~{tool.estimated_tokens} tokens){hints}")
            if tool.description:
                desc = tool.description.strip()
                if "\n" in desc:
                    desc_lines = desc.splitlines()
                    lines.append(f"      {desc_lines[0]} ...")
                else:
                    lines.append(f"      {desc}")

    # Modified tools
    if diff.modified_tools:
        lines.append("")
        lines.append(f"Modified tools ({len(diff.modified_tools)}):")
        for m in diff.modified_tools:
            delta_str = f"+{m.token_delta}" if m.token_delta >= 0 else f"{m.token_delta}"
            lines.append(f"  ~ {m.name} (~{m.head_tokens} tokens, Δ {delta_str})")

            if m.title_change:
                old_t, new_t = m.title_change
                lines.append(f"      Title: {old_t!r} -> {new_t!r}")

            if m.description_change:
                old_d, new_d = m.description_change
                if old_d is None:
                    lines.append(f"      Description: added {new_d!r}")
                elif new_d is None:
                    lines.append("      Description: removed")
                elif "\n" not in (old_d + new_d) and len(old_d) + len(new_d) <= 80:
                    lines.append(f"      Description: {old_d} -> {new_d}")
                else:
                    lines.append("      Description changed:")
                    for line in old_d.splitlines():
                        lines.append(f"        - {line}")
                    for line in new_d.splitlines():
                        lines.append(f"        + {line}")

            if m.param_diffs or m.schema_notes:
                lines.append("      Input schema:")
                for p in m.param_diffs:
                    if p.kind == "added":
                        det = f" ({', '.join(p.details)})" if p.details else ""
                        lines.append(f"        + added parameter `{p.name}`{det}")
                    elif p.kind == "removed":
                        lines.append(f"        - removed parameter `{p.name}`")
                    elif p.kind == "modified":
                        det = f": {', '.join(p.details)}" if p.details else ""
                        lines.append(f"        ~ modified parameter `{p.name}`{det}")
                for note in m.schema_notes:
                    lines.append(f"        ~ {note}")

            if m.output_schema_change:
                lines.append(f"      Output schema: {m.output_schema_change}")

            if m.annotations_added:
                lines.append(f"      Annotations: added [{', '.join(m.annotations_added)}]")
            if m.annotations_removed:
                lines.append(f"      Annotations: removed [{', '.join(m.annotations_removed)}]")

    # Unchanged tools
    if diff.unchanged_tools:
        lines.append("")
        lines.append(f"Unchanged tools ({len(diff.unchanged_tools)}):")
        lines.append(f"  {', '.join(diff.unchanged_tools)}")

    return "\n".join(lines)


DIFF_SCHEMA_VERSION: Literal[1] = 1


class SnapshotMetadata(_Model):
    server: str
    transport: str
    server_name: str | None = None
    server_version: str | None = None
    protocol_version: str | None = None
    tools_count: int
    tools_tokens: int


class DiffSummary(_Model):
    added_count: int
    removed_count: int
    modified_count: int
    unchanged_count: int
    base_tokens: int
    head_tokens: int
    tokens_delta: int
    tokens_delta_percent: float | None = None
    server_name_differs: bool = False
    has_changes: bool = False


class TitleChange(_Model):
    base: str | None = None
    head: str | None = None


class DescriptionChange(_Model):
    base: str | None = None
    head: str | None = None


class ParamDiffEntry(_Model):
    name: str
    kind: Literal["added", "removed", "modified"]
    details: list[str] = Field(default_factory=list)


class SchemaDiffEntry(_Model):
    param_diffs: list[ParamDiffEntry] = Field(default_factory=list)
    schema_notes: list[str] = Field(default_factory=list)


class AnnotationsDiffEntry(_Model):
    added: list[str] = Field(default_factory=list)
    removed: list[str] = Field(default_factory=list)


class ModifiedToolEntry(_Model):
    name: str
    base_tokens: int
    head_tokens: int
    token_delta: int
    title: TitleChange | None = None
    description: DescriptionChange | None = None
    input_schema: SchemaDiffEntry | None = None
    output_schema: str | None = None
    annotations: AnnotationsDiffEntry | None = None


class ServerDiffReport(_Model):
    schema_version: Literal[1] = DIFF_SCHEMA_VERSION
    base_file: str
    head_file: str
    base: SnapshotMetadata
    head: SnapshotMetadata
    summary: DiffSummary
    added_tools: list[ToolEntry] = Field(default_factory=list)
    removed_tools: list[ToolEntry] = Field(default_factory=list)
    modified_tools: list[ModifiedToolEntry] = Field(default_factory=list)
    unchanged_tools: list[str] = Field(default_factory=list)


def inspect_diff_json_schema() -> dict[str, Any]:
    """Return the JSON Schema for inspect diff report JSON artifacts."""
    return ServerDiffReport.model_json_schema()


def format_server_diff_json(diff: ServerDiff) -> str:
    """Format ServerDiff as machine-readable JSON."""
    pct: float | None = None
    if diff.base_tokens > 0:
        pct = round((diff.tokens_delta / diff.base_tokens) * 100, 2)

    report = ServerDiffReport(
        schema_version=DIFF_SCHEMA_VERSION,
        base_file=diff.base_name,
        head_file=diff.head_name,
        base=SnapshotMetadata(
            server=diff.base.server,
            transport=diff.base.transport,
            server_name=diff.base.server_name,
            server_version=diff.base.server_version,
            protocol_version=diff.base.protocol_version,
            tools_count=diff.base.tools_count,
            tools_tokens=diff.base.tools_tokens,
        ),
        head=SnapshotMetadata(
            server=diff.head.server,
            transport=diff.head.transport,
            server_name=diff.head.server_name,
            server_version=diff.head.server_version,
            protocol_version=diff.head.protocol_version,
            tools_count=diff.head.tools_count,
            tools_tokens=diff.head.tools_tokens,
        ),
        summary=DiffSummary(
            added_count=len(diff.added_tools),
            removed_count=len(diff.removed_tools),
            modified_count=len(diff.modified_tools),
            unchanged_count=len(diff.unchanged_tools),
            base_tokens=diff.base_tokens,
            head_tokens=diff.head_tokens,
            tokens_delta=diff.tokens_delta,
            tokens_delta_percent=pct,
            server_name_differs=diff.server_name_differs,
            has_changes=diff.has_changes,
        ),
        added_tools=list(diff.added_tools),
        removed_tools=list(diff.removed_tools),
        modified_tools=[
            ModifiedToolEntry(
                name=m.name,
                base_tokens=m.base_tokens,
                head_tokens=m.head_tokens,
                token_delta=m.token_delta,
                title=TitleChange(base=m.title_change[0], head=m.title_change[1])
                if m.title_change
                else None,
                description=DescriptionChange(
                    base=m.description_change[0], head=m.description_change[1]
                )
                if m.description_change
                else None,
                input_schema=SchemaDiffEntry(
                    param_diffs=[
                        ParamDiffEntry(name=p.name, kind=p.kind, details=list(p.details))
                        for p in m.param_diffs
                    ],
                    schema_notes=list(m.schema_notes),
                )
                if (m.param_diffs or m.schema_notes)
                else None,
                output_schema=m.output_schema_change,
                annotations=AnnotationsDiffEntry(
                    added=list(m.annotations_added),
                    removed=list(m.annotations_removed),
                )
                if (m.annotations_added or m.annotations_removed)
                else None,
            )
            for m in diff.modified_tools
        ],
        unchanged_tools=list(diff.unchanged_tools),
    )
    return (
        json.dumps(
            report.model_dump(mode="json", exclude_none=True),
            indent=2,
            ensure_ascii=False,
        )
        + "\n"
    )

