"""Who approves a request workflow's submissions, who has which role on a workflow, and which
workspaces see its form. Users are named by username or email; groups by name."""

from typing import Annotated, Any, Literal

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, Field

from ..client import BentraClient
from . import Org, ToolSpec, destructive, read, uid, write
from .workflows import WorkflowId

User = Annotated[str | None, Field(description="Username or email of an organization member.")]
Group = Annotated[str | None, Field(description="Group name (or id).")]
Role = Annotated[
    Literal["editor", "admin"],
    Field(description="Workflow role: editor (everything but assigning roles) or admin."),
]
PermissionId = Annotated[
    str,
    Field(
        description="`id` of a user assignment, or `id` of a group in `groups`, from "
        "list_workflow_permissions."
    ),
]


NotificationEventKey = Literal[
    "request_submitted",
    "request_approved",
    "request_rejected",
    "request_cancelled",
    "run_started",
    "run_completed",
    "run_failed",
    "run_cancelled",
    "run_approval_needed",
]


class NotificationEventUpdate(BaseModel):
    key: NotificationEventKey
    enabled: bool
    requestor: bool = Field(
        description="Email whoever submitted the request (request workflows) or started the "
        "run by hand or through the API (job workflows)."
    )
    approvers: bool = Field(
        default=False,
        description="Email the request's approvers (request workflows, and run_approval_needed "
        "on any workflow).",
    )
    workflow_admins: bool = Field(
        default=False, description="Email everyone with the Admin role on the workflow."
    )
    users: list[str] = Field(default=[], description="Usernames or emails of org members.")
    groups: list[str] = Field(default=[], description="Group names or ids.")
    emails: list[str] = Field(default=[], description="Email addresses.")

    def to_body(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "enabled": self.enabled,
            "rules": {
                "requestor": self.requestor,
                "approvers": self.approvers,
                "workflow_admins": self.workflow_admins,
            },
            "recipients": {"users": self.users, "groups": self.groups, "emails": self.emails},
        }


def _one_of(user: str | None, group: str | None) -> dict[str, str]:
    if bool(user) == bool(group):
        raise ToolError("Pass exactly one of user or group.")
    return {"user": user} if user else {"group": group}


def build(client: BentraClient) -> list[ToolSpec]:
    def path(workflow_id: str, suffix: str) -> str:
        return f"workflows/{uid(workflow_id, 'workflow_id')}/{suffix}"

    async def list_approvers(workflow_id: WorkflowId, org: Org = None) -> dict[str, Any]:
        """Designated approvers of a request workflow: users, groups, and group members.
        How many approvals a request needs is `required_approvals` in the settings. Workflow
        Admins, the workspace's Admins and org admins can also approve; they aren't listed."""
        return await client.get(org, path(workflow_id, "approvers/"))

    async def add_approver(
        workflow_id: WorkflowId,
        user: User = None,
        group: Group = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Make a user or a group a designated approver. Users must be in the workflow's
        workspace (or be portal requestors); groups must have access to it. A group stays
        live: whoever is in it can approve. To require approval at all, also set
        require_approvers (and required_approvals) with update_workflow_settings."""
        return await client.post(org, path(workflow_id, "approvers/"), _one_of(user, group))

    async def remove_approver(
        workflow_id: WorkflowId,
        approver_id: Annotated[str, Field(description="`id` from list_approvers (user or group).")],
        org: Org = None,
    ) -> dict[str, Any]:
        """Stop a user or group from being a designated approver. That makes approval easier, so
        with the token an AI agent signs in with it is refused (403 `skip_approval_required`):
        a person does it in Bentra, don't retry."""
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
        """Give a user or group a role on the workflow (editor: everything except assigning
        roles; admin: everything). Everyone in the workspace can already view and submit, so
        there is no view role. The user or group must be in the workflow's workspace. A
        group has one role on a workflow: granting it another one changes it (`changed` in
        the reply). A user can hold both roles."""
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
        org: Org = None,
    ) -> dict[str, Any]:
        """Share the form with another workspace: its members can submit it and see its runs,
        but only the workflow's own workspace can edit it. Takes effect while form_visibility
        is `selected_workspaces` (set it with update_workflow_settings)."""
        return await client.post(
            org, path(workflow_id, "form-visibility/"), {"workspace": workspace}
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

    async def get_workflow_notifications(
        workflow_id: WorkflowId, org: Org = None
    ) -> dict[str, Any]:
        """Each notification event of a workflow (request_submitted, request_approved,
        request_rejected, request_cancelled for request workflows; run_started, run_completed,
        run_failed, run_cancelled, run_approval_needed for all): whether it is enabled,
        `rules` (which of the requestor, the approvers and the workflow's Admins get it, each
        on or off; Bentra works out who they are when it sends) and its additional
        recipients (users, groups: every member, email addresses)."""
        return await client.get(org, path(workflow_id, "notifications/"))

    async def update_workflow_notifications(
        workflow_id: WorkflowId,
        events: Annotated[
            list[NotificationEventUpdate],
            Field(description="The events to change; events you leave out stay as they are."),
        ],
        org: Org = None,
    ) -> dict[str, Any]:
        """Change notification events. Each event you pass is replaced whole: its additional
        recipients become exactly the users, groups and emails given, so call
        get_workflow_notifications first and pass the existing ones to keep them. All or
        nothing. Outside addresses: members' and the org's verified domains on every plan,
        any address on Business and up."""
        body = {"events": [event.to_body() for event in events]}
        return await client.put(org, path(workflow_id, "notifications/"), body)

    return [
        read(get_workflow_notifications),
        destructive(update_workflow_notifications, idempotent=True),
        read(list_approvers),
        write(add_approver),
        destructive(remove_approver, idempotent=True),
        read(list_workflow_permissions),
        write(grant_workflow_role),
        write(change_workflow_role, idempotent=True),
        destructive(revoke_workflow_role, idempotent=True),
        read(get_form_visibility),
        write(share_form_with_workspace),
        destructive(unshare_form_with_workspace, idempotent=True),
    ]
