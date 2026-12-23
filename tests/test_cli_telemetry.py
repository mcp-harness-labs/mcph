import json
import os
import stat
import subprocess
import sys
from dataclasses import replace

import pytest
from jsonschema import ValidationError, validate
from typer.testing import CliRunner

from mcph import cli, doctor
from mcph.mcp_client import ServerError, ServerSnapshot, ToolAnnotations, ToolInfo
from mcph.telemetry import KEY_ENV, doctor_telemetry_json_schema, inspect_telemetry_json_schema

runner = CliRunner()
KEY = "12" * 32
INSPECT = ["server", "inspect"]
DOCTOR = ["doctor", "run"]


def invoke(args, *, key=KEY):
    return runner.invoke(cli.app, args, env={KEY_ENV: key})


def payload(result, schema, *, exit_code=0):
    assert result.exit_code == exit_code, (result.output, result.exception)
    value = json.loads(result.stdout)
    validate(value, schema())
    assert "private-" not in result.stdout
    assert KEY not in result.stdout
    return value


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "mcph.yaml").write_text(
        """extends: [./pack]
servers:
  - {name: private-alpha, transport: stdio, command: private-command}
  - {name: private-beta, transport: stdio, command: private-command}
"""
    )
    pack = tmp_path / "pack"
    pack.mkdir()
    (pack / "mcph-pack.yaml").write_text("name: private-pack\nversion: '1.0'\nrules: [checks.py]\n")
    (pack / "checks.py").write_text(
        """from mcph.extensions import doctor_rule

print('private-pack-output')

@doctor_rule(id='private-pack.first', description='private-rule-description')
def check(context):
    return ['private-config-snippet from /private-path']
"""
    )
    return tmp_path


def test_inspect_exports_original_counts_without_private_strings(project, monkeypatch):
    tool = ToolInfo(
        "private-tool", "private-description", "private-title",
        input_schema={
            "type": "object",
            "properties": {"private-argument": {"items": {"type": "string", "enum": ["private-enum"]}}},
            "required": ["private-argument"],
            "description": "private-nested-prose", "example": {"private-key": "private-example"},
        },
        output_schema={"allOf": [{"$ref": "#/private-ref"}, {"type": "string", "default": "private-default"}]},
        annotations=ToolAnnotations(title="private-annotation", read_only_hint=True),
    )

    async def snapshot(*args, **kwargs):
        return ServerSnapshot("private-server-name", "private-version", "version", 0, (tool,))

    monkeypatch.setattr(cli, "snapshot_server", snapshot)
    args = [*INSPECT, "private-alpha", "--json"]
    ordinary = json.loads(invoke(args).stdout)
    assert ordinary["tools"][0]["description"] == "private-description"
    lookup = project / "local.json"
    options = [*args, "--redact", "--local-lookup", str(lookup)]
    value = payload(invoke(options), inspect_telemetry_json_schema)
    entry, = value["tools"]
    assert value["tools_count"] == 1
    assert value["tools_tokens"] == ordinary["tools_tokens"]
    assert entry["estimated_tokens"] == ordinary["tools"][0]["estimated_tokens"]
    assert entry["annotations"]["read_only_hint"] is True
    assert entry["input_schema"].items() >= {"properties": 1, "required": 1, "max_depth": 3}.items()
    assert entry["output_schema"].items() >= {"properties": 0, "required": 0, "max_depth": 2}.items()
    assert json.loads(lookup.read_text()) == {
        "target": {value["target_id"]: "private-alpha"}, "tool": {entry["tool_id"]: "private-tool"},
    }
    assert stat.S_IMODE(lookup.stat().st_mode) == 0o600
    conflict = invoke(options)
    assert conflict.exit_code == 2 and conflict.stdout == ""
    assert "cannot create the local lookup" in conflict.stderr
    with pytest.raises(ValidationError):
        validate({**value, "server_name": "private-server-name"}, inspect_telemetry_json_schema())


def test_fingerprints_track_independent_changes_and_project_keys(project, monkeypatch):
    initial = ToolInfo("private-tool", "private-described", input_schema={
        "type": "object", "properties": {"description": {"type": "number", "default": 2}},
    })
    tool = initial

    async def snapshot(*args, **kwargs):
        return ServerSnapshot(None, None, None, 0, (tool,))

    monkeypatch.setattr(cli, "snapshot_server", snapshot)
    args = [*INSPECT, "private-alpha", "--json", "--redact"]
    base = payload(invoke(args), inspect_telemetry_json_schema)
    entry = base["tools"][0]
    assert base == payload(invoke(args), inspect_telemetry_json_schema)
    different = payload(invoke(args, key="34" * 32), inspect_telemetry_json_schema)
    assert different["key_id"] != base["key_id"]
    assert different["target_id"] != base["target_id"]
    assert different["tools"][0]["tool_id"] != entry["tool_id"]
    tool = replace(initial, description="private-changed", estimated_tokens=0, input_schema={
        "properties": {"description": {"default": "private-literal", "type": "number"}}, "type": "object",
    })
    changed = payload(invoke(args), inspect_telemetry_json_schema)["tools"][0]
    assert changed["tool_id"] == entry["tool_id"]
    assert changed["description_fingerprint"] != entry["description_fingerprint"]
    assert changed["input_schema"] == entry["input_schema"]
    tool = replace(initial, input_schema={"type": "object", "properties": {"description": {"type": "string"}}})
    changed = payload(invoke(args), inspect_telemetry_json_schema)["tools"][0]
    assert changed["description_fingerprint"] == entry["description_fingerprint"]
    assert changed["input_schema"]["fingerprint"] != entry["input_schema"]["fingerprint"]


def test_gateway_tool_ids_distinguish_upstreams_and_match_single_inspection(project, monkeypatch):
    async def snapshot(*args, **kwargs):
        return ServerSnapshot(None, None, None, 0, (ToolInfo("private-tool"),))

    monkeypatch.setattr(cli, "snapshot_server", snapshot)
    gateway = payload(invoke([*INSPECT, "gateway", "--json", "--redact"]), inspect_telemetry_json_schema)
    single = payload(invoke([*INSPECT, "private-alpha", "--json", "--redact"]), inspect_telemetry_json_schema)
    first, second = gateway["tools"]
    assert first["tool_id"] != second["tool_id"]
    assert first["tool_id"] == single["tools"][0]["tool_id"]
    assert first["target_id"] == single["target_id"] != gateway["target_id"]
    assert gateway["tools_tokens"] == first["estimated_tokens"] + second["estimated_tokens"]


def test_direct_url_and_server_failure_do_not_expose_inspection_details(project, monkeypatch):
    async def snapshot(*args, **kwargs):
        assert KEY_ENV not in os.environ
        print("private-nonjson-output")
        return ServerSnapshot(None, None, None, 0, (), transport="http")

    monkeypatch.setattr(cli, "snapshot_server", snapshot)
    args = [*INSPECT, "https://private-host.test/private-endpoint", "--json", "--redact"]
    assert payload(invoke(args), inspect_telemetry_json_schema)["transport"] == "http"

    async def fail(*args, **kwargs):
        raise ServerError("private-error", stderr_tail="private-stdio-stderr")

    monkeypatch.setattr(cli, "snapshot_server", fail)
    result = invoke(args)
    assert result.exit_code == 1 and result.stdout == ""
    assert result.stderr == "Error: could not inspect the target.\n"


def test_doctor_keeps_selected_scope_rule_counts_and_normal_status(project, monkeypatch):
    async def snapshot(target, **kwargs):
        assert KEY_ENV not in os.environ
        if target.name == "private-beta":
            raise ServerError("private-timeout-error", stderr_tail="private-stdio-stderr", timed_out=True)
        return ServerSnapshot(None, None, None, 0, ())

    monkeypatch.setattr(doctor, "snapshot_server", snapshot)
    args = [*DOCTOR, "--json", "--redact"]
    lookup = project / "doctor-names.json"
    result = invoke([*args, "--target", "private-alpha", "--strict", "--local-lookup", str(lookup)])
    partial = payload(result, doctor_telemetry_json_schema, exit_code=1)
    assert "private-pack-output" in result.stderr
    assert partial["scope"] == "selected"
    server, = partial["servers"]
    rule, = partial["rules"]
    assert rule["setting"] == "warn"
    assert server["rules"] == [{"rule_id": rule["rule_id"], "outcome": "ran", "warnings": 1, "errors": 0}]
    assert json.loads(lookup.read_text()) == {
        "target": {server["target_id"]: "private-alpha"}, "rule": {rule["rule_id"]: "private-pack.first"},
    }
    complete = payload(invoke(args), doctor_telemetry_json_schema, exit_code=1)
    assert complete["scope"] == "all"
    assert complete["servers"][0] == server
    failed = complete["servers"][1]
    assert failed["connection"] == "timeout"
    assert failed["rules"][0] == {"rule_id": rule["rule_id"], "outcome": "skipped", "warnings": 0, "errors": 0}


def test_redacted_doctor_reserves_real_stdout_from_pack_subprocesses(project):
    with (project / "pack" / "checks.py").open("a") as pack:
        pack.write("\nimport subprocess\nimport sys\nsubprocess.run([sys.executable, '-c', \"print('private-subprocess-output')\"], check=True)\n")
    result = subprocess.run(
        [sys.executable, "-m", "mcph", *DOCTOR, "--json", "--redact"],
        env={**os.environ, KEY_ENV: KEY}, capture_output=True, text=True, timeout=15,
    )
    assert result.returncode == 1, result.stderr  # The fixture's server command does not exist.
    assert json.loads(result.stdout)["kind"] == "doctor_telemetry"
    assert "private-" not in result.stdout
    assert "private-subprocess-output" in result.stderr


@pytest.mark.parametrize(("args", "key", "message"), [
    ([*DOCTOR, "--redact"], KEY, "--redact requires --json"),
    ([*INSPECT, "private-alpha", "--json", "--local-lookup", "lookup.json"], KEY, "--local-lookup requires --redact"),
    ([*INSPECT, "private-alpha", "--redact", "--json", "--schema"], KEY, "--redact cannot be combined with --schema"),
    ([*INSPECT, "private-alpha", "--redact", "--json"], None, KEY_ENV),
    ([*DOCTOR, "--redact", "--json"], "private-bad-key", KEY_ENV),
])
def test_redaction_options_fail_closed(args, key, message):
    result = invoke(args, key=key)
    assert result.exit_code == 2 and result.stdout == ""
    assert message in result.stderr
    assert "private-" not in result.stderr
