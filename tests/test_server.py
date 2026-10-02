from dataclasses import replace

import pytest

from bentra_mcp.server import build_server

pytestmark = pytest.mark.anyio


async def tool_map(server):
    return {t.name: t for t in await server.list_tools()}


async def test_annotations(server):
    tools = await tool_map(server)
    assert tools["list_workflows"].annotations.read_only_hint is True
    assert tools["delete_file"].annotations.destructive_hint is True
    assert tools["approve_request"].annotations.destructive_hint is True
    assert tools["create_workflow"].annotations.read_only_hint is False
    assert tools["create_workflow"].annotations.destructive_hint is False
    assert all(t.annotations.open_world_hint is False for t in tools.values())


async def test_every_tool_has_a_description(server):
    for tool in await server.list_tools():
        assert tool.description and len(tool.description) > 20, tool.name


async def test_read_only_registers_only_reads_and_no_prompt(config, client):
    server = build_server(replace(config, read_only=True), client)
    tools = await tool_map(server)
    assert tools, "expected read tools"
    assert all(t.annotations.read_only_hint for t in tools.values())
    assert "create_workflow" not in tools
    assert await server.list_prompts() == []


async def test_toolset_filter(config, client):
    server = build_server(replace(config, toolsets=("runs",)), client)
    assert set(await tool_map(server)) == {
        "trigger_run",
        "list_runs",
        "get_run",
        "rerun",
        "cancel_run",
    }


async def test_form_schema_resource_reads_from_bentra(server, bentra):
    bentra.body = {"title": "Bento Form", "type": "object"}
    contents = list(await server.read_resource("bentra://schemas/form"))
    assert '"title": "Bento Form"' in contents[0].content
    assert bentra.last.url.path == "/orgs/acme/api/v1/schemas/form/"


async def test_create_request_workflow_prompt(server):
    result = await server.get_prompt("create_request_workflow", {"goal": "make S3 buckets"})
    text = result.messages[0].content.text
    assert "make S3 buckets" in text
    assert "bentra://schemas/form" in text
