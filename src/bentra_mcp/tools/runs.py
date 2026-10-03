"""Runs: trigger job workflows and follow, re-run, or cancel runs."""

from typing import Annotated, Any

from pydantic import Field

from ..client import BentraClient
from . import Org, ToolSpec, destructive, read, uid, write

RunId = Annotated[str, Field(description="Run UUID.")]


def build(client: BentraClient) -> list[ToolSpec]:
    async def trigger_run(
        workflow_id: Annotated[str, Field(description="UUID of an active job workflow.")],
        runtime_variables: Annotated[
            dict[str, str] | None,
            Field(description="Extra environment variables for this run only."),
        ] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Start a job workflow now. Returns the queued run."""
        return await client.post(
            org,
            f"workflows/{uid(workflow_id, 'workflow_id')}/runs/trigger/",
            {"runtime_variables": runtime_variables or {}},
        )

    async def list_runs(
        workflow_id: Annotated[str | None, Field(description="Only this workflow.")] = None,
        page: Annotated[int, Field(ge=1)] = 1,
        org: Org = None,
    ) -> dict[str, Any]:
        """List runs (form submissions and job triggers) you can view, newest first. Status is
        queued, running, success, failed, timeout, or cancelled."""
        if workflow_id:
            return await client.get(
                org, f"workflows/{uid(workflow_id, 'workflow_id')}/runs/", page=page
            )
        return await client.get(org, "runs/", page=page)

    async def get_run(run_id: RunId, org: Org = None) -> dict[str, Any]:
        """One run's status and timing."""
        return await client.get(org, f"runs/{uid(run_id, 'run_id')}/")

    async def rerun(run_id: RunId, org: Org = None) -> dict[str, Any]:
        """Run a finished run again with the same inputs (a new attempt)."""
        return await client.post(org, f"runs/{uid(run_id, 'run_id')}/rerun/")

    async def cancel_run(run_id: RunId, org: Org = None) -> dict[str, Any]:
        """Cancel a run that no runner has picked up yet."""
        return await client.post(org, f"runs/{uid(run_id, 'run_id')}/cancel/")

    return [
        write(trigger_run),
        read(list_runs),
        read(get_run),
        write(rerun),
        destructive(cancel_run, idempotent=True),
    ]
