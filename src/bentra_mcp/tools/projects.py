"""Projects: the groups a workspace's stacks are organized in. They give no access and change
nothing about how a stack runs; a stack is moved with update_stack."""

from typing import Annotated, Any

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ..client import BentraClient
from . import Org, ToolSpec, destructive, read, uid, write

ProjectId = Annotated[str, Field(description="Project UUID (list_projects).")]
Page = Annotated[int, Field(ge=1)]
PageSize = Annotated[int, Field(ge=1, le=100)]


def build(client: BentraClient) -> list[ToolSpec]:
    def project(project_id: str) -> str:
        return f"projects/{uid(project_id, 'project_id')}/"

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
        org: Org = None,
    ) -> dict[str, Any]:
        """Create a project to group stacks in. Names are unique in the workspace, whatever
        their letter case. Workspace Owners and organization admins only."""
        body = {"name": name, "workspace": workspace, "description": description}
        return await client.post(org, "projects/", body)

    async def update_project(
        project_id: ProjectId,
        name: Annotated[str | None, Field(min_length=1, max_length=100)] = None,
        description: Annotated[str | None, Field(max_length=500)] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Rename a project or change its description. Workspace Owners and organization
        admins only."""
        body = {
            k: v for k, v in {"name": name, "description": description}.items() if v is not None
        }
        if not body:
            raise ToolError("Pass at least one of name or description.")
        return await client.patch(org, project(project_id), body)

    async def delete_project(project_id: ProjectId, org: Org = None) -> dict[str, Any]:
        """Delete a project. Its stacks are kept, without a project; their state, runs,
        variables and resources don't change. Workspace Owners and organization admins only.
        Confirm with the user first."""
        return await client.delete(org, project(project_id))

    return [
        read(list_projects),
        write(create_project),
        write(update_project, idempotent=True),
        destructive(delete_project, idempotent=True),
    ]
