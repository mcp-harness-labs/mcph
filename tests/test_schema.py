"""Tests for JSON Schemas and their export / validation."""

import json
import runpy
import sys
from pathlib import Path

import pytest
import yaml
from jsonschema import ValidationError as JsonSchemaValidationError, validate
from jsonschema.validators import validator_for

from mcph.config import config_json_schema
from mcph.eval.suite import suite_json_schema
from mcph.extensions import pack_manifest_json_schema
from mcph.inspect import inspect_diff_json_schema, inspect_snapshot_json_schema
from mcph.schema import (
    DOCTOR_REPORT_SCHEMA_URL,
    EVAL_REPORT_DIFF_SCHEMA_URL,
    EVAL_SUITE_SCHEMA_URL,
    INSPECT_DIFF_SCHEMA_URL,
    INSPECT_SNAPSHOT_SCHEMA_URL,
    MCPH_PACK_SCHEMA_URL,
    MCPH_SCHEMA_URL,
    RUN_REPORT_SCHEMA_URL,
    SCHEMAS,
    TOOL_EXAMPLES_SCHEMA_URL,
    TRACE_EVENT_SCHEMA_URL,
    generate_schemas,
    update_schemas,
)

ROOT = Path(__file__).resolve().parents[1]
SCHEMAS_DIR = ROOT / "schemas"
EXAMPLES_DIR = ROOT / "examples"


def test_schema_urls_are_constructed_properly():
    assert MCPH_SCHEMA_URL == "https://mcp-harness-labs.github.io/mcph/latest/schemas/mcph.schema.json"
    assert MCPH_PACK_SCHEMA_URL == "https://mcp-harness-labs.github.io/mcph/latest/schemas/mcph-pack.schema.json"
    assert EVAL_SUITE_SCHEMA_URL == "https://mcp-harness-labs.github.io/mcph/latest/schemas/eval-suite.schema.json"
    assert TRACE_EVENT_SCHEMA_URL == "https://mcp-harness-labs.github.io/mcph/latest/schemas/trace-event.schema.json"
    assert RUN_REPORT_SCHEMA_URL == "https://mcp-harness-labs.github.io/mcph/latest/schemas/run-report.schema.json"
    assert EVAL_REPORT_DIFF_SCHEMA_URL == "https://mcp-harness-labs.github.io/mcph/latest/schemas/eval-report-diff.schema.json"
    assert INSPECT_SNAPSHOT_SCHEMA_URL == "https://mcp-harness-labs.github.io/mcph/latest/schemas/inspect-snapshot.schema.json"
    assert INSPECT_DIFF_SCHEMA_URL == "https://mcp-harness-labs.github.io/mcph/latest/schemas/inspect-diff.schema.json"
    assert DOCTOR_REPORT_SCHEMA_URL == "https://mcp-harness-labs.github.io/mcph/latest/schemas/doctor-report.schema.json"
    assert TOOL_EXAMPLES_SCHEMA_URL == "https://mcp-harness-labs.github.io/mcph/latest/schemas/tool-examples.schema.json"


def test_config_json_schema_matches_direct_call():
    assert config_json_schema() == SCHEMAS["mcph.schema.json"]()


def test_pack_manifest_json_schema_matches_direct_call():
    assert pack_manifest_json_schema() == SCHEMAS["mcph-pack.schema.json"]()


def test_suite_json_schema_matches_direct_call():
    assert suite_json_schema() == SCHEMAS["eval-suite.schema.json"]()


def test_inspect_snapshot_json_schema_matches_direct_call():
    assert inspect_snapshot_json_schema() == SCHEMAS["inspect-snapshot.schema.json"]()


def test_inspect_diff_json_schema_matches_direct_call():
    assert inspect_diff_json_schema() == SCHEMAS["inspect-diff.schema.json"]()


def test_generate_schemas_returns_all_expected_schemas():
    schemas = generate_schemas()
    assert set(schemas.keys()) == {
        "mcph.schema.json",
        "mcph-pack.schema.json",
        "eval-suite.schema.json",
        "tool-examples.schema.json",
        "trace-event.schema.json",
        "run-report.schema.json",
        "eval-report-diff.schema.json",
        "inspect-snapshot.schema.json",
        "inspect-diff.schema.json",
        "doctor-report.schema.json",
        "inspect-telemetry.schema.json",
        "doctor-telemetry.schema.json",
        "eval-telemetry.schema.json",
        "eval-estimate-telemetry.schema.json",
    }


@pytest.mark.parametrize("filename", sorted(SCHEMAS.keys()))
def test_all_schemas_are_registered_and_match_checked_in_files(filename: str):
    schema_file = SCHEMAS_DIR / filename
    assert schema_file.is_file(), f"{filename} is not in {SCHEMAS_DIR}"
    expected = SCHEMAS[filename]()
    actual = json.loads(schema_file.read_text(encoding="utf-8"))
    assert actual == expected, (
        f"schemas/{filename} is out of date: "
        f"run `uv run python -m mcph.schema`"
    )


@pytest.mark.parametrize("filename", sorted(SCHEMAS.keys()))
def test_each_schema_is_a_valid_json_schema(filename: str):
    schema = SCHEMAS[filename]()
    validator_cls = validator_for(schema)
    validator_cls.check_schema(schema)


def test_update_schemas_writes_files_to_directory(tmp_path: Path):
    update_schemas(tmp_path)
    for filename, getter in SCHEMAS.items():
        written_file = tmp_path / filename
        assert written_file.is_file()
        assert json.loads(written_file.read_text(encoding="utf-8")) == getter()


def test_main_updates_schemas(capsys, monkeypatch):
    monkeypatch.delitem(sys.modules, "mcph.schema", raising=False)
    runpy.run_module("mcph.schema", run_name="__main__")
    out = capsys.readouterr().out
    assert f"Updated {len(SCHEMAS)} schema files in schemas/" in out


EXAMPLE_CONFIGS = sorted(EXAMPLES_DIR.rglob("mcph.yaml"))


@pytest.mark.parametrize("config_path", EXAMPLE_CONFIGS, ids=lambda p: str(p.relative_to(ROOT)))
def test_mcph_schema_validates_all_example_configs(config_path: Path):
    schema = config_json_schema()
    data = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    validate(instance=data, schema=schema)


EXAMPLE_PACKS = sorted(
    p for p in EXAMPLES_DIR.rglob("mcph-pack.yaml")
    if "broken" not in str(p)
)


@pytest.mark.parametrize("pack_path", EXAMPLE_PACKS, ids=lambda p: str(p.relative_to(ROOT)))
def test_mcph_pack_schema_validates_all_example_packs(pack_path: Path):
    schema = pack_manifest_json_schema()
    data = yaml.safe_load(pack_path.read_text(encoding="utf-8"))
    validate(instance=data, schema=schema)


EXAMPLE_SUITES = sorted(
    p for p in EXAMPLES_DIR.glob("*/suites/*.yaml")
    if p.is_file()
)


@pytest.mark.parametrize("suite_path", EXAMPLE_SUITES, ids=lambda p: str(p.relative_to(ROOT)))
def test_eval_suite_schema_validates_all_example_suites(suite_path: Path):
    schema = suite_json_schema()
    data = yaml.safe_load(suite_path.read_text(encoding="utf-8"))
    validate(instance=data, schema=schema)


def test_tool_examples_schema_validates_the_inspector_example():
    data = yaml.safe_load((EXAMPLES_DIR / "inspector" / "tool-examples.yaml").read_text(encoding="utf-8"))
    validate(instance=data, schema=SCHEMAS["tool-examples.schema.json"]())


@pytest.mark.parametrize(("filename", "example"), [
    ("inspect-telemetry.schema.json", "17-inspect-telemetry.json"),
    ("doctor-telemetry.schema.json", "18-doctor-telemetry.json"),
])
def test_telemetry_schemas_validate_recorded_examples(filename, example):
    instance = json.loads((EXAMPLES_DIR / "orders-server" / "outputs" / example).read_text(encoding="utf-8"))
    validate(instance, SCHEMAS[filename]())


@pytest.mark.parametrize(("filename", "example"), [
    ("eval-telemetry.schema.json", "15-eval-telemetry.json"),
    ("eval-estimate-telemetry.schema.json", "16-estimate-telemetry.json"),
])
def test_eval_telemetry_schemas_validate_recorded_examples(filename, example):
    instance = json.loads((EXAMPLES_DIR / "eval" / "outputs" / example).read_text(encoding="utf-8"))
    validate(instance, SCHEMAS[filename]())


def test_eval_report_diff_schema_validates_the_recorded_example():
    name = "eval-report-diff.schema.json"
    artifact = EXAMPLES_DIR / "eval" / "outputs" / "13-report-diff.json"
    validate(instance=json.loads(artifact.read_text(encoding="utf-8")), schema=SCHEMAS[name]())


@pytest.mark.parametrize(
    "invalid_config",
    [
        {},  # missing servers
        {"servers": []},  # empty servers
        {"servers": [{"name": "s"}]},  # missing transport
        {"servers": [{"name": "s", "transport": "unknown"}]},  # invalid transport
        {"servers": [{"name": "s", "transport": "stdio", "command": "uv"}], "unknown_field": 123},  # extra field
    ],
)
def test_mcph_schema_rejects_invalid_config(invalid_config: dict):
    schema = config_json_schema()
    with pytest.raises(JsonSchemaValidationError):
        validate(instance=invalid_config, schema=schema)


@pytest.mark.parametrize(
    "invalid_manifest",
    [
        {},  # missing name and version
        {"name": "test"},  # missing version
        {"version": "1.0"},  # missing name
        {"name": "test", "version": "1.0", "unknown_key": "val"},  # extra field
    ],
)
def test_mcph_pack_schema_rejects_invalid_manifest(invalid_manifest: dict):
    schema = pack_manifest_json_schema()
    with pytest.raises(JsonSchemaValidationError):
        validate(instance=invalid_manifest, schema=schema)


@pytest.mark.parametrize(
    "invalid_suite",
    [
        {"unknown_key": 123},  # unknown top-level key
        {"tasks": [{"id": "bad-task", "unknown_field": 456}]},  # extra task field
        {"tasks": "not-a-list"},  # invalid tasks type
        {"checks": {"no_repeats": "not-an-int"}},  # invalid check type
    ],
)
def test_eval_suite_schema_rejects_invalid_suite(invalid_suite: dict):
    schema = suite_json_schema()
    with pytest.raises(JsonSchemaValidationError):
        validate(instance=invalid_suite, schema=schema)


def test_docs_hook_includes_all_schemas():
    import importlib.util
    from mkdocs.structure.files import Files

    hook_file = ROOT / "docs" / "hooks" / "schemas.py"
    spec = importlib.util.spec_from_file_location("docs.hooks.schemas", hook_file)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    files = Files([])
    config = {
        "config_file_path": str(ROOT / "mkdocs.yml"),
        "site_dir": str(ROOT / "site"),
        "use_directory_urls": True,
    }
    result = module.on_files(files, config)
    dest_uris = {f.dest_uri for f in result}
    assert dest_uris == {
        "schemas/mcph.schema.json",
        "schemas/mcph-pack.schema.json",
        "schemas/eval-suite.schema.json",
        "schemas/tool-examples.schema.json",
        "schemas/trace-event.schema.json",
        "schemas/run-report.schema.json",
        "schemas/eval-report-diff.schema.json",
        "schemas/inspect-snapshot.schema.json",
        "schemas/inspect-diff.schema.json",
        "schemas/doctor-report.schema.json",
        "schemas/inspect-telemetry.schema.json",
        "schemas/doctor-telemetry.schema.json",
        "schemas/eval-telemetry.schema.json",
        "schemas/eval-estimate-telemetry.schema.json",
    }
