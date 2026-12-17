"""Standalone MCP tool examples, assertions, captures, and reply measurements."""

from __future__ import annotations

import json
import os
import re
import stat
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any

import yaml
from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    JsonValue,
    ValidationError,
    field_validator,
    model_validator,
)

from mcph.tokens import estimate_tokens
from mcph.trace.analysis import result_text


class ToolExampleError(Exception):
    """An example file or capture could not be loaded or written."""


@dataclass(frozen=True)
class ReplySample:
    """A live example's measurements, or why it could not be measured."""

    name: str
    tokens: int | None = None
    size_bytes: int | None = None
    latency_ms: int | None = None
    error: str | None = None


def _not_null(value: Any) -> Any:
    if value is None:
        raise ValueError("omit this field instead of setting it to null")
    return value


def _omittable_schema(schema: dict[str, Any]) -> None:
    # None means omitted in Python, but the YAML field cannot be explicitly null.
    choices = schema.pop("anyOf")
    schema.update(next(choice for choice in choices if choice != {"type": "null"}))


class _ExampleModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False, frozen=True, hide_input_in_errors=True)


class _ToolExpectation(_ExampleModel):
    model_config = ConfigDict(json_schema_extra={"minProperties": 1})

    is_error: bool = False
    structured_content: Annotated[dict[str, JsonValue] | None, BeforeValidator(_not_null)] = Field(
        default_factory=lambda: None, json_schema_extra=_omittable_schema,
    )

    @model_validator(mode="after")
    def _not_empty(self) -> _ToolExpectation:
        if not self.model_fields_set:
            raise ValueError("specify is_error or structured_content")
        return self


_WINDOWS_DEVICE_NAMES = {"aux", "con", "nul", "prn"} | {f"{prefix}{i}" for prefix in ("com", "lpt") for i in range(1, 10)}


class ToolExample(_ExampleModel):
    """One named tools/call request with optional result assertions."""

    model_config = ConfigDict(json_schema_extra={
        "if": {"required": ["profile"], "properties": {"profile": {"const": True}}},
        "then": {"required": ["expect"], "properties": {"expect": {"properties": {"is_error": {"const": False}}}}},
    })

    name: str = Field(
        pattern=r"^[A-Za-z0-9_-](?:[A-Za-z0-9_.-]*[A-Za-z0-9_-])?$",
        max_length=250,  # Leave room for the .json suffix in a 255-byte filename.
        description="A capture filename stem, unique ignoring case; Windows device names are not allowed.",
    )
    tool: str = Field(min_length=1, pattern=r"\S")
    arguments: dict[str, JsonValue] = Field(default_factory=dict)
    expect: Annotated[_ToolExpectation | None, BeforeValidator(_not_null)] = Field(
        default_factory=lambda: None, json_schema_extra=_omittable_schema,
    )
    profile: bool = False

    @field_validator("name")
    @classmethod
    def _not_device_name(cls, name: str) -> str:
        if name.partition(".")[0].lower() in _WINDOWS_DEVICE_NAMES:
            raise ValueError("name must not be a Windows device name")
        return name

    @model_validator(mode="after")
    def _profile_expects_success(self) -> ToolExample:
        if self.profile and (self.expect is None or self.expect.is_error):
            raise ValueError("profile: true requires a success expect block")
        return self


def _duplicate_name(examples: Sequence[ToolExample]) -> str | None:
    seen: set[str] = set()
    for example in examples:
        key = example.name.casefold()
        if key in seen:
            return example.name
        seen.add(key)
    return None


class _ExamplesFile(_ExampleModel):
    examples: list[ToolExample] = Field(min_length=1)

    @field_validator("examples")
    @classmethod
    def _unique_names(cls, examples: list[ToolExample]) -> list[ToolExample]:
        if (name := _duplicate_name(examples)) is not None:
            raise ValueError(f"example name {name!r} is duplicated (names are case-insensitive)")
        return examples


def examples_json_schema() -> dict[str, Any]:
    """The JSON Schema of a standalone tool examples file."""
    return _ExamplesFile.model_json_schema()


def load_examples(path: Path) -> tuple[ToolExample, ...]:
    """Read and validate a UTF-8 examples YAML file, keeping file order."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, ValueError) as exc:
        raise ToolExampleError(f"cannot read tool examples {path}: {exc}") from exc
    try:
        data = yaml.safe_load(text)
    except (yaml.YAMLError, ValueError, RecursionError) as exc:
        mark = getattr(exc, "problem_mark", None)
        location = f" (line {mark.line + 1}, column {mark.column + 1})" if mark is not None else ""
        raise ToolExampleError(f"invalid YAML in tool examples {path}{location}") from exc
    try:
        return tuple(_ExamplesFile.model_validate(data).examples)
    except ValidationError as exc:
        details = []
        for error in exc.errors(include_input=False):
            loc = ""
            for part in error["loc"]:
                loc = f"{loc}[{part}]" if isinstance(part, int) else f"{loc}.{part}" if loc else part
            details.append(f"  {loc or '<root>'}: {error['msg'].removeprefix('Value error, ')}")
        raise ToolExampleError(f"invalid tool examples {path}:\n" + "\n".join(details)) from exc


def _key_path(path: str, key: str) -> str:
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
        return f"{path}.{key}"
    return f"{path}[{json.dumps(key)}]"


def _mismatch(expected: JsonValue, actual: Any, path: str, *, exact: bool = False) -> str | None:
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return path
        for key, value in expected.items():
            field = _key_path(path, key)
            if key not in actual:
                return field
            if (mismatch := _mismatch(value, actual[key], field, exact=exact)) is not None:
                return mismatch
        # Report the containing object rather than exposing unexpected result keys.
        return path if exact and len(actual) != len(expected) else None
    if isinstance(expected, list):
        if not isinstance(actual, list) or len(actual) != len(expected):
            return path
        for i, (want, got) in enumerate(zip(expected, actual, strict=True)):
            if (mismatch := _mismatch(want, got, f"{path}[{i}]", exact=True)) is not None:
                return mismatch
        return None
    # int and float are JSON numbers; bool is a separate JSON type.
    comparable = type(actual) is type(expected) or (type(actual) in (int, float) and type(expected) in (int, float))
    return None if comparable and actual == expected else path


def check_example(example: ToolExample, result: dict[str, Any]) -> str | None:
    """Return the first failing MCP result field path, or None if no assertion failed."""
    expect = example.expect
    if expect is None:
        return None
    if result.get("isError", False) is not expect.is_error:
        return "isError"
    if expect.structured_content is not None:
        return _mismatch(expect.structured_content, result.get("structuredContent"), "structuredContent")
    return None


def _check_capture_target(path: Path, *, force: bool) -> None:
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return
    if not stat.S_ISREG(mode):
        raise ToolExampleError(f"capture path {path} already exists and is not a regular file")
    if not force:
        raise ToolExampleError(f"capture path {path} already exists; pass --force to replace it")


def capture_paths(examples: Sequence[ToolExample], output_dir: Path, *, force: bool = False) -> dict[str, Path]:
    """Check that every capture can be created or replaced before making any tool calls."""
    if (name := _duplicate_name(examples)) is not None:
        raise ToolExampleError(f"capture name {name!r} is duplicated (names are case-insensitive)")
    paths = {example.name: output_dir / f"{example.name}.json" for example in examples}
    by_name = {path.name.casefold(): path.name for path in paths.values()}
    try:
        output_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        for entry in output_dir.iterdir():
            name = by_name.get(entry.name.casefold())
            if name is not None and name != entry.name:
                raise ToolExampleError(f"capture path {entry} already exists with different spelling from {name}")
        for path in paths.values():
            _check_capture_target(path, force=force)
        # Test actual file creation (including ACLs and read-only mounts), with no leftover file.
        with tempfile.TemporaryFile(dir=output_dir):
            pass
    except (OSError, ValueError) as exc:
        raise ToolExampleError(f"cannot prepare capture directory {output_dir}: {exc}") from exc
    return paths


def _compact_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _json_bytes(data: Any) -> bytes:
    # If a JSON string contains an escaped lone surrogate, keep it escaped in UTF-8.
    return _compact_json(data).encode("utf-8", errors="backslashreplace")


def _owner_only(path: str, flags: int) -> int:
    return os.open(path, flags, 0o600)


def _replace_capture(path: Path, payload: bytes) -> None:
    # Write privately next to the target, then replace the directory entry without
    # following symlinks or truncating an existing capture if the write fails.
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as capture:
            temporary = Path(capture.name)
            capture.write(payload)
        _check_capture_target(path, force=True)
        temporary.replace(path)
        temporary = None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def write_capture(path: Path, example: ToolExample, result: dict[str, Any], *, force: bool = False) -> None:
    """Create a private capture, or replace a regular file when explicitly requested."""
    envelope = {
        "schema_version": 1,
        "example": example.name,
        "request": {"method": "tools/call", "params": {"name": example.tool, "arguments": example.arguments}},
        "result": result,
    }
    try:
        payload = (json.dumps(envelope, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode(
            "utf-8", errors="backslashreplace"
        )
        if force:
            _replace_capture(path, payload)
        else:
            with open(path, "xb", opener=_owner_only) as capture:
                capture.write(payload)
    except FileExistsError:
        raise ToolExampleError(f"capture path {path} already exists; pass --force to replace it") from None
    except (OSError, ValueError, TypeError, RecursionError) as exc:
        raise ToolExampleError(f"cannot write capture {path}: {exc}") from exc


def serialized_result_bytes(result: dict[str, Any]) -> int:
    """Return compact UTF-8 JSON bytes for the result alone, not wire or capture bytes."""
    return len(_json_bytes(result))


def estimate_reply_tokens(result: dict[str, Any]) -> int | None:
    """Estimate text (or fallback structured JSON), not provider-billed tokens."""
    content = result.get("content", [])
    if not isinstance(content, list) or any(
        not isinstance(part, dict) or part.get("type") != "text" or not isinstance(part.get("text"), str)
        for part in content
    ):
        return None
    if any(part["text"] for part in content):
        return estimate_tokens(result_text(result))
    if "structuredContent" not in result:
        return 0
    return estimate_tokens(_json_bytes(result["structuredContent"]).decode("utf-8"))
