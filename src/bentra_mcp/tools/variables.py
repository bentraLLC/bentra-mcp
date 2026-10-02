"""Variable collections (reusable sets) and per-workflow variables. Secret values are write-only:
Bentra never returns them."""

from typing import Annotated, Any

from pydantic import Field

from ..client import BentraClient
from . import ToolSpec, destructive, read, uid, write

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
        workspace: Annotated[str | None, Field(description="Only this workspace slug.")] = None,
        page: Annotated[int, Field(ge=1)] = 1,
    ) -> dict[str, Any]:
        """List variable collections in workspaces you belong to."""
        return await client.get("variable-collections/", workspace=workspace, page=page)

    async def get_variable_collection(collection_id: CollectionId) -> dict[str, Any]:
        """A collection and its variables. Secrets show a masked display_value."""
        return await client.get(f"variable-collections/{uid(collection_id, 'collection_id')}/")

    async def create_variable_collection(
        workspace: Annotated[str, Field(description="Slug of a workspace you belong to.")],
        name: Annotated[str, Field(min_length=1, max_length=255)],
        description: str = "",
    ) -> dict[str, Any]:
        """Create an empty variable collection. Needs the manage-collections permission."""
        return await client.post(
            "variable-collections/",
            {"workspace": workspace, "name": name, "description": description},
        )

    async def add_collection_variable(
        collection_id: CollectionId,
        key: Key,
        value: str = "",
        is_secret: bool = False,
        treat_as_json: bool = False,
    ) -> dict[str, Any]:
        """Add a variable to a collection. Secrets are stored in the secret store and can't be
        read back."""
        return await client.post(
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
    ) -> dict[str, Any]:
        """Change a collection variable. Omitted fields keep their current value (including a
        secret's value when renaming it)."""
        return await client.patch(
            f"variable-collections/{uid(collection_id, 'collection_id')}/variables/"
            f"{uid(variable_id, 'variable_id')}/",
            _variable_body(key, value, is_secret, treat_as_json),
        )

    async def delete_collection_variable(
        collection_id: CollectionId, variable_id: VariableId
    ) -> dict[str, Any]:
        """Delete a variable from a collection (and its secret value)."""
        return await client.delete(
            f"variable-collections/{uid(collection_id, 'collection_id')}/variables/"
            f"{uid(variable_id, 'variable_id')}/"
        )

    async def list_workflow_variables(workflow_id: WorkflowId) -> dict[str, Any]:
        """A workflow's own variables plus its attached collections in precedence order.
        Needs manage-variables permission on the workflow."""
        return await client.get(f"workflows/{uid(workflow_id, 'workflow_id')}/variables/")

    async def add_workflow_variable(
        workflow_id: WorkflowId,
        key: Key,
        value: str = "",
        is_secret: bool = False,
        treat_as_json: bool = False,
    ) -> dict[str, Any]:
        """Add a variable to one workflow; it is set as an environment variable in its runs."""
        return await client.post(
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
    ) -> dict[str, Any]:
        """Change a workflow variable. Omitted fields keep their current value."""
        return await client.patch(
            f"workflows/{uid(workflow_id, 'workflow_id')}/variables/"
            f"{uid(variable_id, 'variable_id')}/",
            _variable_body(key, value, is_secret, treat_as_json),
        )

    async def delete_workflow_variable(
        workflow_id: WorkflowId, variable_id: VariableId
    ) -> dict[str, Any]:
        """Delete a workflow variable (and its secret value)."""
        return await client.delete(
            f"workflows/{uid(workflow_id, 'workflow_id')}/variables/"
            f"{uid(variable_id, 'variable_id')}/"
        )

    async def attach_collection(
        workflow_id: WorkflowId, collection_id: CollectionId
    ) -> dict[str, Any]:
        """Attach a collection (same workspace) to a workflow so its variables reach runs."""
        return await client.post(
            f"workflows/{uid(workflow_id, 'workflow_id')}/variable-collections/",
            {"collection_id": uid(collection_id, "collection_id")},
        )

    async def detach_collection(
        workflow_id: WorkflowId, collection_id: CollectionId
    ) -> dict[str, Any]:
        """Detach a collection from a workflow."""
        return await client.delete(
            f"workflows/{uid(workflow_id, 'workflow_id')}/variable-collections/"
            f"{uid(collection_id, 'collection_id')}/"
        )

    return [
        read(list_variable_collections),
        read(get_variable_collection),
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
