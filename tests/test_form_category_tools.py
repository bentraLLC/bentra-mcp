"""Form category tools call form-categories/ and validate ids before they reach a URL."""

import pytest
from mcp.server.mcpserver.exceptions import ToolError

pytestmark = pytest.mark.anyio

API = "/orgs/acme/api/v1/"
CAT = "6f1c2b9e-4d1a-4a8f-9a59-0c1f3c2d4e5f"


async def test_list_form_categories(server, bentra):
    bentra.body = {"results": []}
    result = await server.call_tool("list_form_categories", {})
    assert not result.is_error, result
    assert bentra.last.method == "GET"
    assert bentra.last.url.path == API + "form-categories/"


async def test_create_form_category(server, bentra):
    bentra.body = {"id": CAT, "name": "Cloud", "icon": "cloud"}
    await server.call_tool("create_form_category", {"name": "Cloud", "icon": "cloud"})
    assert bentra.last.method == "POST"
    assert bentra.last.url.path == API + "form-categories/"
    assert bentra.last_json() == {"name": "Cloud", "icon": "cloud"}


async def test_update_form_category_sends_only_what_changes(server, bentra):
    bentra.body = {"id": CAT}
    await server.call_tool("update_form_category", {"category_id": CAT, "icon": "server"})
    assert bentra.last.method == "PATCH"
    assert bentra.last.url.path == f"{API}form-categories/{CAT}/"
    assert bentra.last_json() == {"icon": "server"}
    with pytest.raises(ToolError):
        await server.call_tool("update_form_category", {"category_id": CAT})


async def test_reorder_and_delete(server, bentra):
    bentra.body = {"results": []}
    await server.call_tool("reorder_form_categories", {"category_ids": [CAT]})
    assert bentra.last.url.path == API + "form-categories/reorder/"
    assert bentra.last_json() == {"ids": [CAT]}
    bentra.body = {"deleted": True, "forms_affected": 2}
    await server.call_tool("delete_form_category", {"category_id": CAT})
    assert bentra.last.method == "DELETE"
    assert bentra.last.url.path == f"{API}form-categories/{CAT}/"


async def test_bad_ids_never_reach_the_url(server, bentra):
    with pytest.raises(ToolError):
        await server.call_tool("delete_form_category", {"category_id": "../members"})


async def test_update_workflow_settings_sends_categories(server, bentra):
    wf = "0b8f7d3c-1a2b-4c5d-8e9f-a0b1c2d3e4f5"
    bentra.body = {"success": True, "settings": {}}
    await server.call_tool("update_workflow_settings", {"workflow_id": wf, "categories": [CAT]})
    assert bentra.last.url.path == f"{API}workflows/{wf}/settings/"
    assert bentra.last_json() == {"categories": [CAT]}
