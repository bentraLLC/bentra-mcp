"""Which workflows may trigger a workflow: the tools call the right endpoints, page the grants, and
say that an agent can't allow auto-approve."""

import pytest
from mcp.server.mcpserver.exceptions import ToolError

pytestmark = pytest.mark.anyio

API = "/orgs/acme/api/v1/"
WF = "11111111-1111-4111-8111-111111111111"
SOURCE = "22222222-2222-4222-8222-222222222222"
GRANT = "33333333-3333-4333-8333-333333333333"
URL = f"workflows/{WF}/workflow-triggers/"

CASES = [
    # tool, arguments, method, path, query, json body
    ("get_workflow_trigger_settings", {}, "GET", URL, {}, None),
    (
        "update_workflow_trigger_settings",
        {"accepts_workflow_triggers": False},
        "PUT",
        URL,
        {},
        {"accepts_workflow_triggers": False},
    ),
    (
        "update_workflow_trigger_settings",
        {"accepts_workflow_triggers": True, "scope": "organization"},
        "PUT",
        URL,
        {},
        {"accepts_workflow_triggers": True, "scope": "organization"},
    ),
    (
        "list_workflow_trigger_grants",
        {"page": 2, "page_size": 20},
        "GET",
        URL + "grants/",
        {"page": "2", "page_size": "20"},
        None,
    ),
    (
        "grant_workflow_trigger",
        {"source_workflow_ids": [SOURCE]},
        "POST",
        URL + "grants/",
        {},
        {"workflows": [SOURCE]},
    ),
    (
        "update_workflow_trigger_grant",
        {"grant_id": GRANT, "allow_auto_approve": False},
        "PATCH",
        f"{URL}grants/{GRANT}/",
        {},
        {"allow_auto_approve": False},
    ),
    (
        "revoke_workflow_trigger",
        {"grant_id": GRANT},
        "DELETE",
        f"{URL}grants/{GRANT}/",
        {},
        None,
    ),
]


@pytest.mark.parametrize(("tool", "arguments", "method", "path", "query", "body"), CASES)
async def test_tool_calls_endpoint(server, bentra, tool, arguments, method, path, query, body):
    bentra.body = {"success": True}
    result = await server.call_tool(tool, {"workflow_id": WF, **arguments})
    assert not result.is_error, result
    assert bentra.last.method == method
    assert bentra.last.url.path == API + path
    assert dict(bentra.last.url.params) == query
    if body is not None:
        assert bentra.last_json() == body


async def test_bad_input_never_reaches_bentra(server, bentra):
    for tool, arguments in (
        ("update_workflow_trigger_settings", {}),
        ("update_workflow_trigger_settings", {"scope": "everyone"}),
        ("grant_workflow_trigger", {"source_workflow_ids": []}),
        ("grant_workflow_trigger", {"source_workflow_ids": ["../x"]}),
        ("revoke_workflow_trigger", {"grant_id": "../../x"}),
    ):
        with pytest.raises(ToolError):
            await server.call_tool(tool, {"workflow_id": WF, **arguments})
    assert bentra.calls == []


async def test_annotations_and_the_limit_on_agents(server):
    tools = {t.name: t for t in await server.list_tools()}
    assert tools["list_workflow_trigger_grants"].annotations.read_only_hint is True
    assert tools["revoke_workflow_trigger"].annotations.destructive_hint is True
    assert "a person" in tools["update_workflow_trigger_grant"].description
