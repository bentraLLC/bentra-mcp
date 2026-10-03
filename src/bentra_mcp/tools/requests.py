"""Requests: form submissions to request workflows, and approver decisions on them."""

from typing import Annotated, Any, Literal

from pydantic import Field

from ..client import BentraClient
from . import Org, ToolSpec, destructive, read, uid, write

RequestId = Annotated[str, Field(description="Request UUID.")]
Status = Literal[
    "pending",
    "changes_requested",
    "approved",
    "executing",
    "completed",
    "failed",
    "cancelled",
    "rejected",
]


def build(client: BentraClient) -> list[ToolSpec]:
    async def submit_request(
        workflow_id: Annotated[str, Field(description="UUID of an active request workflow.")],
        form_data: Annotated[
            dict[str, Any],
            Field(description="Answers keyed by form field id (see the workflow's form.yml)."),
        ],
        skip_approval: Annotated[
            bool, Field(description="Run without approval; needs extra scope and permission.")
        ] = False,
        org: Org = None,
    ) -> dict[str, Any]:
        """Submit the workflow's form, like filling it in on the web. Returns the request id
        and status (pending if approval is needed). Validation errors list the bad fields."""
        return await client.post(
            org,
            f"workflows/{uid(workflow_id, 'workflow_id')}/submit/",
            {"form_data": form_data, "skip_approval": skip_approval},
        )

    async def get_form_options(
        workflow_id: Annotated[str, Field(description="Request workflow UUID.")], org: Org = None
    ) -> dict[str, Any]:
        """Current choices for form fields whose options come from job datasets."""
        return await client.get(org, f"workflows/{uid(workflow_id, 'workflow_id')}/form-options/")

    async def list_requests(
        status: Status | None = None,
        workflow_id: Annotated[str | None, Field(description="Only this workflow.")] = None,
        page: Annotated[int, Field(ge=1)] = 1,
        org: Org = None,
    ) -> dict[str, Any]:
        """List requests on workflows you can view, newest first."""
        workflow = uid(workflow_id, "workflow_id") if workflow_id else None
        return await client.get(org, "requests/", status=status, workflow=workflow, page=page)

    async def get_request(request_id: RequestId, org: Org = None) -> dict[str, Any]:
        """One request: submitted form_data, status, approvals so far, and its run."""
        return await client.get(org, f"requests/{uid(request_id, 'request_id')}/")

    async def cancel_request(request_id: RequestId, org: Org = None) -> dict[str, Any]:
        """Cancel a request you submitted that hasn't started running."""
        return await client.post(org, f"requests/{uid(request_id, 'request_id')}/cancel/")

    async def approve_request(
        request_id: RequestId, notes: str = "", org: Org = None
    ) -> dict[str, Any]:
        """Approve as a designated approver. If this is the last approval needed, the workflow
        starts running."""
        return await client.post(
            org, f"requests/{uid(request_id, 'request_id')}/approve/", {"notes": notes}
        )

    async def reject_request(
        request_id: RequestId,
        notes: Annotated[str, Field(min_length=1, description="Reason shown to the submitter.")],
        org: Org = None,
    ) -> dict[str, Any]:
        """Reject as a designated approver. The request is closed."""
        return await client.post(
            org, f"requests/{uid(request_id, 'request_id')}/reject/", {"notes": notes}
        )

    async def request_changes(
        request_id: RequestId,
        notes: Annotated[str, Field(min_length=1, description="What the submitter should change.")],
        org: Org = None,
    ) -> dict[str, Any]:
        """Send the request back to the submitter for changes, as a designated approver."""
        return await client.post(
            org, f"requests/{uid(request_id, 'request_id')}/request-changes/", {"notes": notes}
        )

    return [
        write(submit_request),
        read(get_form_options),
        read(list_requests),
        read(get_request),
        destructive(cancel_request, idempotent=True),
        destructive(approve_request),
        destructive(reject_request),
        destructive(request_changes),
    ]
