"""Organization lookups an agent needs before creating things: workspaces, VCS connectors and
their repositories, branches and tags, and runner pools."""

from typing import Annotated, Any

from pydantic import Field

from ..client import BentraClient
from . import Org, ToolSpec, read, uid

ConnectorId = Annotated[str, Field(description="Connector UUID (the `id` from list_connectors).")]


def build(client: BentraClient) -> list[ToolSpec]:
    async def list_workspaces(
        query: Annotated[str, Field(description="Filter by workspace name.")] = "",
        org: Org = None,
    ) -> dict[str, Any]:
        """Workspaces you belong to. Workflows are created in a workspace (by slug)."""
        return await client.get(org, "workspaces/", q=query or None, page_size=100)

    async def list_connectors(org: Org = None) -> dict[str, Any]:
        """VCS connectors (e.g. GitHub) the organization has set up. A repo-backed workflow
        needs one. Connectors hold credentials, so they are added in Bentra's Settings ->
        Connectors page, not here."""
        return await client.get(org, "connectors/", page_size=100)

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
        read(list_repositories),
        read(list_repository_refs),
        read(list_runner_pools),
    ]
