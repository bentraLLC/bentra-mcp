"""Workflow notification recipient tools call the right Bentra endpoints."""

import json

import pytest
from mcp.server.mcpserver.exceptions import ToolError

pytestmark = pytest.mark.anyio

WF = "11111111-1111-1111-1111-111111111111"
API = "/orgs/acme/api/v1/"


async def test_list_add_remove(server, bentra):
    await server.call_tool("list_notification_recipients", {"workflow_id": WF})
    await server.call_tool(
        "add_notification_recipient",
        {"workflow_id": WF, "event": "failed", "email": "ops@example.com"},
    )
    await server.call_tool(
        "add_notification_recipient", {"workflow_id": WF, "event": "approved", "user": "alice"}
    )
    await server.call_tool(
        "remove_notification_recipient", {"workflow_id": WF, "recipient_id": "7"}
    )
    calls = [(c.method, c.url.path, json.loads(c.content or b"null")) for c in bentra.calls]
    assert calls == [
        ("GET", f"{API}workflows/{WF}/notifications/", None),
        (
            "POST",
            f"{API}workflows/{WF}/notifications/",
            {"event": "failed", "email": "ops@example.com"},
        ),
        ("POST", f"{API}workflows/{WF}/notifications/", {"event": "approved", "user": "alice"}),
        ("DELETE", f"{API}workflows/{WF}/notifications/7/", None),
    ]


async def test_add_takes_exactly_one_of_user_or_email(server, bentra):
    for args in ({}, {"user": "a", "email": "b@c.d"}):
        with pytest.raises(ToolError, match="exactly one"):
            await server.call_tool(
                "add_notification_recipient", {"workflow_id": WF, "event": "failed", **args}
            )
    assert bentra.calls == []


async def test_remove_needs_a_numeric_id(server, bentra):
    with pytest.raises(ToolError, match="numeric"):
        await server.call_tool(
            "remove_notification_recipient", {"workflow_id": WF, "recipient_id": "x"}
        )
    assert bentra.calls == []
