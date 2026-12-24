"""Project tools call the right endpoints; stacks are listed by project and moved."""

from dataclasses import replace

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from bentra_mcp.server import build_server

pytestmark = pytest.mark.anyio

API = "/orgs/acme/api/v1/"
PROJECT = "5c0e6a8e-1b2c-4d3e-8f90-a1b2c3d4e5f6"
STACK = "7a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d"
CONNECTOR = "0b8f7d3c-1a2b-4c5d-8e9f-a0b1c2d3e4f5"

CASES = [
    ("list_projects", {}, "GET", "projects/", {"page": "1", "page_size": "100"}, None),
    (
        "list_projects",
        {"workspace": "platform", "query": "net"},
        "GET",
        "projects/",
        {"workspace": "platform", "q": "net", "page": "1", "page_size": "100"},
        None,
    ),
    (
        "create_project",
        {"name": "Networking", "workspace": "platform"},
        "POST",
        "projects/",
        {},
        {"name": "Networking", "workspace": "platform", "description": ""},
    ),
    (
        "update_project",
        {"project_id": PROJECT, "description": ""},
        "PATCH",
        f"projects/{PROJECT}/",
        {},
        {"description": ""},
    ),
    ("delete_project", {"project_id": PROJECT}, "DELETE", f"projects/{PROJECT}/", {}, None),
    (
        "list_stacks",
        {"project": "none"},
        "GET",
        "stacks/",
        {"project": "none", "page": "1", "page_size": "25"},
        None,
    ),
    (
        "update_stack",
        {"stack_id": STACK, "project_id": PROJECT},
        "PATCH",
        f"stacks/{STACK}/",
        {},
        {"project": PROJECT},
    ),
    (
        "update_stack",
        {"stack_id": STACK, "remove_from_project": True},
        "PATCH",
        f"stacks/{STACK}/",
        {},
        {"project": None},
    ),
]


@pytest.mark.parametrize(("tool", "arguments", "method", "path", "query", "body"), CASES)
async def test_tool_calls_endpoint(server, bentra, tool, arguments, method, path, query, body):
    bentra.body = {"id": PROJECT}
    result = await server.call_tool(tool, arguments)
    assert not result.is_error, result
    assert (bentra.last.method, bentra.last.url.path) == (method, API + path)
    assert dict(bentra.last.url.params) == query
    if body is not None:
        assert bentra.last_json() == body


async def test_create_stack_in_a_project(server, bentra):
    bentra.body = {"id": STACK}
    arguments = {
        "workspace": "platform",
        "name": "n",
        "connector_id": CONNECTOR,
        "repository": "https://git.example.test/acme/infra",
        "ref": "main",
        "engine": "opentofu",
        "engine_version": "1.8.5",
        "project_id": PROJECT,
    }
    await server.call_tool("create_stack", arguments)
    assert bentra.last_json()["project"] == PROJECT


async def test_bad_input_never_reaches_bentra(server, bentra):
    for tool, arguments, message in (
        ("update_project", {"project_id": PROJECT}, "at least one"),
        ("delete_project", {"project_id": "../stacks"}, "must be a UUID"),
        ("list_stacks", {"project": "../x"}, "must be a UUID"),
        ("update_stack", {"stack_id": STACK, "project_id": "x"}, "must be a UUID"),
    ):
        with pytest.raises(ToolError, match=message):
            await server.call_tool(tool, arguments)
    assert bentra.calls == []


async def test_project_tools_are_in_the_stacks_toolset(config, client):
    server = build_server(replace(config, toolsets=("stacks",)), client)
    tools = {t.name: t for t in await server.list_tools()}
    assert tools["delete_project"].annotations.destructive_hint is True
    assert "kept" in tools["delete_project"].description
    assert tools["list_projects"].annotations.read_only_hint is True
