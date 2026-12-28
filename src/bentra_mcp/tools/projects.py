"""Projects: the groups a workspace's stacks are organized in, and who has a role on them. A
project role counts on every stack of the project. Bentra decides who may give which role (nobody
gives, changes or revokes one above their own); a stack is moved with update_stack."""

from typing import Annotated, Any, Literal

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, Field

from ..client import BentraClient
from . import Org, ToolSpec, destructive, read, uid, write

ProjectId = Annotated[str, Field(description="Project UUID (list_projects).")]
Page = Annotated[int, Field(ge=1)]
PageSize = Annotated[int, Field(ge=1, le=100)]
GrantId = Annotated[str, Field(description="The grant's `id` (list_project_grants).")]
PrincipalType = Literal["user", "group"]
PrincipalId = Annotated[
    str,
    Field(
        description="A user's `user_id` (list_workspace_members), as text, or a group's `id` "
        "(list_groups)."
    ),
]
ProjectRole = Annotated[
    Literal["admin", "maintain", "write", "read"],
    Field(
        description="read: see the project's stacks, runs, state metadata and non-sensitive "
        "outputs, never raw state (403). write: also run operations, approve plans, set "
        "variables, and download or roll back raw state (in Bentra; no tool here does). "
        "maintain: also create, configure and archive stacks, and manage access up to maintain. "
        "admin: everything, including the admin role, attaching collections, moving stacks and "
        "changing or deleting the project."
    ),
]


class ProjectGrant(BaseModel):
    principal_type: PrincipalType
    principal_id: PrincipalId
    role: ProjectRole


def _grant_body(principal_type: str, principal_id: str, role: str) -> dict[str, str]:
    if principal_type == "group":
        principal_id = uid(principal_id, "principal_id of a group")
    return {"principal_type": principal_type, "principal_id": principal_id, "role": role}


def build(client: BentraClient) -> list[ToolSpec]:
    def project(project_id: str) -> str:
        return f"projects/{uid(project_id, 'project_id')}/"

    def grant(project_id: str, grant_id: str) -> str:
        return f"{project(project_id)}grants/{uid(grant_id, 'grant_id')}/"

    async def list_projects(
        workspace: Annotated[str | None, Field(description="Only this workspace (slug).")] = None,
        query: Annotated[str, Field(description="Search the name.")] = "",
        page: Page = 1,
        page_size: PageSize = 100,
        org: Org = None,
    ) -> dict[str, Any]:
        """The projects stacks are grouped in, by name, in the workspaces you are in: `name`,
        `description`, `workspace` and `stack_count` (archived stacks not counted). A
        project's stacks: list_stacks with `project`."""
        return await client.get(
            org,
            "projects/",
            workspace=workspace,
            q=query or None,
            page=page,
            page_size=page_size,
        )

    async def create_project(
        name: Annotated[str, Field(min_length=1, max_length=100)],
        workspace: Annotated[str, Field(description="Workspace slug (list_workspaces).")],
        description: Annotated[str, Field(max_length=500)] = "",
        grants: Annotated[
            list[ProjectGrant] | None,
            Field(
                max_length=50,
                description="Roles the project starts with, each user or group once "
                "(workspace Owners only). One that can't be given creates nothing.",
            ),
        ] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Create a project to group stacks in. Names are unique in the workspace, whatever
        their letter case. Workspace Owners and organization admins only. Confirm any `grants`
        with the user first."""
        body: dict[str, Any] = {
            "name": name,
            "workspace": workspace,
            "description": description,
        }
        if grants:
            body["grants"] = [_grant_body(g.principal_type, g.principal_id, g.role) for g in grants]
        return await client.post(org, "projects/", body)

    async def update_project(
        project_id: ProjectId,
        name: Annotated[str | None, Field(min_length=1, max_length=100)] = None,
        description: Annotated[str | None, Field(max_length=500)] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Rename a project or change its description. Its admins, workspace Owners and
        organization admins only."""
        body = {
            k: v for k, v in {"name": name, "description": description}.items() if v is not None
        }
        if not body:
            raise ToolError("Pass at least one of name or description.")
        return await client.patch(org, project(project_id), body)

    async def delete_project(project_id: ProjectId, org: Org = None) -> dict[str, Any]:
        """Delete a project. Its stacks are kept, without a project; their state, runs,
        variables and resources don't change. The roles given on it go with it. Its admins,
        workspace Owners and organization admins only. Confirm with the user first."""
        return await client.delete(org, project(project_id))

    async def list_project_grants(
        project_id: ProjectId, page: Page = 1, page_size: PageSize = 100, org: Org = None
    ) -> dict[str, Any]:
        """Who has a role on a project, oldest first: each grant's `id`, `role`,
        `principal_type`, `principal_id`, `name` and, for a user, `email`. Workspace Owners are
        admins without a grant. For the project's admins and maintainers and the workspace's
        Owners only."""
        return await client.get(
            org, project(project_id) + "grants/", page=page, page_size=page_size
        )

    async def grant_project_role(
        project_id: ProjectId,
        principal_type: PrincipalType,
        principal_id: PrincipalId,
        role: ProjectRole,
        org: Org = None,
    ) -> dict[str, Any]:
        """Give a user or group a role on a project, which counts on all its stacks while they
        are in its workspace. Workspace Owners and the project's admins give any role, its
        maintainers up to maintain (above: 403 `role_above_own`). Someone who already has one
        is a 409: change it with update_project_role. Confirm with the user first."""
        return await client.post(
            org,
            project(project_id) + "grants/",
            _grant_body(principal_type, principal_id, role),
        )

    async def update_project_role(
        project_id: ProjectId, grant_id: GrantId, role: ProjectRole, org: Org = None
    ) -> dict[str, Any]:
        """Change the role of a project grant; who it is for never changes. Maintainers can't
        give admin or change an admin's grant (403 `role_above_own`). Confirm with the user
        first."""
        return await client.patch(org, grant(project_id, grant_id), {"role": role})

    async def revoke_project_role(
        project_id: ProjectId, grant_id: GrantId, org: Org = None
    ) -> dict[str, Any]:
        """Take a role on a project away, and with it the access it gave to the project's
        stacks. Roles on a single stack stay. Maintainers can't revoke an admin's grant (403
        `role_above_own`). Confirm with the user first."""
        return await client.delete(org, grant(project_id, grant_id))

    return [
        read(list_projects),
        write(create_project),
        write(update_project, idempotent=True),
        destructive(delete_project, idempotent=True),
        read(list_project_grants),
        write(grant_project_role),
        write(update_project_role, idempotent=True),
        destructive(revoke_project_role, idempotent=True),
    ]
