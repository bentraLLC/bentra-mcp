"""Custom form icon tools: the org library (form-icons/) and a workflow's own icons
(workflows/<id>/form-icons/); ids are validated and images checked before reaching Bentra."""

import base64

import pytest
from mcp.server.mcpserver.exceptions import ToolError

pytestmark = pytest.mark.anyio

API = "/orgs/acme/api/v1/"
WF = "0b8f7d3c-1a2b-4c5d-8e9f-a0b1c2d3e4f5"
ICON = "6f1c2b9e-4d1a-4a8f-9a59-0c1f3c2d4e5f"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16


def png64(data: bytes = PNG) -> str:
    return base64.b64encode(data).decode()


async def test_list_library_or_a_workflows_icons(server, bentra):
    bentra.body = {"results": [], "limit": 100}
    await server.call_tool("list_form_icons", {})
    assert (bentra.last.method, bentra.last.url.path) == ("GET", API + "form-icons/")
    await server.call_tool("list_form_icons", {"workflow_id": WF})
    assert bentra.last.url.path == f"{API}workflows/{WF}/form-icons/"


async def test_upload_to_the_library(server, bentra):
    bentra.body = {"id": ICON, "name": "Team", "scope": "org", "url": "/x"}
    result = await server.call_tool(
        "upload_form_icon", {"name": "Team", "image_base64": png64(), "image_format": "png"}
    )
    assert not result.is_error, result
    request = bentra.last
    assert (request.method, request.url.path) == ("POST", API + "form-icons/")
    assert request.headers["content-type"].startswith("multipart/form-data")
    assert PNG in request.content
    assert b'name="name"' in request.content and b"Team" in request.content


async def test_upload_for_one_workflow(server, bentra):
    bentra.body = {"id": ICON, "name": "Own", "scope": "workflow", "url": "/x"}
    await server.call_tool(
        "upload_form_icon",
        {"name": "Own", "image_base64": png64(), "image_format": "webp", "workflow_id": WF},
    )
    assert (bentra.last.method, bentra.last.url.path) == (
        "POST",
        f"{API}workflows/{WF}/form-icons/",
    )
    assert b"image/webp" in bentra.last.content


async def test_upload_validates_before_calling_bentra(server, bentra):
    too_big = png64(b"x" * (128 * 1024 + 1))
    for image in ("not base64!", too_big, ""):
        with pytest.raises(ToolError):
            await server.call_tool(
                "upload_form_icon", {"name": "X", "image_base64": image, "image_format": "png"}
            )
    with pytest.raises(ToolError):
        await server.call_tool(
            "upload_form_icon",
            {"name": "X", "image_base64": png64(), "image_format": "png", "workflow_id": "../x"},
        )
    assert bentra.calls == []


async def test_delete_routes_by_scope(server, bentra):
    bentra.body = {"deleted": ICON, "forms_reverted": 2}
    await server.call_tool("delete_form_icon", {"icon_id": ICON})
    assert (bentra.last.method, bentra.last.url.path) == ("DELETE", f"{API}form-icons/{ICON}/")
    await server.call_tool("delete_form_icon", {"icon_id": ICON, "workflow_id": WF})
    assert bentra.last.url.path == f"{API}workflows/{WF}/form-icons/{ICON}/"
    with pytest.raises(ToolError):
        await server.call_tool("delete_form_icon", {"icon_id": "../members"})


async def test_update_workflow_settings_sends_custom_icon(server, bentra):
    bentra.body = {"success": True, "settings": {}}
    await server.call_tool("update_workflow_settings", {"workflow_id": WF, "custom_icon": ICON})
    assert bentra.last_json() == {"custom_icon": ICON}
    await server.call_tool(
        "update_workflow_settings", {"workflow_id": WF, "clear_custom_icon": True}
    )
    assert bentra.last_json() == {"custom_icon": None}
    with pytest.raises(ToolError):
        await server.call_tool(
            "update_workflow_settings", {"workflow_id": WF, "custom_icon": "x/y"}
        )
