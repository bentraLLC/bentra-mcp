"""Custom form icons: images a request form shows instead of its built-in icon. The org library
(owners and admins) is offered to every workflow; a workflow's own icons (anyone who can change
its form settings) only to that workflow. Pick one with update_workflow_settings(custom_icon).
Needs the request portal feature (Business and Enterprise)."""

import base64
import binascii
from typing import Annotated, Any, Literal

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ..client import BentraClient
from . import Org, ToolSpec, destructive, read, uid, write

# Bentra's limit per icon (workflows/form_icons.py MAX_ICON_BYTES).
MAX_ICON_BYTES = 128 * 1024
IMAGE_TYPES = {"png": "image/png", "jpeg": "image/jpeg", "jpg": "image/jpeg", "webp": "image/webp"}

WorkflowScope = Annotated[
    str | None,
    Field(
        description="A request workflow's UUID: act on that workflow's own icons. Omit for the "
        "organization's library."
    ),
]
IconId = Annotated[str, Field(description="Icon `id` from list_form_icons.")]


def _path(workflow_id: str | None) -> str:
    if workflow_id is None:
        return "form-icons/"
    return f"workflows/{uid(workflow_id, 'workflow_id')}/form-icons/"


def _decode(image_base64: str) -> bytes:
    try:
        data = base64.b64decode(image_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ToolError("image_base64 isn't valid base64.") from exc
    if not data:
        raise ToolError("The image is empty.")
    if len(data) > MAX_ICON_BYTES:
        raise ToolError(f"An icon must be at most {MAX_ICON_BYTES // 1024} KB.")
    return data


def build(client: BentraClient) -> list[ToolSpec]:
    async def list_form_icons(workflow_id: WorkflowScope = None, org: Org = None) -> dict[str, Any]:
        """Custom form icons with their `url`. Without workflow_id: the org library, each
        with `usage_count` (forms using it). With workflow_id: everything that workflow's form
        can use, library icons (`scope: org`) then its own (`scope: workflow`)."""
        return await client.get(org, _path(workflow_id))

    async def upload_form_icon(
        name: Annotated[str, Field(min_length=1, max_length=60, description="Shown in pickers.")],
        image_base64: Annotated[str, Field(description="The image file's bytes, base64-encoded.")],
        image_format: Literal["png", "jpeg", "jpg", "webp"],
        workflow_id: WorkflowScope = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Upload a form icon: PNG, JPEG or WebP, at most 128 KB and 1024x1024 pixels; SVG
        isn't accepted, square images look best. Without workflow_id it joins the org library
        (100 at most; needs org admin); with it, only that workflow can use it (5 at most).
        Returns the icon's id, name, scope and url; set it with update_workflow_settings."""
        data = _decode(image_base64)
        path = _path(workflow_id)
        return await client.upload(
            org,
            path,
            "file",
            (f"icon.{image_format}", data, IMAGE_TYPES[image_format]),
            method="POST",
            data={"name": name},
        )

    async def delete_form_icon(
        icon_id: IconId, workflow_id: WorkflowScope = None, org: Org = None
    ) -> dict[str, Any]:
        """Delete a custom icon: a library icon (org admins; omit workflow_id) or one of a
        workflow's own (pass its workflow_id). Every form that used it goes back to its built-in
        icon; `forms_reverted` says how many."""
        return await client.delete(org, f"{_path(workflow_id)}{uid(icon_id, 'icon_id')}/")

    return [
        read(list_form_icons),
        write(upload_form_icon),
        destructive(delete_form_icon, idempotent=True),
    ]
