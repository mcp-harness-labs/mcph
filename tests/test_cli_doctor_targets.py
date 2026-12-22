import json

import pytest
from typer.testing import CliRunner

from mcph import doctor
from mcph.cli import app
from mcph.mcp_client import ServerError, ServerSnapshot, ToolInfo

runner = CliRunner()


@pytest.fixture
def project(tmp_path, monkeypatch):
    config = tmp_path / "custom.yaml"
    config.write_text(
        """extends: [builtin:core]
servers:
  - {name: orders, transport: stdio, command: unused}
  - {name: billing, transport: stdio, command: unused}
  - {name: partner, transport: http, url: 'http://partner.invalid/mcp'}
"""
    )
    contacted = []

    async def snapshot(server, *, cwd, timeout):
        assert cwd == tmp_path
        contacted.append(server.name)
        if server.name == "partner":
            raise ServerError("cannot connect")
        name = "getOrder" if server.name == "orders" else "get_invoice"
        return ServerSnapshot(server.name, "1", "2025-11-25", 1.0, (ToolInfo(name),))

    monkeypatch.setattr(doctor, "snapshot_server", snapshot)
    return ["-c", str(config), "doctor", "run"], contacted


@pytest.mark.parametrize(
    ("options", "expected", "exit_code"),
    [
        ([], ["orders", "billing", "partner"], 1),
        (["--target", "billing"], ["billing"], 0),
        (["--target", "billing, orders"], ["orders", "billing"], 1),
        (["--target", "billing", "--target", "billing"], ["billing"], 0),
    ],
)
def test_doctor_checks_and_exports_only_selected_servers(project, options, expected, exit_code):
    command, contacted = project
    result = runner.invoke(app, [*command, "--strict", "--json", *options])

    assert result.exit_code == exit_code, result.output
    assert contacted == expected
    report = json.loads(result.stdout)
    assert list(report["servers"]) == expected
    assert report["servers"]["billing"]["rules"]["core.tool_name_snake_case"]["findings"] == []
    if "orders" in expected:
        assert report["servers"]["orders"]["rules"]["core.tool_name_snake_case"]["findings"]


def test_doctor_profiles_only_the_selected_server_in_text_output(project):
    command, contacted = project
    result = runner.invoke(app, [*command, "--target", "billing", "--profile"])

    assert result.exit_code == 0, result.output
    assert contacted == ["billing"]
    assert "Checking 1 server from" in result.stdout
    assert "get_invoice" in result.stdout
    assert "orders" not in result.stdout
    assert "partner" not in result.stdout


@pytest.mark.parametrize(
    ("target", "error"),
    [
        ("orders,typo", "no server named 'typo'"),
        ("gateway", "no server named 'gateway'"),
        (" , ", "--target requires at least one server name"),
    ],
)
def test_doctor_rejects_invalid_targets_before_contacting_any_server(project, target, error):
    command, contacted = project
    result = runner.invoke(app, [*command, "--json", "--target", target])

    assert result.exit_code == 2, result.output
    assert contacted == []
    assert result.stdout == ""
    assert error in result.stderr
    if "no server" in error:
        assert "known: orders, billing, partner" in result.stderr
