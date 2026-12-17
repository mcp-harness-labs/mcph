"""Unit tests for tool examples without a running MCP server."""

import json
import os
import stat
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from mcph.tokens import estimate_tokens
from mcph.tool_examples import (
    ToolExample,
    ToolExampleError,
    capture_paths,
    check_example,
    estimate_reply_tokens,
    examples_json_schema,
    load_examples,
    serialized_result_bytes,
    write_capture,
)


def test_load_examples_preserves_order_and_defaults(tmp_path):
    path = tmp_path / "examples.yaml"
    path.write_text(
        """examples:
  - name: success.v1
    tool: get_item
    arguments: {filters: [null, false, 42, 1.25, {tag: café}]}
    expect:
      structured_content: {item: {status: available}}
    profile: true
  - name: not-found
    tool: get_item
    expect: {is_error: true}
  - name: no-assertions
    tool: get_item
""",
        encoding="utf-8",
    )
    examples = load_examples(path)
    assert isinstance(examples, tuple)
    success, not_found, unasserted = examples
    assert [example.name for example in examples] == ["success.v1", "not-found", "no-assertions"]
    assert success.tool == "get_item"
    assert success.arguments == {"filters": [None, False, 42, 1.25, {"tag": "café"}]}
    assert success.expect.structured_content == {"item": {"status": "available"}}
    assert success.expect.is_error is False
    assert success.profile is True
    assert not_found.expect.is_error is True
    assert not_found.expect.structured_content is None
    assert unasserted.expect is None
    assert unasserted.arguments == {}
    assert unasserted.profile is False


@pytest.mark.parametrize(
    ("source", "reported"),
    [
        ("[]", "<root>"),
        ("examples: []", "examples"),
        ("examples: [{tool: t}]", "examples[0].name"),
        ("examples: [{name: demo, tool: ' '}]", "examples[0].tool"),
        ("examples: [{name: demo, tool: 1}]", "examples[0].tool"),
        ("examples: [{name: demo, tool: t}]\nunexpected: true", "unexpected"),
        ("examples: [{name: demo, tool: t, profile: 'true'}]", "examples[0].profile"),
        ("examples: [{name: demo, tool: t, argument: {}}]", "examples[0].argument"),
        ("examples: [{name: demo, tool: t, arguments: []}]", "examples[0].arguments"),
        ("examples: [{name: demo, tool: t, arguments: {nested: [{1: value}]}}]", "valid string"),
        ("examples: [{name: demo, tool: t, arguments: {value: 2026-12-17}}]", "valid JSON value"),
        ("examples: [{name: demo, tool: t, arguments: {value: .inf}}]", "finite number"),
        ("examples: [{name: demo, tool: t, arguments: &cycle {loop: *cycle}}]", "cyclic reference"),
        ("examples: [{name: demo, tool: t, expect: null}]", "examples[0].expect"),
        ("examples: [{name: demo, tool: t, expect: {}}]", "specify is_error or structured_content"),
        ("examples: [{name: demo, tool: t, expect: {is_error: 0}}]", "examples[0].expect.is_error"),
        ("examples: [{name: demo, tool: t, expect: {error: false}}]", "examples[0].expect.error"),
        ("examples: [{name: demo, tool: t, expect: {structured_content: null}}]", "examples[0].expect.structured_content"),
        ("examples: [{name: demo, tool: t, expect: {structured_content: {value: .nan}}}]", "finite number"),
        ("examples: [{name: demo, tool: t, profile: true}]", "requires a success expect block"),
        ("examples: [{name: demo, tool: t, profile: true, expect: {is_error: true}}]", "requires a success expect block"),
        ("examples: [{name: demo, tool: t}, {name: DEMO, tool: t}]", "duplicated"),
    ],
)
def test_invalid_config_reports_file_and_validation_problem(tmp_path, source, reported):
    path = tmp_path / "bad.yaml"
    path.write_text(source, encoding="utf-8")
    with pytest.raises(ToolExampleError) as exc:
        load_examples(path)
    assert str(path) in str(exc.value)
    assert reported in str(exc.value)


@pytest.mark.parametrize("name", ["", "../case", "x/y", r"x\y", "C:case", ".", "..", "case.", "foo\n", "NUL", "aux.log", "PrN", "com1.case", "LPT9", "a" * 251])
def test_example_names_are_safe_filename_stems(name):
    with pytest.raises(ValidationError, match="name"):
        ToolExample(name=name, tool="lookup")


def test_load_wraps_missing_file_encoding_and_yaml_errors(tmp_path):
    path = tmp_path / "examples.yaml"
    with pytest.raises(ToolExampleError, match="cannot read tool examples"):
        load_examples(path)
    path.write_bytes(b"\xff")
    with pytest.raises(ToolExampleError, match="cannot read tool examples"):
        load_examples(path)
    path.write_text("examples: ]", encoding="utf-8")
    with pytest.raises(ToolExampleError, match=r"invalid YAML.*line 1, column \d+"):
        load_examples(path)


def test_generated_json_schema_describes_the_standalone_file():
    schema = examples_json_schema()
    Draft202012Validator.check_schema(schema)
    validate = Draft202012Validator(schema)
    base = {"name": "sample", "tool": "lookup"}
    assert validate.is_valid({"examples": [base, {**base, "name": "profiled", "expect": {"structured_content": {}}, "profile": True}]})
    assert not validate.is_valid({"examples": []})
    assert not validate.is_valid({"examples": [base], "other": True})
    for invalid in (
        {"name": "../../bad"},
        {"arguments": []},
        {"expect": {}},
        {"expect": None},
        {"expect": {"structured_content": None}},
        {"profile": True},
        {"profile": True, "expect": {"is_error": True}},
    ):
        assert not validate.is_valid({"examples": [{**base, **invalid}]}), invalid


def test_result_check_distinguishes_tool_errors_from_success():
    error = ToolExample(name="error", tool="lookup", expect={"is_error": True, "structured_content": {"code": "NOT_FOUND"}})
    success = ToolExample(name="success", tool="lookup", expect={"is_error": False})
    unasserted = ToolExample(name="capture-only", tool="lookup")
    assert check_example(error, {"isError": True, "structuredContent": {"code": "NOT_FOUND"}}) is None
    assert check_example(error, {"structuredContent": {"code": "NOT_FOUND"}}) == "isError"
    assert check_example(error, {"isError": True, "structuredContent": {"code": "other"}}) == "structuredContent.code"
    assert check_example(success, {}) is None  # MCP defaults an omitted isError to false.
    assert check_example(success, {"isError": 0}) == "isError"
    assert check_example(unasserted, {"isError": True}) is None


def test_structured_objects_match_by_subset_and_report_first_path_only():
    example = ToolExample(
        name="nested", tool="lookup",
        expect={"structured_content": {"item": {"with.dot": None, "status": "expected-secret"}}},
    )
    assert check_example(example, {"structuredContent": {"item": {"with.dot": None, "status": "expected-secret", "other": 1}}}) is None
    assert check_example(example, {}) == "structuredContent"
    assert check_example(example, {"structuredContent": {"item": {"status": "actual-secret"}}}) == 'structuredContent.item["with.dot"]'
    assert check_example(example, {"structuredContent": {"item": {"with.dot": None, "status": "actual-secret"}}}) == "structuredContent.item.status"


@pytest.mark.parametrize(("items", "mismatch"), [
    ([{"data": {"n": 1.0}}, True], None),
    ([True, {"data": {"n": 1}}], "structuredContent.items[0]"),
    ([{"data": {"n": 1}}], "structuredContent.items"),
    ([{"data": {"n": 1, "extra": 0}}, True], "structuredContent.items[0].data"),
    ([{"data": {}}, True], "structuredContent.items[0].data.n"),
    ([{"data": {"n": True}}, True], "structuredContent.items[0].data.n"),
    ([{"data": {"n": 1}}, 1], "structuredContent.items[1]"),
])
def test_arrays_use_exact_deep_matching(items, mismatch):
    example = ToolExample(name="array", tool="lookup", expect={"structured_content": {"items": [{"data": {"n": 1}}, True]}})
    assert check_example(example, {"structuredContent": {"items": items}}) == mismatch


def test_capture_preflight_prepares_output_directory_without_reserving_paths(tmp_path):
    first = ToolExample(name="first", tool="lookup")
    second = ToolExample(name="second", tool="lookup")
    output = tmp_path / "nested" / "captures"
    assert capture_paths([first, second], output) == {"first": output / "first.json", "second": output / "second.json"}
    assert list(output.iterdir()) == []
    with pytest.raises(ToolExampleError, match="duplicated"):
        capture_paths([first, ToolExample(name="FiRsT", tool="lookup")], output)


@pytest.mark.parametrize("kind", ["file", "directory", "symlink", "dangling symlink", "different case"])
def test_capture_preflight_rejects_a_collision_on_the_second_example(tmp_path, kind):
    first = ToolExample(name="first", tool="lookup")
    second = ToolExample(name="second", tool="lookup")
    occupied = tmp_path / ("SECOND.json" if kind == "different case" else "second.json")
    if kind == "directory":
        occupied.mkdir()
    elif kind in ("symlink", "dangling symlink"):
        target = tmp_path / "target"
        if kind == "symlink":
            target.touch()
        occupied.symlink_to(target)
    else:
        occupied.write_text("keep me", encoding="utf-8")
    with pytest.raises(ToolExampleError, match=f"{occupied.name} already exists"):
        capture_paths([first, second], tmp_path)
    if kind == "file":
        assert capture_paths([first, second], tmp_path, force=True)["second"] == occupied
        assert occupied.read_text(encoding="utf-8") == "keep me"
    else:
        with pytest.raises(ToolExampleError, match=f"{occupied.name} already exists"):
            capture_paths([first, second], tmp_path, force=True)
    assert not (tmp_path / "first.json").exists()


def test_capture_preflight_checks_directory_write_access(tmp_path, monkeypatch):
    def deny_creation(*, dir):
        assert dir == tmp_path
        raise PermissionError("file creation denied")

    monkeypatch.setattr("mcph.tool_examples.tempfile.TemporaryFile", deny_creation)
    with pytest.raises(ToolExampleError, match="cannot prepare capture directory.*file creation denied"):
        capture_paths([ToolExample(name="sample", tool="lookup")], tmp_path)


def test_capture_keeps_raw_result_and_refuses_to_overwrite(tmp_path):
    example = ToolExample(name="error", tool="lookup", arguments={"key": "café"})
    path = capture_paths([example], tmp_path)["error"]
    result = {
        "content": [{"type": "text", "text": "Not found"}],
        "structuredContent": {"found": None},
        "isError": True,
        "_meta": {"custom": "preserved"},
        "extra": ["untouched"],
    }
    write_capture(path, example, result)
    assert json.loads(path.read_bytes()) == {
        "schema_version": 1,
        "example": "error",
        "request": {"method": "tools/call", "params": {"name": "lookup", "arguments": {"key": "café"}}},
        "result": result,
    }
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    before = path.read_bytes()
    with pytest.raises(ToolExampleError, match="already exists"):
        write_capture(path, example, {})
    assert path.read_bytes() == before


def test_force_replaces_capture_with_private_file(tmp_path):
    example = ToolExample(name="sample", tool="lookup")
    path = tmp_path / "sample.json"
    path.write_text("old contents", encoding="utf-8")
    path.chmod(0o644)

    write_capture(path, example, {"isError": False}, force=True)

    assert json.loads(path.read_bytes())["result"] == {"isError": False}
    assert list(tmp_path.iterdir()) == [path]
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_force_preserves_existing_file_when_replace_fails(tmp_path, monkeypatch):
    example = ToolExample(name="sample", tool="lookup")
    path = tmp_path / "sample.json"
    path.write_text("old contents", encoding="utf-8")

    def deny_replace(self, target):
        assert target == path
        raise PermissionError("cannot replace")

    monkeypatch.setattr(Path, "replace", deny_replace)
    with pytest.raises(ToolExampleError, match="cannot write capture.*cannot replace"):
        write_capture(path, example, {}, force=True)
    assert path.read_text(encoding="utf-8") == "old contents"
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("force", [False, True])
def test_capture_rejects_a_dangling_symlink_created_after_preflight(tmp_path, force):
    example = ToolExample(name="example", tool="lookup")
    path = capture_paths([example], tmp_path, force=force)["example"]
    target = tmp_path / "missing"
    path.symlink_to(target)
    with pytest.raises(ToolExampleError, match="already exists"):
        write_capture(path, example, {}, force=force)
    assert path.is_symlink()
    assert not target.exists()


def test_capture_wraps_file_errors_and_does_not_create_files_for_invalid_json(tmp_path):
    example = ToolExample(name="example", tool="lookup")
    with pytest.raises(ToolExampleError, match="cannot write capture"):
        write_capture(tmp_path / "missing" / "example.json", example, {})
    path = tmp_path / "example.json"
    with pytest.raises(ToolExampleError, match="cannot write capture"):
        write_capture(path, example, {"structuredContent": {"value": float("nan")}})
    assert not path.exists()


def test_serialized_result_bytes_counts_compact_utf8_result_only():
    result = {"structuredContent": {"label": "café ☃"}, "isError": False}
    assert serialized_result_bytes(result) == len('{"structuredContent":{"label":"café ☃"},"isError":false}'.encode("utf-8"))


def test_reply_estimate_counts_only_joined_text_or_falls_back_to_structured_content():
    structured = {"label": "long alternative payload with café ☃"}
    text = [{"type": "text", "text": "123"}, {"type": "text", "text": "4567"}]
    assert estimate_reply_tokens({"content": text, "structuredContent": structured}) == estimate_tokens("123\n4567")
    structured_tokens = estimate_tokens('{"label":"long alternative payload with café ☃"}')
    assert estimate_reply_tokens({"structuredContent": structured}) == structured_tokens
    assert estimate_reply_tokens({"content": [], "structuredContent": structured}) == structured_tokens
    assert estimate_reply_tokens({"content": [{"type": "text", "text": ""}], "structuredContent": structured}) == structured_tokens
    assert estimate_reply_tokens({"content": []}) == 0
    assert estimate_reply_tokens({"structuredContent": ["not a mapping"]}) == estimate_tokens('["not a mapping"]')
    assert estimate_reply_tokens({"structuredContent": None}) == estimate_tokens("null")


@pytest.mark.parametrize("content", [
    [{"type": "image", "data": "c29tZQ=="}],
    [{"type": "text", "text": "some text"}, {"type": "resource_link", "uri": "file:///example"}],
    [{"type": "text"}],
    "not an MCP content list",
])
def test_reply_estimate_is_unavailable_for_mixed_nontext_or_invalid_content(content):
    assert estimate_reply_tokens({"content": content, "structuredContent": {"fallback": True}}) is None
