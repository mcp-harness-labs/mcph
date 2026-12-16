"""CLI tests for mcph server diff."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from mcph.cli import app

runner = CliRunner()


def test_cli_server_diff_success(tmp_path: Path):
    base_file = tmp_path / "base.json"
    head_file = tmp_path / "head.json"

    base_data = {
        "schema_version": 1,
        "server": "orders",
        "transport": "stdio",
        "server_version": "1.0.0",
        "tools_count": 1,
        "tools_tokens": 120,
        "tools": [
            {
                "name": "get_order",
                "description": "Fetch order details.",
                "estimated_tokens": 120,
                "input_schema": {
                    "type": "object",
                    "properties": {"order_id": {"type": "string"}},
                    "required": ["order_id"],
                },
            }
        ],
    }

    head_data = {
        "schema_version": 1,
        "server": "orders",
        "transport": "stdio",
        "server_version": "1.1.0",
        "tools_count": 2,
        "tools_tokens": 250,
        "tools": [
            {
                "name": "get_order",
                "description": "Fetch order details by order_id.",
                "estimated_tokens": 130,
                "input_schema": {
                    "type": "object",
                    "properties": {"order_id": {"type": "string"}},
                    "required": ["order_id"],
                },
            },
            {
                "name": "create_order",
                "description": "Create a new order.",
                "estimated_tokens": 120,
                "input_schema": {
                    "type": "object",
                    "properties": {"items": {"type": "array"}},
                },
            },
        ],
    }

    base_file.write_text(json.dumps(base_data), encoding="utf-8")
    head_file.write_text(json.dumps(head_data), encoding="utf-8")

    result = runner.invoke(app, ["server", "diff", str(base_file), str(head_file)])
    assert result.exit_code == 0
    assert "Base: " in result.output
    assert "Head: " in result.output
    assert "Added tools (1):" in result.output
    assert "+ create_order" in result.output
    assert "Modified tools (1):" in result.output
    assert "~ get_order" in result.output

    # Test --json flag
    json_result = runner.invoke(app, ["server", "diff", str(base_file), str(head_file), "--json"])
    assert json_result.exit_code == 0
    diff_data = json.loads(json_result.output)
    assert diff_data["schema_version"] == 1
    assert diff_data["base"]["server"] == "orders"
    assert diff_data["head"]["server_version"] == "1.1.0"
    assert diff_data["summary"]["added_count"] == 1
    assert diff_data["summary"]["modified_count"] == 1
    assert len(diff_data["added_tools"]) == 1
    assert diff_data["added_tools"][0]["name"] == "create_order"
    assert len(diff_data["modified_tools"]) == 1
    assert diff_data["modified_tools"][0]["name"] == "get_order"
    assert diff_data["modified_tools"][0]["token_delta"] == 10


def test_cli_server_diff_nonexistent_file(tmp_path: Path):
    valid_file = tmp_path / "valid.json"
    valid_file.write_text(json.dumps({"server": "test", "tools": []}), encoding="utf-8")
    nonexistent = tmp_path / "missing.json"

    result = runner.invoke(app, ["server", "diff", str(valid_file), str(nonexistent)])
    assert result.exit_code == 2


def test_cli_server_diff_corrupt_file(tmp_path: Path):
    valid_file = tmp_path / "valid.json"
    valid_file.write_text(json.dumps({"server": "test", "tools": []}), encoding="utf-8")
    bad_file = tmp_path / "bad.json"
    bad_file.write_text("{ unclosed json", encoding="utf-8")

    result = runner.invoke(app, ["server", "diff", str(valid_file), str(bad_file)])
    assert result.exit_code == 2
    assert "Error:" in result.output
