"""State backends: the organization's or a workspace's own storage that stacks can keep their
state in. They hold settings only, never credentials."""

from typing import Annotated, Any, Literal

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ..client import BentraClient
from . import Org, ToolSpec, destructive, read, uid, write

BackendId = Annotated[str, Field(description="State backend UUID (list_state_backends).")]
Page = Annotated[int, Field(ge=1)]
PageSize = Annotated[int, Field(ge=1, le=100)]
BackendType = Literal["azurerm", "s3", "gcs"]
BackendConfig = Annotated[
    dict[str, str | bool],
    Field(
        description="The type's settings, never credentials. azurerm: storage_account_name, "
        "container_name (required), resource_group_name, subscription_id, tenant_id, "
        "key_prefix. s3: bucket, region (required), key_prefix, use_lockfile, dynamodb_table, "
        "kms_key_id, role_arn. gcs: bucket (required), prefix, kms_encryption_key."
    ),
]


def build(client: BentraClient) -> list[ToolSpec]:
    def backend(backend_id: str) -> str:
        return f"state-backends/{uid(backend_id, 'backend_id')}/"

    async def list_state_backends(
        query: Annotated[str, Field(description="Search the name.")] = "",
        backend_type: Annotated[BackendType | None, Field(description="Only this type.")] = None,
        workspace: Annotated[
            str | None, Field(description="Only the ones that belong to this workspace (slug).")
        ] = None,
        usable_in: Annotated[
            str | None,
            Field(
                description="Only what stacks of this workspace (slug) can use: the "
                "organization's and the workspace's own."
            ),
        ] = None,
        page: Page = 1,
        page_size: PageSize = 100,
        org: Org = None,
    ) -> dict[str, Any]:
        """State backends (your own Azure Storage, S3 or GCS) by name, each with `config`,
        `stack_count` and `workspace` (null: the whole organization's). They hold settings only, no
        credentials."""
        return await client.get(
            org,
            "state-backends/",
            q=query or None,
            type=backend_type,
            workspace=workspace,
            usable_in=usable_in,
            page=page,
            page_size=page_size,
        )

    async def get_state_backend(backend_id: BackendId, org: Org = None) -> dict[str, Any]:
        """One state backend: name, type, `workspace`, `config` and how many stacks use it."""
        return await client.get(org, backend(backend_id))

    async def create_state_backend(
        name: Annotated[str, Field(min_length=1, max_length=100)],
        backend_type: Annotated[BackendType, Field(description="azurerm, s3 or gcs.")],
        config: BackendConfig,
        workspace: Annotated[
            str | None,
            Field(
                description="Slug: only this workspace's stacks can use it. Omit for the whole "
                "organization. Not the default workspace, and it can't change later."
            ),
        ] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Add a state backend: your own storage stacks can keep their state in (Bentra then never
        stores, reads or versions that state). Bentra stores only non-secret settings: never pass
        keys, passwords, access keys, SAS tokens or client secrets (refused with
        `credential_not_allowed`). The engine signs in with the identity provider the stack selects
        for that cloud (preferred), else the stack's `env` variables and collections, else the
        runner's own identity. Organization owners and admins, or with `workspace` that workspace's
        Admins."""
        body: dict[str, Any] = {"name": name, "type": backend_type, "config": config}
        if workspace:
            body["workspace"] = workspace
        return await client.post(org, "state-backends/", body)

    async def update_state_backend(
        backend_id: BackendId,
        name: Annotated[str | None, Field(min_length=1, max_length=100)] = None,
        backend_type: Annotated[
            BackendType | None, Field(description="azurerm, s3 or gcs.")
        ] = None,
        config: Annotated[
            dict[str, str | bool] | None,
            Field(description="The whole config (replaces it); settings only, no credentials."),
        ] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Rename a state backend or change its settings. While stacks use it, its type and
        location (account, container, bucket, region) can't change; a prefix can (existing
        stacks keep their key). Never pass credentials: Bentra stores settings only."""
        body = {
            k: v
            for k, v in {"name": name, "type": backend_type, "config": config}.items()
            if v is not None
        }
        if not body:
            raise ToolError("Pass at least one of name, backend_type or config.")
        return await client.patch(org, backend(backend_id), body)

    async def delete_state_backend(backend_id: BackendId, org: Org = None) -> dict[str, Any]:
        """Delete a state backend no stack uses (archived stacks count; 409 `backend_in_use`
        otherwise). The state in that storage is untouched."""
        return await client.delete(org, backend(backend_id))

    return [
        read(list_state_backends),
        read(get_state_backend),
        write(create_state_backend),
        write(update_state_backend, idempotent=True),
        destructive(delete_state_backend, idempotent=True),
    ]
