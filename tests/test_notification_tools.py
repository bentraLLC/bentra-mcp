"""Workflow notification tools call the right Bentra endpoints."""

import json

import pytest
from mcp.server.mcpserver.exceptions import ToolError

pytestmark = pytest.mark.anyio

WF = "11111111-1111-1111-1111-111111111111"
API = "/orgs/acme/api/v1/"


async def test_get_and_update(server, bentra):
    await server.call_tool("get_workflow_notifications", {"workflow_id": WF})
    await server.call_tool(
        "update_workflow_notifications",
        {
            "workflow_id": WF,
            "events": [
                {"key": "run_failed", "enabled": True, "users": ["alice"],
                 "groups": ["devops"], "emails": ["ops@example.com"]},
                {"key": "request_approved", "enabled": False},
            ],
        },
    )
    calls = [(c.method, c.url.path, json.loads(c.content or b"null")) for c in bentra.calls]
    assert calls == [
        ("GET", f"{API}workflows/{WF}/notifications/", None),
        (
            "PUT",
            f"{API}workflows/{WF}/notifications/",
            {
                "events": [
                    {"key": "run_failed", "enabled": True, "include_workflow_admins": False,
                     "recipients": {"users": ["alice"], "groups": ["devops"],
                                    "emails": ["ops@example.com"]}},
                    {"key": "request_approved", "enabled": False,
                     "include_workflow_admins": False,
                     "recipients": {"users": [], "groups": [], "emails": []}},
                ]
            },
        ),
    ]


async def test_unknown_event_is_refused_before_calling_bentra(server, bentra):
    with pytest.raises(ToolError):
        await server.call_tool(
            "update_workflow_notifications",
            {"workflow_id": WF, "events": [{"key": "failed", "enabled": True}]},
        )
    assert bentra.calls == []
