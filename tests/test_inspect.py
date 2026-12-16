"""Tests for server inspect snapshot models, reader, schema normalization, and snapshot diffing."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from mcph.inspect import (
    AnnotationsEntry,
    InspectError,
    InspectSnapshot,
    ToolEntry,
    diff_server_snapshots,
    format_server_diff,
    format_server_diff_json,
    inspect_diff_json_schema,
    inspect_snapshot_json_schema,
    normalize_schema,
    read_inspect_snapshot,
)


def test_inspect_snapshot_json_schema():
    schema = inspect_snapshot_json_schema()
    assert isinstance(schema, dict)
    assert schema["type"] == "object"
    assert "schema_version" in schema["properties"]
    assert "tools" in schema["properties"]


def test_normalize_schema_sorts_keys_recursively():
    schema_a = {
        "type": "object",
        "properties": {
            "b": {"type": "integer", "description": "b field"},
            "a": {"type": "string", "description": "a field"},
        },
        "required": ["a", "b"],
    }
    schema_b = {
        "required": ["a", "b"],
        "properties": {
            "a": {"description": "a field", "type": "string"},
            "b": {"description": "b field", "type": "integer"},
        },
        "type": "object",
    }
    assert normalize_schema(schema_a) == normalize_schema(schema_b)


def test_read_inspect_snapshot_versioned(tmp_path: Path):
    path = tmp_path / "snap.json"
    data = {
        "schema_version": 1,
        "server": "orders",
        "transport": "stdio",
        "server_name": "orders-server",
        "server_version": "1.0.0",
        "protocol_version": "2024-11-05",
        "startup_seconds": 0.05,
        "tools_count": 1,
        "tools_tokens": 120,
        "tools": [
            {
                "name": "get_order",
                "description": "Fetch order details.",
                "title": None,
                "estimated_tokens": 120,
                "annotations": {"read_only_hint": True},
                "input_schema": {
                    "type": "object",
                    "properties": {"order_id": {"type": "string"}},
                    "required": ["order_id"],
                },
                "output_schema": None,
            }
        ],
    }
    path.write_text(json.dumps(data), encoding="utf-8")
    snap = read_inspect_snapshot(path)
    assert snap.server == "orders"
    assert snap.server_version == "1.0.0"
    assert len(snap.tools) == 1
    assert snap.tools[0].name == "get_order"
    assert snap.tools[0].estimated_tokens == 120
    assert snap.tools[0].annotations.read_only_hint is True


def test_read_inspect_snapshot_legacy_unversioned(tmp_path: Path):
    path = tmp_path / "legacy.json"
    data = {
        "server": "billing",
        "transport": "http",
        "server_name": "billing-api",
        "server_version": "2.0.0",
        "protocol_version": "2024-11-05",
        "startup_seconds": 0.12,
        "tools_count": 1,
        "tools_tokens": 0,  # Omitted or zero: should be recomputed
        "tools": [
            {
                "name": "invoice_pdf",
                "description": "Generate invoice PDF.",
                "estimated_tokens": 0,  # Omitted or zero: should be recomputed
                "input_schema": {
                    "type": "object",
                    "properties": {"invoice_id": {"type": "string"}},
                },
            }
        ],
    }
    path.write_text(json.dumps(data), encoding="utf-8")
    snap = read_inspect_snapshot(path)
    assert snap.schema_version == 1
    assert snap.server == "billing"
    assert len(snap.tools) == 1
    assert snap.tools[0].name == "invoice_pdf"
    assert snap.tools[0].estimated_tokens > 0
    assert snap.tools_tokens > 0


def test_read_inspect_snapshot_file_not_found(tmp_path: Path):
    nonexistent = tmp_path / "does_not_exist.json"
    with pytest.raises(InspectError, match="Snapshot not found"):
        read_inspect_snapshot(nonexistent)


def test_read_inspect_snapshot_not_utf8(tmp_path: Path):
    path = tmp_path / "bad.bin"
    path.write_bytes(b"\x80\x81\x82")
    with pytest.raises(InspectError, match="it is not text"):
        read_inspect_snapshot(path)


def test_read_inspect_snapshot_invalid_json(tmp_path: Path):
    path = tmp_path / "bad.json"
    path.write_text("{ not valid json", encoding="utf-8")
    with pytest.raises(InspectError, match="it is not JSON"):
        read_inspect_snapshot(path)


def test_read_inspect_snapshot_not_dict(tmp_path: Path):
    path = tmp_path / "list.json"
    path.write_text("[]", encoding="utf-8")
    with pytest.raises(InspectError, match="top level is not a JSON object"):
        read_inspect_snapshot(path)


def test_read_inspect_snapshot_unsupported_version(tmp_path: Path):
    path = tmp_path / "v99.json"
    data = {"schema_version": 99, "server": "test", "tools": []}
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(InspectError, match="is of version 99 of the inspect snapshot"):
        read_inspect_snapshot(path)


def test_read_inspect_snapshot_missing_tools_or_server(tmp_path: Path):
    path = tmp_path / "missing.json"
    data = {"some_key": "some_value"}
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(InspectError, match="missing 'server' or 'tools'"):
        read_inspect_snapshot(path)


def test_diff_snapshots_no_changes():
    tool = ToolEntry(
        name="get_user",
        description="Get user by id.",
        estimated_tokens=100,
        input_schema={"type": "object", "properties": {"user_id": {"type": "string"}}},
    )
    base = InspectSnapshot(
        server="users",
        server_version="1.0.0",
        tools_tokens=100,
        tools_count=1,
        tools=[tool],
    )
    head = InspectSnapshot(
        server="users",
        server_version="1.0.0",
        tools_tokens=100,
        tools_count=1,
        tools=[tool],
    )

    diff = diff_server_snapshots(base, head, base_name="base.json", head_name="head.json")
    assert not diff.has_changes
    assert diff.tokens_delta == 0
    assert diff.unchanged_tools == ("get_user",)

    text = format_server_diff(diff)
    assert "Base: base.json" in text
    assert "Head: head.json" in text
    assert "No tool definition changes detected." in text
    assert "Unchanged tools (1):\n  get_user" in text


def test_diff_snapshots_added_and_removed_tools():
    tool_a = ToolEntry(name="tool_a", description="Tool A desc", estimated_tokens=100)
    tool_b = ToolEntry(name="tool_b", description="Tool B desc", estimated_tokens=150)
    tool_c = ToolEntry(
        name="tool_c",
        description="Tool C multiline\nSecond line",
        estimated_tokens=200,
        annotations=AnnotationsEntry(read_only_hint=True),
    )

    base = InspectSnapshot(
        server="service",
        server_version="1.0.0",
        tools_tokens=250,
        tools_count=2,
        tools=[tool_a, tool_b],
    )
    head = InspectSnapshot(
        server="service",
        server_version="1.1.0",
        tools_tokens=300,
        tools_count=2,
        tools=[tool_b, tool_c],
    )

    diff = diff_server_snapshots(base, head, base_name="base.json", head_name="head.json")
    assert diff.has_changes
    assert len(diff.added_tools) == 1
    assert diff.added_tools[0].name == "tool_c"
    assert len(diff.removed_tools) == 1
    assert diff.removed_tools[0].name == "tool_a"
    assert diff.unchanged_tools == ("tool_b",)
    assert diff.tokens_delta == 50

    text = format_server_diff(diff)
    assert "+ tool_c (~200 tokens) [read-only]" in text
    assert "Tool C multiline ..." in text
    assert "- tool_a (~100 tokens)" in text
    assert "Summary: 1 added, 1 removed, 0 modified, 1 unchanged" in text


def test_diff_snapshots_modified_tools():
    base_tool = ToolEntry(
        name="exec_sql",
        title="Execute SQL",
        description="Run query.",
        estimated_tokens=200,
        annotations=AnnotationsEntry(destructive_hint=True),
        input_schema={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "SQL statement"},
                "deprecated_param": {"type": "boolean"},
            },
            "required": ["query"],
        },
        output_schema=None,
    )
    head_tool = ToolEntry(
        name="exec_sql",
        title="Execute Database Query",
        description="Run a database query against the configured database.",
        estimated_tokens=260,
        annotations=AnnotationsEntry(destructive_hint=True, idempotent_hint=True),
        input_schema={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "The SQL query to run"},
                "timeout": {"type": "integer", "description": "Timeout in seconds"},
            },
            "required": ["query", "timeout"],
        },
        output_schema={"type": "object", "properties": {"rows": {"type": "array"}}},
    )

    base = InspectSnapshot(
        server="db",
        server_version="1.0.0",
        tools_tokens=200,
        tools_count=1,
        tools=[base_tool],
    )
    head = InspectSnapshot(
        server="db",
        server_version="1.1.0",
        tools_tokens=260,
        tools_count=1,
        tools=[head_tool],
    )

    diff = diff_server_snapshots(base, head, base_name="base.json", head_name="head.json")
    assert diff.has_changes
    assert len(diff.modified_tools) == 1
    m = diff.modified_tools[0]
    assert m.name == "exec_sql"
    assert m.token_delta == 60
    assert m.title_change == ("Execute SQL", "Execute Database Query")
    assert m.output_schema_change == "added"
    assert m.annotations_added == ("idempotent",)

    text = format_server_diff(diff)
    assert "~ exec_sql (~260 tokens, Δ +60)" in text
    assert "Title: 'Execute SQL' -> 'Execute Database Query'" in text
    assert "Description: Run query. -> Run a database query against the configured database." in text
    assert "+ added parameter `timeout` (integer, required)" in text
    assert "- removed parameter `deprecated_param`" in text
    assert "~ modified parameter `query`: description changed" in text
    assert "Output schema: added" in text
    assert "Annotations: added [idempotent]" in text


def test_diff_snapshots_existing_param_required_change():
    base_tool = ToolEntry(
        name="filter_items",
        description="Filter items.",
        input_schema={
            "type": "object",
            "properties": {"category": {"type": "string"}},
            "required": [],
        },
    )
    head_tool = ToolEntry(
        name="filter_items",
        description="Filter items.",
        input_schema={
            "type": "object",
            "properties": {"category": {"type": "string"}},
            "required": ["category"],
        },
    )
    base = InspectSnapshot(server="s", tools=[base_tool])
    head = InspectSnapshot(server="s", tools=[head_tool])

    diff = diff_server_snapshots(base, head)
    text = format_server_diff(diff)
    assert "required parameters added: 'category'" in text


def test_diff_snapshots_multiline_description_change():
    base_tool = ToolEntry(
        name="doc_tool",
        description="Line 1\nLine 2",
        estimated_tokens=100,
    )
    head_tool = ToolEntry(
        name="doc_tool",
        description="Line 1\nUpdated line 2",
        estimated_tokens=110,
    )
    base = InspectSnapshot(server="s", tools_tokens=100, tools_count=1, tools=[base_tool])
    head = InspectSnapshot(server="s", tools_tokens=110, tools_count=1, tools=[head_tool])

    diff = diff_server_snapshots(base, head)
    text = format_server_diff(diff)
    assert "Description changed:" in text
    assert "- Line 1" in text
    assert "- Line 2" in text
    assert "+ Line 1" in text
    assert "+ Updated line 2" in text


def test_diff_snapshots_server_name_differs_warning():
    base = InspectSnapshot(server="server_a", transport="stdio", tools_tokens=0, tools_count=0, tools=[])
    head = InspectSnapshot(server="server_b", transport="http", tools_tokens=100, tools_count=0, tools=[])

    diff = diff_server_snapshots(base, head)
    assert diff.server_name_differs
    text = format_server_diff(diff)
    assert "Warning: server name differs: base is 'server_a', head is 'server_b'" in text
    assert "estimated definition tokens: +100" in text


def test_annotations_active_hints_all():
    ann = AnnotationsEntry(
        read_only_hint=True,
        destructive_hint=True,
        idempotent_hint=True,
        open_world_hint=True,
    )
    assert ann.active_hints() == ["read-only", "destructive", "idempotent", "open-world"]


def test_read_inspect_snapshot_os_error(tmp_path: Path, monkeypatch):
    path = tmp_path / "snap.json"
    path.write_text("{}", encoding="utf-8")

    def mock_read_text(*args, **kwargs):
        raise PermissionError("Access denied")

    monkeypatch.setattr(Path, "read_text", mock_read_text)
    with pytest.raises(InspectError, match="Cannot read snapshot"):
        read_inspect_snapshot(path)


def test_read_inspect_snapshot_validation_error(tmp_path: Path):
    path = tmp_path / "invalid_types.json"
    data = {"schema_version": 1, "server": "test", "tools": "not-a-list"}
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(InspectError, match="is not a valid inspect snapshot"):
        read_inspect_snapshot(path)


def test_diff_snapshots_various_param_and_schema_changes():
    base_tool = ToolEntry(
        name="complex_tool",
        description=None,
        annotations=AnnotationsEntry(read_only_hint=True),
        input_schema={
            "type": "object",
            "properties": {
                "p_type": {"type": "string"},
                "p_enum": {"type": "string", "enum": ["a", "b"]},
                "p_default": {"type": "integer", "default": 10},
                "p_raw": "raw_schema_value",
            },
            "required": ["p_type"],
            "additionalProperties": False,
        },
        output_schema={"type": "object"},
    )
    head_tool = ToolEntry(
        name="complex_tool",
        description="Now has description",
        annotations=AnnotationsEntry(read_only_hint=False),
        input_schema={
            "type": "object",
            "properties": {
                "p_type": {"type": "integer"},
                "p_enum": {"type": "string", "enum": ["a", "b", "c"]},
                "p_default": {"type": "integer", "default": 20},
                "p_raw": {"type": "string"},
            },
            "required": [],
            "additionalProperties": True,
        },
        output_schema={"type": "string"},
    )
    base = InspectSnapshot(server="s", tools=[base_tool])
    head = InspectSnapshot(server="s", tools=[head_tool])

    diff = diff_server_snapshots(base, head)
    text = format_server_diff(diff)
    assert "Description: added 'Now has description'" in text
    assert "~ modified parameter `p_type`: type: string -> integer" in text
    assert "~ modified parameter `p_enum`: enum changed" in text
    assert "~ modified parameter `p_default`: default: 10 -> 20" in text
    assert "~ modified parameter `p_raw`: schema modified" in text
    assert "required parameters removed: 'p_type'" in text
    assert "top-level schema constraints modified" in text
    assert "Output schema: modified" in text
    assert "Annotations: removed [read-only]" in text


def test_diff_snapshots_description_and_output_schema_removal():
    base_tool = ToolEntry(
        name="rem_tool",
        description="Has description",
        output_schema={"type": "object"},
        input_schema={"type": "string"},
    )
    head_tool = ToolEntry(
        name="rem_tool",
        description=None,
        output_schema=None,
        input_schema={"type": "integer"},
    )
    base = InspectSnapshot(server="s", tools=[base_tool])
    head = InspectSnapshot(server="s", tools=[head_tool])

    diff = diff_server_snapshots(base, head)
    text = format_server_diff(diff)
    assert "Description: removed" in text
    assert "Output schema: removed" in text
    assert "top-level schema constraints modified" in text


def test_diff_input_schemas_fallback():
    from mcph.inspect import _diff_input_schemas

    diffs, notes = _diff_input_schemas("not-a-dict", "different-string")  # type: ignore[arg-type]
    assert diffs == ()
    assert notes == ("input schema modified",)


def test_inspect_diff_json_schema():
    schema = inspect_diff_json_schema()
    assert isinstance(schema, dict)
    assert schema["type"] == "object"
    assert "schema_version" in schema["properties"]
    assert "summary" in schema["properties"]
    assert "modified_tools" in schema["properties"]


def test_format_server_diff_json():
    base_tool = ToolEntry(
        name="query",
        description="Run query",
        estimated_tokens=100,
        input_schema={"type": "object", "properties": {"q": {"type": "string"}}},
    )
    head_tool = ToolEntry(
        name="query",
        description="Run query with limit",
        estimated_tokens=120,
        input_schema={
            "type": "object",
            "properties": {"q": {"type": "string"}, "limit": {"type": "integer"}},
        },
    )
    added_tool = ToolEntry(name="stats", description="Get stats", estimated_tokens=80)

    base = InspectSnapshot(server="api", server_version="1.0.0", tools_tokens=100, tools_count=1, tools=[base_tool])
    head = InspectSnapshot(server="api", server_version="1.1.0", tools_tokens=200, tools_count=2, tools=[head_tool, added_tool])

    diff = diff_server_snapshots(base, head, base_name="base.json", head_name="head.json")
    json_text = format_server_diff_json(diff)
    data = json.loads(json_text)

    assert data["schema_version"] == 1
    assert data["base_file"] == "base.json"
    assert data["head_file"] == "head.json"
    assert data["summary"]["added_count"] == 1
    assert data["summary"]["modified_count"] == 1
    assert data["summary"]["unchanged_count"] == 0
    assert data["summary"]["tokens_delta"] == 100
    assert data["summary"]["tokens_delta_percent"] == 100.0
    assert len(data["added_tools"]) == 1
    assert data["added_tools"][0]["name"] == "stats"
    assert len(data["modified_tools"]) == 1
    assert data["modified_tools"][0]["name"] == "query"
    assert data["modified_tools"][0]["description"]["base"] == "Run query"
    assert data["modified_tools"][0]["description"]["head"] == "Run query with limit"
    assert data["modified_tools"][0]["input_schema"]["param_diffs"][0]["name"] == "limit"
    assert data["modified_tools"][0]["input_schema"]["param_diffs"][0]["kind"] == "added"


