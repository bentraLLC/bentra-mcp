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


async def test_list_audit_events_without_the_plan(server, bentra):
    bentra.status = 402
    bentra.body = {
        "error": "Audit logs is available on the Enterprise plan.",
        "code": "plan_required",
    }
    with pytest.raises(ToolError):
        await server.call_tool("list_audit_events", {})
