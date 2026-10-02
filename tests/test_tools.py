"""Each tool calls the right Bentra endpoint with the right body."""

import pytest
from mcp.server.mcpserver.exceptions import ToolError

pytestmark = pytest.mark.anyio

WF = "11111111-1111-1111-1111-111111111111"
COL = "22222222-2222-2222-2222-222222222222"
VAR = "33333333-3333-3333-3333-333333333333"
REQ = "44444444-4444-4444-4444-444444444444"
RUN = "55555555-5555-5555-5555-555555555555"
API = "/orgs/acme/api/v1/"

CASES = [
    # tool, arguments, method, path, query, json body
    ("list_workflows", {}, "GET", "workflows/", {"page": "1", "page_size": "25"}, None),
    ("get_workflow", {"workflow_id": WF}, "GET", f"workflows/{WF}/", {}, None),
    (
        "create_workflow",
        {
            "workspace": "default",
            "name": "Bucket",
            "workflow_type": "request",
            "tags": [{"key": "team", "value": "infra"}],
        },
        "POST",
        "workflows/",
        {},
        {
            "workspace": "default",
            "name": "Bucket",
            "workflow_type": "request",
            "description": "",
            "tags": [{"key": "team", "value": "infra"}],
        },
    ),
    (
        "update_workflow_settings",
        {"workflow_id": WF, "require_approvers": False, "required_approvals": 2},
        "PATCH",
        f"workflows/{WF}/settings/",
        {},
        {"require_approvers": False, "required_approvals": 2},
    ),
    (
        "update_workflow_settings",
        {"workflow_id": WF, "schedule": {"enabled": True, "cron": "0 3 * * *"}},
        "PATCH",
        f"workflows/{WF}/settings/",
        {},
        {"schedule": {"enabled": True, "cron": "0 3 * * *", "timezone": "UTC"}},
    ),
    (
        "set_workflow_status",
        {"workflow_id": WF, "status": "paused"},
        "POST",
        f"workflows/{WF}/status/",
        {},
        {"status": "paused"},
    ),
    ("list_files", {"workflow_id": WF}, "GET", f"workflows/{WF}/files/", {}, None),
    (
        "read_file",
        {"workflow_id": WF, "path": "main.py"},
        "GET",
        f"workflows/{WF}/files/content/",
        {"path": "main.py"},
        None,
    ),
    (
        "create_file",
        {"workflow_id": WF, "path": "main.py", "content": "x"},
        "POST",
        f"workflows/{WF}/files/",
        {},
        {"path": "main.py", "content": "x"},
    ),
    (
        "update_file",
        {"workflow_id": WF, "path": "main.py", "content": "y"},
        "PUT",
        f"workflows/{WF}/files/content/",
        {},
        {"path": "main.py", "content": "y"},
    ),
    (
        "delete_file",
        {"workflow_id": WF, "path": "main.py"},
        "DELETE",
        f"workflows/{WF}/files/content/",
        {"path": "main.py"},
        None,
    ),
    (
        "publish_version",
        {"workflow_id": WF, "label": "v2"},
        "POST",
        f"workflows/{WF}/versions/",
        {},
        {"label": "v2"},
    ),
    (
        "list_variable_collections",
        {"workspace": "default"},
        "GET",
        "variable-collections/",
        {"workspace": "default", "page": "1"},
        None,
    ),
    (
        "create_variable_collection",
        {"workspace": "default", "name": "AWS"},
        "POST",
        "variable-collections/",
        {},
        {"workspace": "default", "name": "AWS", "description": ""},
    ),
    (
        "add_collection_variable",
        {"collection_id": COL, "key": "REGION", "value": "eu-west-1"},
        "POST",
        f"variable-collections/{COL}/variables/",
        {},
        {"key": "REGION", "value": "eu-west-1", "is_secret": False, "treat_as_json": False},
    ),
    (
        "update_collection_variable",
        {"collection_id": COL, "variable_id": VAR, "key": "ZONE"},
        "PATCH",
        f"variable-collections/{COL}/variables/{VAR}/",
        {},
        {"key": "ZONE"},
    ),
    (
        "delete_workflow_variable",
        {"workflow_id": WF, "variable_id": VAR},
        "DELETE",
        f"workflows/{WF}/variables/{VAR}/",
        {},
        None,
    ),
    (
        "attach_collection",
        {"workflow_id": WF, "collection_id": COL},
        "POST",
        f"workflows/{WF}/variable-collections/",
        {},
        {"collection_id": COL},
    ),
    (
        "detach_collection",
        {"workflow_id": WF, "collection_id": COL},
        "DELETE",
        f"workflows/{WF}/variable-collections/{COL}/",
        {},
        None,
    ),
    (
        "submit_request",
        {"workflow_id": WF, "form_data": {"bucket": "logs"}},
        "POST",
        f"workflows/{WF}/submit/",
        {},
        {"form_data": {"bucket": "logs"}, "skip_approval": False},
    ),
    (
        "list_requests",
        {"status": "pending", "workflow_id": WF},
        "GET",
        "requests/",
        {"status": "pending", "workflow": WF, "page": "1"},
        None,
    ),
    ("approve_request", {"request_id": REQ}, "POST", f"requests/{REQ}/approve/", {}, {"notes": ""}),
    (
        "reject_request",
        {"request_id": REQ, "notes": "wrong region"},
        "POST",
        f"requests/{REQ}/reject/",
        {},
        {"notes": "wrong region"},
    ),
    (
        "request_changes",
        {"request_id": REQ, "notes": "use eu"},
        "POST",
        f"requests/{REQ}/request-changes/",
        {},
        {"notes": "use eu"},
    ),
    (
        "trigger_run",
        {"workflow_id": WF},
        "POST",
        f"workflows/{WF}/runs/trigger/",
        {},
        {"runtime_variables": {}},
    ),
    ("list_runs", {"workflow_id": WF}, "GET", f"workflows/{WF}/runs/", {"page": "1"}, None),
    ("list_runs", {}, "GET", "runs/", {"page": "1"}, None),
    ("cancel_run", {"run_id": RUN}, "POST", f"runs/{RUN}/cancel/", {}, {}),
]


@pytest.mark.parametrize(("tool", "arguments", "method", "path", "query", "body"), CASES)
async def test_tool_calls_endpoint(server, bentra, tool, arguments, method, path, query, body):
    bentra.body = {"success": True, "echo": tool}
    result = await server.call_tool(tool, arguments)
    assert not result.is_error, result
    request = bentra.last
    assert request.method == method
    assert request.url.path == API + path
    assert dict(request.url.params) == query
    if body is not None:
        assert bentra.last_json() == body


async def test_rejects_non_uuid_ids_before_calling_bentra(server, bentra):
    with pytest.raises(ToolError, match="workflow_id must be a UUID"):
        await server.call_tool("get_workflow", {"workflow_id": "../../settings"})
    assert bentra.calls == []


async def test_reject_requires_notes(server, bentra):
    with pytest.raises(ToolError):
        await server.call_tool("reject_request", {"request_id": REQ, "notes": ""})
    assert bentra.calls == []


async def test_bentra_errors_surface_as_tool_errors(server, bentra):
    bentra.status, bentra.body = 403, {"error": "Permission denied."}
    with pytest.raises(ToolError, match="Permission denied"):
        await server.call_tool("delete_file", {"workflow_id": WF, "path": "main.py"})
