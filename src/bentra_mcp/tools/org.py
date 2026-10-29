"""Organization lookups an agent needs before creating things: workspaces, VCS connectors and
their repositories, branches and tags, and runner pools."""

from typing import Annotated, Any, Literal

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ..client import BentraClient
from . import Org, ToolSpec, read, uid, write

ConnectorId = Annotated[str, Field(description="Connector UUID (the `id` from list_connectors).")]


def build(client: BentraClient) -> list[ToolSpec]:
    async def list_workspaces(
        query: Annotated[str, Field(description="Filter by workspace name.")] = "",
        org: Org = None,
    ) -> dict[str, Any]:
        """Workspaces you belong to. Workflows are created in a workspace (by slug)."""
        return await client.get(org, "workspaces/", q=query or None, page_size=100)

    async def list_connectors(
        workspace: Annotated[
            str | None,
            Field(description="Workspace slug: only connectors its workflows can use."),
        ] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """VCS connectors (e.g. GitHub) you can see. Each is owned by a `workspace` (its members
        manage it) and `visibility` says who else can use it: this_workspace,
        selected_workspaces (those in `shared_with`) or all_workspaces. A repo-backed workflow
        needs one usable in its workspace. Connectors hold credentials, so they are added in
        Bentra's Settings -> Connectors page, not here."""
        return await client.get(org, "connectors/", workspace=workspace, page_size=100)

    async def update_connector(
        connector_id: ConnectorId,
        name: Annotated[str | None, Field(max_length=255)] = None,
        description: str | None = None,
        workspace: Annotated[
            str | None,
            Field(
                description="Move it: slug of the new owning workspace. The old one stays "
                "shared while its workflows use the connector."
            ),
        ] = None,
        visibility: Annotated[
            Literal["this_workspace", "selected_workspaces", "all_workspaces"] | None,
            Field(description="all_workspaces is owners and admins only."),
        ] = None,
        workspaces: Annotated[
            list[str] | None,
            Field(
                description="Workspace slugs to share with (replaces the list); [] shares "
                "with none."
            ),
        ] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Rename a connector, move it to another workspace or change who it's shared with.
        Members of the owning workspace manage it (owners and admins manage every connector);
        members can't use the default workspace. Fails (409, with blocking_workflows) if a
        workflow using it would lose access. Credentials can't be changed here."""
        body = {
            k: v
            for k, v in {
                "name": name,
                "description": description,
                "workspace": workspace,
                "visibility": visibility,
                "workspaces": workspaces,
            }.items()
            if v is not None
        }
        if not body:
            raise ToolError(
                "Pass at least one of name, description, workspace, visibility, workspaces."
            )
        return await client.patch(org, f"connectors/{uid(connector_id, 'connector_id')}/", body)

    async def test_connector(connector_id: ConnectorId, org: Org = None) -> dict[str, Any]:
        """Check a connector's stored credentials still work (lists one repository)."""
        return await client.post(org, f"connectors/{uid(connector_id, 'connector_id')}/test/")

    async def list_repositories(
        connector_id: ConnectorId,
        query: Annotated[str, Field(description="Filter by repository name.")] = "",
        page: Annotated[int, Field(ge=1)] = 1,
        per_page: Annotated[int, Field(ge=1, le=50)] = 20,
        org: Org = None,
    ) -> dict[str, Any]:
        """Repositories the connector can reach (`repos[].full_name` is owner/repo)."""
        return await client.get(
            org,
            f"connectors/{uid(connector_id, 'connector_id')}/repositories/",
            q=query or None,
            page=page,
            per_page=per_page,
        )

    async def list_repository_refs(
        connector_id: ConnectorId,
        repository: Annotated[str, Field(description="owner/repo")],
        org: Org = None,
    ) -> dict[str, Any]:
        """A repository's default branch, branches and tags, to pick what a workflow tracks
        (a branch) or pins (a tag)."""
        return await client.get(
            org, f"connectors/{uid(connector_id, 'connector_id')}/refs/", repo=repository
        )

    async def list_runner_pools(org: Org = None) -> dict[str, Any]:
        """Runner pools a workflow can be pinned to with update_workflow. Without a pin a
        workflow runs on the organization's default pool."""
        return await client.get(org, "runner-pools/", page_size=100)

    return [
        read(list_workspaces),
        read(list_connectors),
        write(update_connector, idempotent=True),
        write(test_connector, idempotent=True),
        read(list_repositories),
        read(list_repository_refs),
        read(list_runner_pools),
    ]
