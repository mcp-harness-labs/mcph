import json
from pathlib import Path

import pytest
from jsonschema import validate
from typer.testing import CliRunner

from mcph import doctor
from mcph.auth_probe import AuthInfo
from mcph.cli import app
from mcph.doctor_report import doctor_report_json_schema
from mcph.mcp_client import ServerError, ServerSnapshot

runner = CliRunner()


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    pack = tmp_path / "pack"
    pack.mkdir()
    (pack / "mcph-pack.yaml").write_text("name: local\nversion: '1.0'\nrules: [checks.py]\n")
    (pack / "checks.py").write_text(
        """from mcph.extensions import doctor_rule

print('pack loaded')

@doctor_rule(id='local.naming', description='Names')
def naming(context):
    print('checking naming')
    return ['camelCase name']

@doctor_rule(id='local.http', description='HTTP only', transports=('http',))
def http_only(context):
    return []

@doctor_rule(id='local.disabled', description='Disabled')
def disabled(context):
    raise AssertionError('disabled rule ran')
"""
    )
    Path("mcph.yaml").write_text(
        """extends: [./pack]
servers:
  - {name: orders, transport: stdio, command: private-binary}
doctor:
  rules: {local.disabled: 'off'}
"""
    )

    async def snapshot(*args, **kwargs):
        return ServerSnapshot("private-identity", "1", "2025-11-25", 1.0, ())

    monkeypatch.setattr(doctor, "snapshot_server", snapshot)
    return pack


@pytest.mark.parametrize(("options", "exit_code"), [([], 0), (["--strict"], 1)])
def test_doctor_run_json_reserves_stdout_and_includes_effective_rules(project, options, exit_code):
    result = runner.invoke(app, ["doctor", "run", "--json", "--profile", *options])
    assert result.exit_code == exit_code, result.output
    report = json.loads(result.stdout)
    validate(report, doctor_report_json_schema())
    assert result.stderr.splitlines() == ["pack loaded", "checking naming"]
    assert report["schema_version"] == 1
    assert report["rules"] == {
        "local.naming": {"setting": "warn", "pack": "local", "pack_version": "1.0"},
        "local.http": {"setting": "warn", "pack": "local", "pack_version": "1.0"},
        "local.disabled": {"setting": "off", "pack": "local", "pack_version": "1.0"},
    }
    assert report["servers"]["orders"] == {
        "transport": "stdio",
        "connection": "ok",
        "rules": {
            "local.naming": {
                "outcome": "ran", "reason": None,
                "findings": [{"severity": "warn", "message": "camelCase name"}],
            },
            "local.disabled": {"outcome": "off", "reason": None, "findings": []},
        },
    }
    assert report["warnings"] == []
    assert "private-" not in result.stdout
    assert "startup" not in result.stdout


@pytest.mark.parametrize(("timed_out", "connection"), [(True, "timeout"), (False, "failed")])
def test_failed_run_exports_json_without_exception_auth_or_stderr(project, monkeypatch, timed_out, connection):
    with (project / "checks.py").open("a") as checks:
        checks.write(
            """
@doctor_rule(id='local.broken', description='Cannot run', needs_connection=False)
def broken(context):
    raise RuntimeError('private-exception')
"""
        )

    async def fail(*args, **kwargs):
        raise ServerError(
            "private-error", stderr_tail="private-stderr",
            auth=AuthInfo(challenge="private-challenge"), timed_out=timed_out,
        )

    monkeypatch.setattr(doctor, "snapshot_server", fail)
    result = runner.invoke(app, ["doctor", "run", "--json"])
    assert result.exit_code == 1, result.output
    server = json.loads(result.stdout)["servers"]["orders"]
    assert "private-" not in result.stdout
    assert server["connection"] == connection
    assert server["rules"]["local.naming"] == {
        "outcome": "skipped", "reason": "mcph could not connect to the server", "findings": [],
    }
    assert server["rules"]["local.broken"]["findings"] == [
        {"severity": "error", "message": "the rule failed"},
    ]


def test_invalid_config_has_no_json_report(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("mcph.yaml").write_text("servers: []\nunrecognized: true\n")
    result = runner.invoke(app, ["doctor", "run", "--json"])
    assert result.exit_code == 2
    assert result.stdout == ""
    assert "unrecognized" in result.stderr


def _rule(outcome="ran", *, reason=None, findings=()):
    return {
        "outcome": outcome, "reason": reason,
        "findings": [{"severity": severity, "message": message} for severity, message in findings],
    }


def _server(connection="ok", transport="stdio", **rules):
    return {"connection": connection, "transport": transport, "rules": rules}


def _definition(setting="warn", version="1.0"):
    return {"setting": setting, "pack": "local", "pack_version": version}


def _save(path, *, servers=None, warnings=(), rules=None):
    path.write_text(json.dumps({
        "schema_version": 1, "servers": servers or {}, "warnings": warnings, "rules": rules or {},
    }))
    return str(path)


def test_offline_diff_reports_diagnostics_and_comparability(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    base = _save(
        Path("base.json"),
        servers={
            "orders": _server(
                "timeout", finding=_rule(findings=[("warn", "original")]),
                enabled=_rule("off"), removed=_rule(),
                changed_reason=_rule("skipped", reason="not connected"),
                text=_rule(findings=[("warn", "old text")]),
                cleared=_rule(findings=[("error", "to be fixed")]),
            ),
            "retired": _server(),
            "docs": _server(),
        },
        rules={
            "finding": _definition(), "retired_check": _definition(),
            "enabled": _definition("off"), "removed": _definition(),
            "changed_reason": _definition(), "text": _definition(), "cleared": _definition(),
        },
        warnings=["old warning"],
    )
    head = _save(
        Path("head.json"),
        servers={
            "orders": _server(
                transport="http", finding=_rule(findings=[("error", "original")]),
                enabled=_rule(), added=_rule("skipped", reason="not needed"),
                changed_reason=_rule("skipped", reason="not needed"),
                text=_rule(findings=[("warn", "new text")]), cleared=_rule(),
            ),
            "added": _server(),
            "docs": _server("failed"),
        },
        rules={
            "finding": _definition("error", "2.0"), "new_check": _definition(),
            "enabled": _definition(), "added": _definition(),
            "changed_reason": _definition(), "text": _definition(), "cleared": _definition(),
        },
        warnings=["new warning"],
    )
    result = runner.invoke(app, ["doctor", "diff", base, head])
    assert result.exit_code == 0, result.output
    for expected in (
        "'retired_check': removed", "'new_check': added", "severity policy changed",
        "rule behavior may differ", "Server 'retired': removed", "Server 'added': added",
        "Transport: stdio -> http", "Connection: timeout -> ok", "Connection: ok -> failed",
        "'removed': removed (was ran (0 warn, 0 error))", "'added': added (skipped ('not needed'))",
        "'enabled': off -> ran (0 warn, 0 error)", "'cleared': ran (0 warn, 1 error) -> ran (0 warn, 0 error)",
        "'finding': ran (1 warn, 0 error) -> ran (0 warn, 1 error)",
        "'changed_reason': skipped ('not connected') -> skipped ('not needed')",
        "'text': finding details changed; counts unchanged", "BASE warn: 'old text'", "HEAD warn: 'new text'",
        "Added: 'new warning'", "Removed: 'old warning'",
    ):
        assert expected in result.stdout


def test_diff_ignores_finding_and_warning_order(tmp_path):
    findings = [("error", "failure"), ("warn", "warning"), ("warn", "another")]
    base = _save(tmp_path / "base.json", servers={"test": _server(name=_rule(findings=findings))},
                 warnings=["x", "y"], rules={"name": _definition()})
    head = _save(tmp_path / "head.json", servers={"test": _server(name=_rule(findings=findings[::-1]))},
                 warnings=["y", "x"], rules={"name": _definition()})
    result = runner.invoke(app, ["doctor", "diff", base, head])
    assert result.exit_code == 0
    assert result.stdout == "No Doctor diagnostic changes.\n"


@pytest.mark.parametrize("content", [
    None, "not JSON", "[]",
    json.dumps({"schema_version": 2, "servers": {}, "rules": {}, "warnings": []}),
    json.dumps({"schema_version": True, "servers": {}, "rules": {}, "warnings": []}),
])
def test_diff_rejects_invalid_reports(tmp_path, content):
    base = _save(tmp_path / "base.json")
    head = tmp_path / "invalid.json"
    if content is not None:
        head.write_text(content)
    result = runner.invoke(app, ["doctor", "diff", base, str(head)])
    assert result.exit_code == 2
    assert result.stdout == ""
    assert "invalid.json" in result.stderr
    assert ("cannot read" if content is None else "not a valid Doctor JSON report") in result.stderr


@pytest.mark.parametrize("rule", [_rule("off", findings=[("warn", "bad")]), _rule("skipped")])
def test_diff_rejects_inconsistent_rule_results(tmp_path, rule):
    base = _save(tmp_path / "base.json")
    head = _save(tmp_path / "head.json", servers={"test": _server(name=rule)}, rules={"name": _definition()})
    result = runner.invoke(app, ["doctor", "diff", base, head])
    assert result.exit_code == 2
    assert "not a valid Doctor JSON report" in result.stderr
