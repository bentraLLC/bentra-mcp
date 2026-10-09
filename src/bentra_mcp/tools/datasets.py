"""Job datasets: JSON data a job publishes (outputs.datasets in workflow.yml) that request forms
and other jobs read. Promote or freeze versions, and decide which workflows may read them."""

from typing import Annotated, Any, Literal

from pydantic import Field

from ..client import BentraClient
from . import Org, ToolSpec, destructive, read, uid, write
from .workflows import WorkflowId

DatasetName = Annotated[
    str, Field(pattern=r"^[a-z][a-z0-9_-]*$", description="Dataset name from list_job_datasets.")
]


def build(client: BentraClient) -> list[ToolSpec]:
    def path(workflow_id: str, suffix: str) -> str:
        return f"workflows/{uid(workflow_id, 'workflow_id')}/{suffix}"

    async def list_job_datasets(workflow_id: WorkflowId, org: Org = None) -> dict[str, Any]:
        """Datasets a job publishes, with their current version."""
        return await client.get(org, path(workflow_id, "datasets/"))

    async def get_job_dataset(
        workflow_id: WorkflowId, dataset: DatasetName, org: Org = None
    ) -> dict[str, Any]:
        """One dataset with its versions (which is current, frozen state)."""
        return await client.get(org, path(workflow_id, f"datasets/{dataset}/"))

    async def promote_dataset_version(
        workflow_id: WorkflowId,
        dataset: DatasetName,
        version_id: Annotated[str, Field(description="Version `id` from get_job_dataset.")],
        org: Org = None,
    ) -> dict[str, Any]:
        """Make an earlier version of a dataset the current one (roll back its data)."""
        return await client.post(
            org,
            path(workflow_id, f"datasets/{dataset}/promote/"),
            {"version": uid(version_id, "version_id")},
        )

    async def freeze_dataset(
        workflow_id: WorkflowId, dataset: DatasetName, frozen: bool, org: Org = None
    ) -> dict[str, Any]:
        """Freeze a dataset so new runs don't replace its current version (or unfreeze it)."""
        return await client.post(
            org, path(workflow_id, f"datasets/{dataset}/freeze/"), {"frozen": frozen}
        )

    async def get_data_sharing(workflow_id: WorkflowId, org: Org = None) -> dict[str, Any]:
        """Which workspaces a job's data reaches, and the read grants to other workflows."""
        return await client.get(org, path(workflow_id, "data-sharing/"))

    async def update_data_sharing(
        workflow_id: WorkflowId,
        visibility: Literal["this_workspace", "selected_workspaces", "all_workspaces"],
        workspace_ids: Annotated[
            list[str] | None,
            Field(description="Workspace UUIDs for selected_workspaces."),
        ] = None,
        dry_run: Annotated[
            bool, Field(description="Only report which grants would lose access.")
        ] = False,
        org: Org = None,
    ) -> dict[str, Any]:
        """Change the scope of a job's data. Grants outside the new scope are suspended (and
        come back if it widens again); `suspended` lists them. Try dry_run first."""
        return await client.put(
            org,
            path(workflow_id, "data-sharing/"),
            {
                "visibility": visibility,
                "workspace_ids": [uid(w, "workspace_id") for w in workspace_ids or []],
                "dry_run": dry_run,
            },
        )

    async def grant_data_access(
        workflow_id: WorkflowId,
        consumer_workflow_id: Annotated[
            str, Field(description="The workflow that should read this job's data.")
        ],
        org: Org = None,
    ) -> dict[str, Any]:
        """Let another workflow (in the job's data scope) read this job's datasets."""
        return await client.post(
            org,
            path(workflow_id, "data-grants/"),
            {"consumer_id": uid(consumer_workflow_id, "consumer_workflow_id")},
        )

    async def revoke_data_access(
        workflow_id: WorkflowId,
        grant_id: Annotated[str, Field(description="Grant `id` from get_data_sharing.")],
        org: Org = None,
    ) -> dict[str, Any]:
        """Stop a workflow from reading this job's datasets."""
        return await client.delete(
            org, path(workflow_id, f"data-grants/{uid(grant_id, 'grant_id')}/")
        )

    async def get_data_access(workflow_id: WorkflowId, org: Org = None) -> dict[str, Any]:
        """Which jobs' datasets this workflow can read."""
        return await client.get(org, path(workflow_id, "data-access/"))

    return [
        read(list_job_datasets),
        read(get_job_dataset),
        destructive(promote_dataset_version, idempotent=True),
        write(freeze_dataset, idempotent=True),
        read(get_data_sharing),
        destructive(update_data_sharing, idempotent=True),
        write(grant_data_access),
        destructive(revoke_data_access, idempotent=True),
        read(get_data_access),
    ]
