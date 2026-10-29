"""Variable collections (reusable sets) and per-workflow variables. Secret values are write-only:
Bentra never returns them."""

from typing import Annotated, Any, Literal

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ..client import BentraClient
from . import Org, ToolSpec, destructive, maintainer_body, read, uid, write

WorkflowId = Annotated[str, Field(description="Workflow UUID.")]
CollectionId = Annotated[str, Field(description="Variable collection UUID.")]
VariableId = Annotated[str, Field(description="Variable UUID (the `id` from a listing).")]
Key = Annotated[
    str,
    Field(
        pattern=r"^[A-Za-z_][A-Za-z0-9_]*$",
        max_length=255,
        description="Becomes an environment variable in runs, e.g. AWS_REGION.",
    ),
]


def _variable_body(key, value, is_secret, treat_as_json) -> dict[str, Any]:
    body = {"key": key, "value": value, "is_secret": is_secret, "treat_as_json": treat_as_json}
    return {k: v for k, v in body.items() if v is not None}


def build(client: BentraClient) -> list[ToolSpec]:
    async def list_variable_collections(
        workspace: Annotated[
            str | None,
            Field(description="Workspace slug: only collections its workflows can attach."),
        ] = None,
        page: Annotated[int, Field(ge=1)] = 1,
        org: Org = None,
    ) -> dict[str, Any]:
        """List variable collections you maintain or can attach in your workspaces
        (`visibility`, `shared_with`, `maintainers`)."""
        return await client.get(org, "variable-collections/", workspace=workspace, page=page)

    async def get_variable_collection(
        collection_id: CollectionId, org: Org = None
    ) -> dict[str, Any]:
        """A collection and its variables. Secrets show a masked display_value."""
        return await client.get(org, f"variable-collections/{uid(collection_id, 'collection_id')}/")

    async def update_variable_collection(
        collection_id: CollectionId,
        name: str | None = None,
        description: str | None = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Rename a collection or change its description."""
        body = {
            k: v for k, v in {"name": name, "description": description}.items() if v is not None
        }
        if not body:
            raise ToolError("Pass a name or a description.")
        return await client.patch(
            org, f"variable-collections/{uid(collection_id, 'collection_id')}/", body
        )

    async def set_collection_sharing(
        collection_id: CollectionId,
        visibility: Annotated[
            Literal["selected_workspaces", "all_workspaces"] | None,
            Field(description="Owners and admins only."),
        ] = None,
        workspaces: Annotated[
            list[str] | None,
            Field(
                description="Slugs of the workspaces that can attach it (replaces the list). "
                "Members can add only non-default workspaces they belong to."
            ),
        ] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Choose which workspaces can attach a collection (they can't edit it). Its
        maintainers manage it. Fails (409, with blocking_workflows) if a workflow that would
        lose access still has it attached."""
        body = {
            k: v
            for k, v in {"visibility": visibility, "workspaces": workspaces}.items()
            if v is not None
        }
        if not body:
            raise ToolError("Pass visibility or workspaces.")
        return await client.patch(
            org, f"variable-collections/{uid(collection_id, 'collection_id')}/sharing/", body
        )

    async def add_collection_maintainer(
        collection_id: CollectionId,
        user: Annotated[str | None, Field(description="Email of an org member.")] = None,
        group: Annotated[str | None, Field(description="Group UUID.")] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Let a user, or everyone in a group, manage a collection and its variables."""
        return await client.post(
            org,
            f"variable-collections/{uid(collection_id, 'collection_id')}/maintainers/",
            maintainer_body(user, group),
        )

    async def remove_collection_maintainer(
        collection_id: CollectionId,
        maintainer_id: Annotated[str, Field(description="The `id` from `maintainers`.")],
        org: Org = None,
    ) -> dict[str, Any]:
        """Stop a user or group managing a collection. Only an owner or admin can remove the
        last maintainer."""
        return await client.delete(
            org,
            f"variable-collections/{uid(collection_id, 'collection_id')}/maintainers/"
            f"{uid(maintainer_id, 'maintainer_id')}/",
        )

    async def delete_variable_collection(
        collection_id: CollectionId, org: Org = None
    ) -> dict[str, Any]:
        """Delete a collection with its variables and secrets. Workflows it was attached to
        lose those variables."""
        return await client.delete(
            org, f"variable-collections/{uid(collection_id, 'collection_id')}/"
        )

    async def create_variable_collection(
        name: Annotated[str, Field(min_length=1, max_length=255)],
        workspaces: Annotated[
            list[str] | None,
            Field(
                description="Slugs of the workspaces that can attach it: ones you belong to "
                "(not the default workspace, unless you're an owner or admin). Required "
                "unless you're an owner or admin."
            ),
        ] = None,
        description: str = "",
        visibility: Literal["selected_workspaces", "all_workspaces"] = "selected_workspaces",
        org: Org = None,
    ) -> dict[str, Any]:
        """Create an empty variable collection. You become its maintainer; add others with
        add_collection_maintainer."""
        return await client.post(
            org,
            "variable-collections/",
            {
                "name": name,
                "description": description,
                "visibility": visibility,
                "workspaces": workspaces or [],
            },
        )

    async def add_collection_variable(
        collection_id: CollectionId,
        key: Key,
        value: str = "",
        is_secret: bool = False,
        treat_as_json: bool = False,
        org: Org = None,
    ) -> dict[str, Any]:
        """Add a variable to a collection. Secrets are stored in the secret store and can't be
        read back."""
        return await client.post(
            org,
            f"variable-collections/{uid(collection_id, 'collection_id')}/variables/",
            _variable_body(key, value, is_secret, treat_as_json),
        )

    async def update_collection_variable(
        collection_id: CollectionId,
        variable_id: VariableId,
        key: Key | None = None,
        value: str | None = None,
        is_secret: bool | None = None,
        treat_as_json: bool | None = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Change a collection variable. Omitted fields keep their current value (including a
        secret's value when renaming it)."""
        return await client.patch(
            org,
            f"variable-collections/{uid(collection_id, 'collection_id')}/variables/"
            f"{uid(variable_id, 'variable_id')}/",
            _variable_body(key, value, is_secret, treat_as_json),
        )

    async def delete_collection_variable(
        collection_id: CollectionId, variable_id: VariableId, org: Org = None
    ) -> dict[str, Any]:
        """Delete a variable from a collection (and its secret value)."""
        return await client.delete(
            org,
            f"variable-collections/{uid(collection_id, 'collection_id')}/variables/"
            f"{uid(variable_id, 'variable_id')}/",
        )

    async def list_workflow_variables(workflow_id: WorkflowId, org: Org = None) -> dict[str, Any]:
        """A workflow's own variables plus its attached collections in precedence order, and
        `overrides`: keys defined in more than one place, with the source a run uses and the
        sources it ignores. Needs manage-variables permission on the workflow."""
        return await client.get(org, f"workflows/{uid(workflow_id, 'workflow_id')}/variables/")

    async def add_workflow_variable(
        workflow_id: WorkflowId,
        key: Key,
        value: str = "",
        is_secret: bool = False,
        treat_as_json: bool = False,
        org: Org = None,
    ) -> dict[str, Any]:
        """Add a variable to one workflow; it is set as an environment variable in its runs."""
        return await client.post(
            org,
            f"workflows/{uid(workflow_id, 'workflow_id')}/variables/",
            _variable_body(key, value, is_secret, treat_as_json),
        )

    async def update_workflow_variable(
        workflow_id: WorkflowId,
        variable_id: VariableId,
        key: Key | None = None,
        value: str | None = None,
        is_secret: bool | None = None,
        treat_as_json: bool | None = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Change a workflow variable. Omitted fields keep their current value."""
        return await client.patch(
            org,
            f"workflows/{uid(workflow_id, 'workflow_id')}/variables/"
            f"{uid(variable_id, 'variable_id')}/",
            _variable_body(key, value, is_secret, treat_as_json),
        )

    async def delete_workflow_variable(
        workflow_id: WorkflowId, variable_id: VariableId, org: Org = None
    ) -> dict[str, Any]:
        """Delete a workflow variable (and its secret value)."""
        return await client.delete(
            org,
            f"workflows/{uid(workflow_id, 'workflow_id')}/variables/"
            f"{uid(variable_id, 'variable_id')}/",
        )

    async def attach_collection(
        workflow_id: WorkflowId, collection_id: CollectionId, org: Org = None
    ) -> dict[str, Any]:
        """Attach a collection (same workspace) to a workflow so its variables reach runs."""
        return await client.post(
            org,
            f"workflows/{uid(workflow_id, 'workflow_id')}/variable-collections/",
            {"collection_id": uid(collection_id, "collection_id")},
        )

    async def detach_collection(
        workflow_id: WorkflowId, collection_id: CollectionId, org: Org = None
    ) -> dict[str, Any]:
        """Detach a collection from a workflow."""
        return await client.delete(
            org,
            f"workflows/{uid(workflow_id, 'workflow_id')}/variable-collections/"
            f"{uid(collection_id, 'collection_id')}/",
        )

    return [
        read(list_variable_collections),
        read(get_variable_collection),
        write(update_variable_collection, idempotent=True),
        write(set_collection_sharing, idempotent=True),
        write(add_collection_maintainer),
        write(remove_collection_maintainer, idempotent=True),
        destructive(delete_variable_collection, idempotent=True),
        write(create_variable_collection),
        write(add_collection_variable),
        destructive(update_collection_variable, idempotent=True),
        destructive(delete_collection_variable, idempotent=True),
        read(list_workflow_variables),
        write(add_workflow_variable),
        destructive(update_workflow_variable, idempotent=True),
        destructive(delete_workflow_variable, idempotent=True),
        write(attach_collection),
        destructive(detach_collection, idempotent=True),
    ]
