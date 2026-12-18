"""End-to-end tests of tool metadata and examples against real MCP servers."""

import json
import textwrap

import pytest
from mcp import types as mcp_types
from mcp.client.session import ClientSession
from typer.testing import CliRunner

from mcph.cli import app

pytestmark = pytest.mark.e2e

# A rule that reports the data it can see, so the test can read it from the report.
SHOW_TOOLS = """
from mcph.extensions import doctor_rule


@doctor_rule(id="acme.show", description="Shows what a rule sees of each tool.")
def show(context):
    for tool in context.snapshot.tools:
        hints = tool.annotations
        yield (
            f"{tool.name}: title={tool.title!r} "
            f"read_only={hints.read_only_hint} destructive={hints.destructive_hint} "
            f"idempotent={hints.idempotent_hint} open_world={hints.open_world_hint} "
            f"hint_title={hints.title!r} "
            f"args={sorted(tool.input_schema.get('properties', {}))} "
            f"required={tool.input_schema.get('required', [])} "
            f"output={'declared' if tool.output_schema else 'none'}"
        )
"""


@pytest.fixture
def show_tools(project):
    pack = project.root / "packs" / "acme"
    (pack / "rules").mkdir(parents=True)
    (pack / "mcph-pack.yaml").write_text(
        'name: acme\nversion: "1"\nrules:\n  - rules/show.py\n'
    )
    (pack / "rules" / "show.py").write_text(textwrap.dedent(SHOW_TOOLS))


def lines_for(result, tool: str) -> list[str]:
    return [line for line in result.output.splitlines() if f"acme.show: {tool}:" in line]


def test_a_rule_sees_the_title_annotations_arguments_and_output_schema_of_a_tool(
    project, show_tools
):
    project.write_config(
        project.demo_server("orders", tools="get_order", rich_tool=1),
        extends=["./packs/acme"],
    )

    result = project.doctor()

    assert result.exit_code == 0, result.output
    [line] = lines_for(result, "rich_order")
    assert line.endswith(
        "rich_order: title='Rich order' read_only=True destructive=False idempotent=True "
        "open_world=False hint_title='Order getter' "
        "args=['order_id', 'tags', 'verbose'] required=['order_id'] output=declared"
    )


def test_a_tool_without_annotations_says_nothing_instead_of_false(project, show_tools):
    project.write_config(
        project.demo_server("orders", tools="get_order"), extends=["./packs/acme"]
    )

    result = project.doctor()

    [line] = lines_for(result, "get_order")
    assert (
        "read_only=None destructive=None idempotent=None open_world=None hint_title=None "
        "args=[] required=[]"
    ) in line


def test_the_data_arrives_over_http_too(project, show_tools, start_http_server):
    url = start_http_server(rich_tool=1, tools="get_order")
    project.write_config(project.http_entry("docs", url), extends=["./packs/acme"])

    result = project.doctor()

    assert result.exit_code == 0, result.output
    [line] = lines_for(result, "rich_order")
    assert "read_only=True" in line and "args=['order_id', 'tags', 'verbose']" in line


@pytest.fixture
def direct_examples(malformed_config_in_cwd):
    path = malformed_config_in_cwd.with_name("examples.yaml")
    path.write_text(textwrap.dedent("""\
        examples:
          - name: profiled-order
            tool: rich_order
            arguments: {order_id: 7}
            profile: true
            expect:
              structured_content: {id: 7}
          - name: check-only
            tool: rich_order
            arguments: {order_id: 8}
            expect:
              structured_content: {id: 8}
        """), encoding="utf-8")
    return path.name  # Pass a path relative to the invoking directory.


def test_direct_url_inspection_only_calls_tools_with_explicit_profile_examples(
    start_http_server, direct_examples, monkeypatch,
):
    url = start_http_server(rich_tool=1)
    runner = CliRunner()
    tool_calls = []
    send_request = ClientSession.send_request

    async def record_calls(self, request, *args, **kwargs):
        if isinstance(request, mcp_types.CallToolRequest):
            tool_calls.append((request.params.name, request.params.arguments))
        return await send_request(self, request, *args, **kwargs)

    monkeypatch.setattr(ClientSession, "send_request", record_calls)

    inspection = runner.invoke(app, ["server", "inspect", url, "--json"])
    assert inspection.exit_code == 0, inspection.output
    snapshot = json.loads(inspection.stdout)
    assert (snapshot["server"], snapshot["transport"], snapshot["server_name"]) == (url, "http", "e2e-server")
    assert "rich_order" in {tool["name"] for tool in snapshot["tools"]}
    static = runner.invoke(app, ["server", "inspect", url, "--profile"])
    assert static.exit_code == 0, static.output
    assert "Token Profile:" in static.output and "rich_order" in static.output
    assert "reply:" not in static.output
    assert tool_calls == []

    live = runner.invoke(app, ["server", "inspect", url, "--profile", "--examples-file", direct_examples])
    assert live.exit_code == 0, live.output
    assert "profiled-order: ~" in live.output
    assert "check-only" not in live.output
    assert tool_calls == [("rich_order", {"order_id": 7})]


def test_direct_url_example_check_and_capture_require_an_explicit_file(start_http_server, direct_examples, tmp_path):
    url = start_http_server(rich_tool=1)
    runner = CliRunner()
    output = tmp_path / "captures"
    check = ["server", "example", "check", url]
    capture = ["server", "example", "capture", url, "--output-dir", str(output)]

    for command in (check, capture):
        missing = runner.invoke(app, command)
        assert missing.exit_code == 2, missing.output
        assert "requires `--file`" in missing.output
    assert not output.exists()

    checked = runner.invoke(app, [*check, "--file", direct_examples])
    assert checked.exit_code == 0, checked.output
    assert "PASS   profiled-order (rich_order)" in checked.output
    assert "PASS   check-only (rich_order)" in checked.output

    captured = runner.invoke(app, [*capture, "--file", direct_examples])
    assert captured.exit_code == 0, captured.output
    for name, order_id in (("profiled-order", 7), ("check-only", 8)):
        payload = json.loads((output / f"{name}.json").read_text(encoding="utf-8"))
        assert payload["request"] == {
            "method": "tools/call",
            "params": {"name": "rich_order", "arguments": {"order_id": order_id}},
        }
        assert payload["result"]["structuredContent"] == {"id": order_id}
