"""Runs: trigger job workflows and follow, approve, re-run, or cancel runs."""

from typing import Annotated, Any, Literal

from pydantic import Field

from ..client import BentraClient
from . import Org, ToolSpec, destructive, read, uid, write

RunId = Annotated[str, Field(description="Run UUID.")]
RunStatusFilter = Literal["queued", "running", "needs_approval", "success", "failed", "cancelled"]


def build(client: BentraClient) -> list[ToolSpec]:
    async def trigger_run(
        workflow_id: Annotated[str, Field(description="UUID of an active job workflow.")],
        runtime_variables: Annotated[
            dict[str, str] | None,
            Field(description="Extra environment variables for this run only."),
        ] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Start a job workflow now. Returns the queued `run`; `run_id` is the same as `run.id`.
        Follow it with get_run(`run_id`). At the plan's concurrent run limit it waits in the
        queue; don't trigger it again."""
        return await client.post(
            org,
            f"workflows/{uid(workflow_id, 'workflow_id')}/runs/trigger/",
            {"runtime_variables": runtime_variables or {}},
        )

    async def list_runs(
        workflow_id: Annotated[str | None, Field(description="Only this workflow.")] = None,
        status: Annotated[
            RunStatusFilter | None,
            Field(
                description="Only runs in this state. `needs_approval`: runs stopped at an "
                "approval step, waiting for someone to approve. `failed` includes timeouts."
            ),
        ] = None,
        page: Annotated[int, Field(ge=1)] = 1,
        org: Org = None,
    ) -> dict[str, Any]:
        """List runs (form submissions and job triggers) you can view, most recently run first (a
        re-run moves to the top). Status is queued, running, needs_approval, success, failed,
        timeout, or cancelled."""
        if workflow_id:
            return await client.get(
                org, f"workflows/{uid(workflow_id, 'workflow_id')}/runs/", page=page, status=status
            )
        return await client.get(org, "runs/", page=page, status=status)

    async def get_run(run_id: RunId, org: Org = None) -> dict[str, Any]:
        """One run: status, timing, `error_message` if it failed, and each attempt with its
        steps (status, exit code, check counts, `outputs`, the `if:` `decision`) and the git
        ref/commit it ran. `approval` is the approval step the run last stopped at: its
        `status` (pending, approved, rejected, expired, cancelled), `step_name`, `message`,
        `expires_at`, and who decided. `queue` says why a queued run is waiting: `reason`
        `concurrency_limit` (starts when another run finishes) or `waiting_for_runner`."""
        return await client.get(org, f"runs/{uid(run_id, 'run_id')}/")

    async def get_run_logs(
        run_id: RunId,
        step: Annotated[int | None, Field(ge=0, description="Only this step (its index).")] = None,
        after: Annotated[
            int | None, Field(description="Continue from a previous call's `next_after`.")
        ] = None,
        attempt_id: Annotated[str | None, Field(description="Default: the latest.")] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Log lines of a run, in order, up to 500 per call. When `next_after` is set, call
        again with after=next_after for more."""
        return await client.get(
            org,
            f"runs/{uid(run_id, 'run_id')}/logs/",
            step=step,
            after=after,
            attempt=uid(attempt_id, "attempt_id") if attempt_id else None,
        )

    async def rerun(run_id: RunId, org: Org = None) -> dict[str, Any]:
        """Run a finished run again with the same inputs (a new attempt)."""
        return await client.post(org, f"runs/{uid(run_id, 'run_id')}/rerun/")

    async def cancel_run(run_id: RunId, org: Org = None) -> dict[str, Any]:
        """Cancel a run that is queued or waiting. A stack's run that is planning or applying is
        asked to stop: `cancelling` is true until its runner has stopped the engine, so read it
        again with get_run. Cancelling while it applies leaves the infrastructure partly changed.
        A workflow's run can't be cancelled once a runner has started it."""
        return await client.post(org, f"runs/{uid(run_id, 'run_id')}/cancel/")

    async def approve_run(
        run_id: RunId,
        note: Annotated[str, Field(max_length=2000, description="Optional note.")] = "",
        org: Org = None,
    ) -> dict[str, Any]:
        """Approve the step a run is waiting at (status `needs_approval`). The run is queued
        and a runner continues from that step. Read get_run's `approval.message` first, and
        only approve when the user has said to: this lets the remaining steps run. Allowed
        for the workflow's editors and admins and, on a request workflow, the form's
        approvers; on a stack's run, for the stack's editors and admins.

        A stack's plan that **destroys or replaces** any resource can't be approved here (403
        `scope_required`), even when the user may approve it. Don't retry: show them the
        plan (get_stack_plan) and the run's `url` (from run_stack_operation or
        list_stack_runs), and ask them to approve it in Bentra. Approving other plans, and
        rejecting any, works."""
        return await client.post(
            org,
            f"runs/{uid(run_id, 'run_id')}/approve/",
            {"note": note, "allow_destroy": False},
        )

    async def reject_run(
        run_id: RunId,
        note: Annotated[str, Field(min_length=1, max_length=2000, description="Why.")],
        org: Org = None,
    ) -> dict[str, Any]:
        """Reject the step a run is waiting at. The run ends as failed and no further step
        runs."""
        return await client.post(org, f"runs/{uid(run_id, 'run_id')}/reject/", {"note": note})

    return [
        write(trigger_run),
        read(list_runs),
        read(get_run),
        read(get_run_logs),
        write(rerun),
        destructive(cancel_run, idempotent=True),
        destructive(approve_run),
        destructive(reject_run),
    ]
