"""Organization lookups an agent needs before creating things: workspaces, VCS connectors and
their repositories, branches and tags, and runner pools."""

from typing import Annotated, Any, Literal

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ..client import BentraClient
from . import Org, ToolSpec, destructive, maintainer_body, read, uid, write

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
        """VCS connectors (e.g. GitHub) you can see: ones you maintain and ones usable in your
        workspaces. `maintainers` (users and groups) manage a connector; `visibility` says
        where workflows can use it: selected_workspaces (those in `shared_with`) or
        all_workspaces. A repo-backed workflow needs one usable in its workspace. Connectors
        hold credentials, so they are added in Bentra's Settings -> Connectors page, not
        here."""
        return await client.get(org, "connectors/", workspace=workspace, page_size=100)

    async def update_connector(
        connector_id: ConnectorId,
        name: Annotated[str | None, Field(max_length=255)] = None,
        description: str | None = None,
        visibility: Annotated[
            Literal["selected_workspaces", "all_workspaces"] | None,
            Field(description="Owners and admins only."),
        ] = None,
        workspaces: Annotated[
            list[str] | None,
            Field(
                description="Slugs of the workspaces that can use it (replaces the list). "
                "Members can add only non-default workspaces they belong to."
            ),
        ] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Rename a connector or change which workspaces can use it. Its maintainers manage it
        (owners and admins manage every connector). Fails (409, with blocking_workflows) if a
        workflow using it would lose access. Credentials can't be changed here."""
        body = {
            k: v
            for k, v in {
                "name": name,
                "description": description,
                "visibility": visibility,
                "workspaces": workspaces,
            }.items()
            if v is not None
        }
        if not body:
            raise ToolError("Pass at least one of name, description, visibility, workspaces.")
        return await client.patch(org, f"connectors/{uid(connector_id, 'connector_id')}/", body)

    async def set_connector_write_access(
        connector_id: ConnectorId,
        form_pull_requests: Annotated[
            bool | None,
            Field(
                description="Let Bentra commit form edits to a new branch and open a pull "
                "request. The GitHub App also needs Contents and Pull requests: Read and write."
            ),
        ] = None,
        workflow_dispatch: Annotated[
            bool | None,
            Field(
                description="Let github_workflow_dispatch steps start GitHub Actions workflows. "
                "The GitHub App also needs Actions: Read and write."
            ),
        ] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Turn a connector's opt-in write features on or off (`write_access` in
        list_connectors). Off by default: Bentra only reads repositories. Turning one on lets
        Bentra write to the connector's repositories, so confirm with the user first."""
        body = {
            k: v
            for k, v in {
                "form_pull_requests": form_pull_requests,
                "workflow_dispatch": workflow_dispatch,
            }.items()
            if v is not None
        }
        if not body:
            raise ToolError("Pass form_pull_requests, workflow_dispatch or both.")
        return await client.patch(
            org, f"connectors/{uid(connector_id, 'connector_id')}/", {"write_access": body}
        )

    async def add_connector_maintainer(
        connector_id: ConnectorId,
        user: Annotated[str | None, Field(description="Email of an org member.")] = None,
        group: Annotated[str | None, Field(description="Group UUID.")] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Let a user, or everyone in a group, manage a connector."""
        return await client.post(
            org,
            f"connectors/{uid(connector_id, 'connector_id')}/maintainers/",
            maintainer_body(user, group),
        )

    async def remove_connector_maintainer(
        connector_id: ConnectorId,
        maintainer_id: Annotated[str, Field(description="The `id` from `maintainers`.")],
        org: Org = None,
    ) -> dict[str, Any]:
        """Stop a user or group managing a connector. Only an owner or admin can remove the
        last maintainer."""
        return await client.delete(
            org,
            f"connectors/{uid(connector_id, 'connector_id')}/maintainers/"
            f"{uid(maintainer_id, 'maintainer_id')}/",
        )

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
        destructive(set_connector_write_access, idempotent=True),
        write(add_connector_maintainer),
        write(remove_connector_maintainer, idempotent=True),
        write(test_connector, idempotent=True),
        read(list_repositories),
        read(list_repository_refs),
        read(list_runner_pools),
    ]
