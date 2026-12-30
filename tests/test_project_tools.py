"""Project tools call the right endpoints, project roles included; stacks are listed by project
and moved."""

from dataclasses import replace

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from bentra_mcp.server import build_server

pytestmark = pytest.mark.anyio

API = "/orgs/acme/api/v1/"
PROJECT = "5c0e6a8e-1b2c-4d3e-8f90-a1b2c3d4e5f6"
STACK = "7a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d"
CONNECTOR = "0b8f7d3c-1a2b-4c5d-8e9f-a0b1c2d3e4f5"
GROUP = "3d2c1b0a-9f8e-4d7c-8b6a-5f4e3d2c1b0a"
GRANT = "9e8d7c6b-5a4f-4e3d-8c2b-1a0f9e8d7c6b"
USER_GRANT = {"principal_type": "user", "principal_id": "42", "role": "admin"}
GROUP_GRANT = {"principal_type": "group", "principal_id": GROUP, "role": "read"}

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
    (
        "create_project",
        {"name": "Net", "workspace": "platform", "grants": [USER_GRANT, GROUP_GRANT]},
        "POST",
        "projects/",
        {},
        {
            "name": "Net",
            "workspace": "platform",
            "description": "",
            "grants": [USER_GRANT, GROUP_GRANT],
        },
    ),
    (
        "list_project_grants",
        {"project_id": PROJECT},
        "GET",
        f"projects/{PROJECT}/grants/",
        {"page": "1", "page_size": "100"},
        None,
    ),
    # Admin is sent like any role: whether the caller may give it is Bentra's to decide.
    (
        "grant_project_role",
        {"project_id": PROJECT, **USER_GRANT},
        "POST",
        f"projects/{PROJECT}/grants/",
        {},
        USER_GRANT,
    ),
    (
        "grant_project_role",
        {"project_id": PROJECT, **GROUP_GRANT},
        "POST",
        f"projects/{PROJECT}/grants/",
        {},
        GROUP_GRANT,
    ),
    (
        "update_project_role",
        {"project_id": PROJECT, "grant_id": GRANT, "role": "maintain"},
        "PATCH",
        f"projects/{PROJECT}/grants/{GRANT}/",
        {},
        {"role": "maintain"},
    ),
    (
        "revoke_project_role",
        {"project_id": PROJECT, "grant_id": GRANT},
        "DELETE",
        f"projects/{PROJECT}/grants/{GRANT}/",
        {},
        None,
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
    assert "identity_providers" not in bentra.last_json()
    await server.call_tool("create_stack", {**arguments, "identity_provider_ids": [CONNECTOR]})
    assert bentra.last_json()["identity_providers"] == [CONNECTOR]
    sent = len(bentra.calls)
    with pytest.raises(ToolError, match="must be a UUID"):
        await server.call_tool("create_stack", {**arguments, "identity_provider_ids": ["../x"]})
    assert len(bentra.calls) == sent


async def test_bad_input_never_reaches_bentra(server, bentra):
    for tool, arguments, message in (
        ("update_project", {"project_id": PROJECT}, "at least one"),
        ("delete_project", {"project_id": "../stacks"}, "must be a UUID"),
        ("list_stacks", {"project": "../x"}, "must be a UUID"),
        ("update_stack", {"stack_id": STACK, "project_id": "x"}, "must be a UUID"),
        ("list_project_grants", {"project_id": "../stacks"}, "must be a UUID"),
        (
            "grant_project_role",
            {"project_id": PROJECT, **GROUP_GRANT, "principal_id": "Platform team"},
            "must be a UUID",
        ),
        (
            "create_project",
            {"name": "n", "workspace": "w", "grants": [{**GROUP_GRANT, "principal_id": "x"}]},
            "must be a UUID",
        ),
        (
            "update_project_role",
            {"project_id": PROJECT, "grant_id": "../../x", "role": "read"},
            "must be a UUID",
        ),
        ("revoke_project_role", {"project_id": PROJECT, "grant_id": "x"}, "must be a UUID"),
        ("grant_project_role", {"project_id": PROJECT, **USER_GRANT, "role": "owner"}, "role"),
        (
            "grant_project_role",
            {"project_id": PROJECT, **USER_GRANT, "principal_type": "team"},
            "principal_type",
        ),
        (
            "update_project_role",
            {"project_id": PROJECT, "grant_id": GRANT, "role": "editor"},
            "role",
        ),
        (
            "create_project",
            {"name": "n", "workspace": "w", "grants": [USER_GRANT] * 51},
            "at most 50",
        ),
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


CHANGES = [
    ("grant_project_role", {"project_id": PROJECT, **USER_GRANT}),
    ("update_project_role", {"project_id": PROJECT, "grant_id": GRANT, "role": "read"}),
    ("revoke_project_role", {"project_id": PROJECT, "grant_id": GRANT}),
]


@pytest.mark.parametrize(("tool", "arguments"), CHANGES)
async def test_a_role_above_the_callers_own_is_explained(server, bentra, tool, arguments):
    message = "Only the project's admins can give, change or revoke the Admin role."
    bentra.status = 403
    bentra.body = {"error": message, "code": "role_above_own", "fields": {"role": [message]}}
    with pytest.raises(ToolError) as excinfo:
        await server.call_tool(tool, arguments)
    assert "role_above_own" in str(excinfo.value) and message in str(excinfo.value)
    assert "scope" not in str(excinfo.value)
    assert len(bentra.calls) == 1


async def test_granting_twice_says_to_change_the_grant(server, bentra):
    bentra.status = 409
    bentra.body = {
        "error": "They already have a role on this project. Change it instead.",
        "code": "already_granted",
    }
    with pytest.raises(ToolError, match="already have a role.*Change it instead"):
        await server.call_tool("grant_project_role", {"project_id": PROJECT, **USER_GRANT})


async def test_project_role_tools_describe_themselves(server):
    tools = {t.name: t for t in await server.list_tools()}
    assert tools["list_project_grants"].annotations.read_only_hint is True
    assert tools["revoke_project_role"].annotations.destructive_hint is True
    assert tools["update_project_role"].annotations.idempotent_hint is True
    assert "update_project_role" in tools["grant_project_role"].description
    for name in ("create_project", "grant_project_role", "update_project_role"):
        schema = str(tools[name].input_schema)
        for role in ("read:", "write:", "maintain:", "admin:"):
            assert role in schema, (name, role)
        assert "never raw state" in schema
