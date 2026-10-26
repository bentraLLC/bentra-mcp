"""Who approves a request workflow's submissions, who has which role on a workflow, and which
workspaces see its form. Users are named by username or email; groups by name."""

from typing import Annotated, Any, Literal

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ..client import BentraClient
from . import Org, ToolSpec, destructive, read, uid, write
from .workflows import WorkflowId

User = Annotated[str | None, Field(description="Username or email of an organization member.")]
Group = Annotated[str | None, Field(description="Group name (or id).")]
Role = Annotated[str, Field(description="Workflow role, e.g. reader, writer or admin.")]
PermissionId = Annotated[
    str,
    Field(
        description="`id` of a user assignment, or `id` of a group in `groups`, from "
        "list_workflow_permissions."
    ),
]


def _one_of(user: str | None, group: str | None) -> dict[str, str]:
    if bool(user) == bool(group):
        raise ToolError("Pass exactly one of user or group.")
    return {"user": user} if user else {"group": group}


def build(client: BentraClient) -> list[ToolSpec]:
    def path(workflow_id: str, suffix: str) -> str:
        return f"workflows/{uid(workflow_id, 'workflow_id')}/{suffix}"

    async def list_approvers(workflow_id: WorkflowId, org: Org = None) -> dict[str, Any]:
        """Designated approvers of a request workflow: users, groups, and group members.
        How many approvals a request needs is `required_approvals` in the settings."""
        return await client.get(org, path(workflow_id, "approvers/"))

    async def add_approver(
        workflow_id: WorkflowId,
        user: User = None,
        group: Group = None,
        is_required: Annotated[
            bool, Field(description="Whether this approver's approval is required.")
        ] = True,
        org: Org = None,
    ) -> dict[str, Any]:
        """Make a user or a group a designated approver. A group stays live: whoever is in it
        when a request is submitted can approve. To require approval at all, also set
        require_approvers (and required_approvals) with update_workflow_settings."""
        body = {**_one_of(user, group), "is_required": is_required}
        return await client.post(org, path(workflow_id, "approvers/"), body)

    async def update_approver(
        workflow_id: WorkflowId,
        approver_id: Annotated[str, Field(description="`id` from list_approvers (user or group).")],
        is_required: bool,
        org: Org = None,
    ) -> dict[str, Any]:
        """Change whether an approver's approval is required."""
        return await client.patch(
            org,
            path(workflow_id, f"approvers/{uid(approver_id, 'approver_id')}/"),
            {"is_required": is_required},
        )

    async def remove_approver(
        workflow_id: WorkflowId,
        approver_id: Annotated[str, Field(description="`id` from list_approvers (user or group).")],
        org: Org = None,
    ) -> dict[str, Any]:
        """Stop a user or group from being a designated approver."""
        return await client.delete(
            org, path(workflow_id, f"approvers/{uid(approver_id, 'approver_id')}/")
        )

    async def list_workflow_permissions(workflow_id: WorkflowId, org: Org = None) -> dict[str, Any]:
        """Who has which role on the workflow (directly or through a group), and the roles
        that exist. Needs permission to manage the workflow's access."""
        return await client.get(org, path(workflow_id, "permissions/"))

    async def grant_workflow_role(
        workflow_id: WorkflowId,
        role: Role,
        user: User = None,
        group: Group = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Give a user or group a role on the workflow (reader: view; writer: edit and run;
        admin: everything, including access)."""
        body = {**_one_of(user, group), "role": role}
        return await client.post(org, path(workflow_id, "permissions/"), body)

    async def change_workflow_role(
        workflow_id: WorkflowId,
        permission_id: PermissionId,
        role: Role,
        org: Org = None,
    ) -> dict[str, Any]:
        """Change the role of a user assignment or a group grant."""
        return await client.patch(
            org,
            path(workflow_id, f"permissions/{uid(permission_id, 'permission_id')}/"),
            {"role": role},
        )

    async def revoke_workflow_role(
        workflow_id: WorkflowId,
        permission_id: PermissionId,
        org: Org = None,
    ) -> dict[str, Any]:
        """Remove a user's role assignment or a group's grant on the workflow."""
        return await client.delete(
            org, path(workflow_id, f"permissions/{uid(permission_id, 'permission_id')}/")
        )

    async def get_form_visibility(workflow_id: WorkflowId, org: Org = None) -> dict[str, Any]:
        """Which workspaces see a request workflow's form: `form_visibility` and, for
        `selected_workspaces`, the workspaces it is shared with."""
        return await client.get(org, path(workflow_id, "form-visibility/"))

    async def share_form_with_workspace(
        workflow_id: WorkflowId,
        workspace: Annotated[str, Field(description="Workspace slug.")],
        permission: Literal["viewer", "editor"] = "viewer",
        org: Org = None,
    ) -> dict[str, Any]:
        """Share the form with another workspace. Takes effect while form_visibility is
        `selected_workspaces` (set it with update_workflow_settings)."""
        return await client.post(
            org,
            path(workflow_id, "form-visibility/"),
            {"workspace": workspace, "permission": permission},
        )

    async def unshare_form_with_workspace(
        workflow_id: WorkflowId,
        entry_id: Annotated[str, Field(description="`id` from get_form_visibility.")],
        org: Org = None,
    ) -> dict[str, Any]:
        """Stop sharing the form with a workspace."""
        return await client.delete(
            org, path(workflow_id, f"form-visibility/{uid(entry_id, 'entry_id')}/")
        )

    async def list_notification_recipients(
        workflow_id: WorkflowId, org: Org = None
    ) -> dict[str, Any]:
        """Extra people emailed about a workflow's events, besides the defaults (approvers on
        submission; the requester on approval, rejection, completion and failure). Jobs email
        only these."""
        return await client.get(org, path(workflow_id, "notifications/"))

    async def add_notification_recipient(
        workflow_id: WorkflowId,
        event: Annotated[
            Literal["submitted", "approved", "rejected", "completed", "failed"],
            Field(description="Which event they hear about."),
        ],
        user: User = None,
        email: Annotated[
            str | None, Field(description="Any email address, inside or outside the org.")
        ] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Email an org member (user) or any address (email) when the event happens."""
        if bool(user) == bool(email):
            raise ToolError("Pass exactly one of user or email.")
        body = {"event": event, **({"user": user} if user else {"email": email})}
        return await client.post(org, path(workflow_id, "notifications/"), body)

    async def remove_notification_recipient(
        workflow_id: WorkflowId,
        recipient_id: Annotated[str, Field(description="`id` from list_notification_recipients.")],
        org: Org = None,
    ) -> dict[str, Any]:
        """Stop emailing that recipient about that event."""
        if not str(recipient_id).isdigit():
            raise ToolError("recipient_id: use the numeric id from list_notification_recipients.")
        return await client.delete(org, path(workflow_id, f"notifications/{recipient_id}/"))

    return [
        read(list_notification_recipients),
        write(add_notification_recipient),
        destructive(remove_notification_recipient, idempotent=True),
        read(list_approvers),
        write(add_approver),
        write(update_approver, idempotent=True),
        destructive(remove_approver, idempotent=True),
        read(list_workflow_permissions),
        write(grant_workflow_role),
        write(change_workflow_role, idempotent=True),
        destructive(revoke_workflow_role, idempotent=True),
        read(get_form_visibility),
        write(share_form_with_workspace),
        destructive(unshare_form_with_workspace, idempotent=True),
    ]
