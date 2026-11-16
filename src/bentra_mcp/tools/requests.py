"""Requests: form submissions to request workflows, their comments and history, updates by the
submitter, and approver decisions."""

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
            Field(
                description="Answers keyed by form field id (see the workflow's form.yml). "
                "Leave out optional fields that have no answer."
            ),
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
        awaiting_me: Annotated[
            bool, Field(description="Only pending requests waiting on your approval.")
        ] = False,
        page: Annotated[int, Field(ge=1)] = 1,
        org: Org = None,
    ) -> dict[str, Any]:
        """List requests you can see (on workflows you can view, ones you submitted, and ones
        you are a designated approver on), newest first."""
        workflow = uid(workflow_id, "workflow_id") if workflow_id else None
        return await client.get(
            org,
            "requests/",
            status=status,
            workflow=workflow,
            awaiting="me" if awaiting_me else None,
            page=page,
        )

    async def get_request(request_id: RequestId, org: Org = None) -> dict[str, Any]:
        """One request: submitted form_data, status, each designated approver's decision
        (`approvals`: waiting / approved / rejected / changes_requested), its run, and what you
        may do with it (`capabilities`: can_cancel, can_edit, can_approve, ...)."""
        return await client.get(org, f"requests/{uid(request_id, 'request_id')}/")

    async def get_request_activity(request_id: RequestId, org: Org = None) -> dict[str, Any]:
        """Everything that happened to a request, newest first: status changes, approvals,
        comments and answer updates."""
        return await client.get(org, f"requests/{uid(request_id, 'request_id')}/activity/")

    async def list_request_comments(request_id: RequestId, org: Org = None) -> dict[str, Any]:
        """Comments people left on a request, oldest first."""
        return await client.get(org, f"requests/{uid(request_id, 'request_id')}/comments/")

    async def add_request_comment(
        request_id: RequestId,
        content: Annotated[str, Field(min_length=1, max_length=5000)],
        org: Org = None,
    ) -> dict[str, Any]:
        """Comment on a request you can see. The submitter and approvers see it in Bentra."""
        return await client.post(
            org, f"requests/{uid(request_id, 'request_id')}/comments/", {"content": content}
        )

    async def update_request(
        request_id: RequestId,
        form_data: Annotated[
            dict[str, Any],
            Field(description="The full set of answers (unchanged ones too), by field id."),
        ],
        org: Org = None,
    ) -> dict[str, Any]:
        """Update the answers of a request you submitted, while it is pending or changes were
        requested. The old answers are kept, approvals already given are cleared and the
        request goes back to pending."""
        return await client.patch(
            org, f"requests/{uid(request_id, 'request_id')}/", {"form_data": form_data}
        )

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

    async def start_request(request_id: RequestId, org: Org = None) -> dict[str, Any]:
        """Start a request that is approved (or needs no approval) but waits to be run,
        because its workflow doesn't start runs on approval. Designated approvers and anyone
        who can run the workflow may start it; get_request's `capabilities.can_start` says
        whether you can."""
        return await client.post(org, f"requests/{uid(request_id, 'request_id')}/start/")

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
        read(get_request_activity),
        read(list_request_comments),
        write(add_request_comment),
        write(update_request, idempotent=True),
        destructive(cancel_request, idempotent=True),
        destructive(approve_request),
        destructive(start_request),
        destructive(reject_request),
        destructive(request_changes),
    ]
