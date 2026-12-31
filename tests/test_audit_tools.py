"""list_audit_events calls GET audit/ with only the filters given."""

import pytest
from mcp.server.mcpserver.exceptions import ToolError

pytestmark = pytest.mark.anyio

API = "/orgs/acme/api/v1/"


async def test_list_audit_events_passes_filters(server, bentra):
    bentra.body = {"results": [], "next_cursor": None}
    result = await server.call_tool(
        "list_audit_events", {"action": "member.removed", "since": "2026-11-01", "cursor": "abc"}
    )
    assert not result.is_error, result
    assert bentra.last.url.path == API + "audit/"
    assert dict(bentra.last.url.params) == {
        "action": "member.removed",
        "since": "2026-11-01",
        "cursor": "abc",
        "page_size": "50",
    }


async def test_list_audit_events_of_a_workflow_identity(server, bentra):
    bentra.body = {"results": [], "next_cursor": None}
    identity = "11111111-1111-4111-8111-111111111111"
    await server.call_tool("list_audit_events", {"identity": identity})
    assert dict(bentra.last.url.params) == {"identity": identity, "page_size": "50"}
    with pytest.raises(ToolError):
        await server.call_tool("list_audit_events", {"identity": "workflow/provision"})


async def test_list_audit_events_without_the_plan(server, bentra):
    bentra.status = 402
    bentra.body = {
        "error": "Audit logs is available on the Enterprise plan.",
        "code": "plan_required",
    }
    with pytest.raises(ToolError):
        await server.call_tool("list_audit_events", {})


async def test_list_audit_events_of_service_principals(server, bentra):
    bentra.body = {"results": [], "next_cursor": None}
    await server.call_tool("list_audit_events", {"actor_type": "service"})
    assert dict(bentra.last.url.params) == {"actor_type": "service", "page_size": "50"}
