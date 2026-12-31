"""Requests: form submissions to request workflows, their comments and history, updates by the
submitter, and approver decisions."""

from typing import Annotated, Any, Literal

from pydantic import Field

from ..client import BentraClient
from . import Org, ToolSpec, destructive, read, uid, write

RequestId = Annotated[str, Field(description="Request UUID.")]
CommentId = Annotated[str, Field(description="Comment id, from list_request_comments.")]
REVISION_HELP = (
    "`revision` from the get_request the decision is based on. If the submitter has changed "
    "the answers since, this is refused with a conflict: read the request again."
)
Reaction = Literal["👍", "❤️", "😂", "🎉", "👀", "🚀", "👎", "😮"]


def _comment_url(request_id: str, comment_id: str) -> str:
    return f"requests/{uid(request_id, 'request_id')}/comments/{uid(comment_id, 'comment_id')}/"


def _decision(notes: str, revision: int | None) -> dict[str, Any]:
    return {"notes": notes} if revision is None else {"notes": notes, "revision": revision}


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
        and status (pending if approval is needed) and, when a run was queued at once, its
        `run_id`: follow it with get_run(`run_id`). Validation errors list the bad fields."""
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
        """One request: submitted form_data and their `revision` (it goes up when the submitter
        updates them; approve_request needs it), status, each designated approver's decision
        (`approvals`: waiting / approved / rejected / changes_requested), its run, and what you
        may do with it (`capabilities`: can_cancel, can_edit, can_approve, ...)."""
        return await client.get(org, f"requests/{uid(request_id, 'request_id')}/")

    async def get_request_activity(request_id: RequestId, org: Org = None) -> dict[str, Any]:
        """Everything that happened to a request, newest first: status changes, approvals,
        answer updates and "a comment was added" (with its `comment_id`; the words are in
        list_request_comments)."""
        return await client.get(org, f"requests/{uid(request_id, 'request_id')}/activity/")

    async def list_request_comments(
        request_id: RequestId,
        before: Annotated[
            str | None,
            Field(description="Id of the last thread already read, to get the next page."),
        ] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """The discussion on a request: threads newest first (20 a page, `has_more`), each with
        its `replies` (oldest first) and `reactions`. `content` is Markdown. A deleted comment
        that still has replies comes back with `deleted: true` and no text."""
        params = {"before": uid(before, "before")} if before else {}
        return await client.get(
            org, f"requests/{uid(request_id, 'request_id')}/comments/", **params
        )

    async def add_request_comment(
        request_id: RequestId,
        content: Annotated[
            str,
            Field(
                min_length=1,
                max_length=20000,
                description="Markdown: **bold**, lists, links, `code`, fenced code blocks with "
                "a language (hcl, yaml, json, python, javascript, typescript, bash, sql, "
                "powershell).",
            ),
        ],
        parent: Annotated[
            str | None,
            Field(description="Comment id to reply to. The reply joins that comment's thread."),
        ] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Comment on a request you can see, or reply to a comment (`parent`). The submitter
        and approvers see it in Bentra; the people in a thread are emailed about a reply."""
        body: dict[str, Any] = {"content": content}
        if parent:
            body["parent"] = uid(parent, "parent")
        return await client.post(org, f"requests/{uid(request_id, 'request_id')}/comments/", body)

    async def edit_request_comment(
        request_id: RequestId,
        comment_id: CommentId,
        content: Annotated[str, Field(min_length=1, max_length=20000, description="Markdown.")],
        org: Org = None,
    ) -> dict[str, Any]:
        """Replace the text of a comment you wrote. It keeps its place and is marked edited."""
        return await client.patch(org, _comment_url(request_id, comment_id), {"content": content})

    async def delete_request_comment(
        request_id: RequestId, comment_id: CommentId, org: Org = None
    ) -> dict[str, Any]:
        """Delete a comment you wrote (workflow Admins can delete anyone's). Its text is gone
        for everyone; if it has replies they stay under a "deleted" placeholder."""
        return await client.delete(org, _comment_url(request_id, comment_id))

    async def react_to_request_comment(
        request_id: RequestId,
        comment_id: CommentId,
        emoji: Reaction,
        remove: Annotated[bool, Field(description="Take your reaction back.")] = False,
        org: Org = None,
    ) -> dict[str, Any]:
        """Add (or remove) your emoji reaction on a comment or reply. Returns the comment's
        reactions with counts."""
        url = f"{_comment_url(request_id, comment_id)}reactions/"
        if remove:
            return await client.delete(org, url, body={"emoji": emoji})
        return await client.put(org, url, {"emoji": emoji})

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
        request_id: RequestId,
        revision: Annotated[int, Field(ge=0, description=REVISION_HELP)],
        notes: str = "",
        org: Org = None,
    ) -> dict[str, Any]:
        """Approve as a designated approver, for the answers you read with get_request and
        showed the user (`revision`). If this is the last approval needed, the workflow starts
        running."""
        return await client.post(
            org,
            f"requests/{uid(request_id, 'request_id')}/approve/",
            _decision(notes, revision),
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
        revision: Annotated[int | None, Field(ge=0, description=REVISION_HELP)] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Reject as a designated approver. The request is closed."""
        return await client.post(
            org,
            f"requests/{uid(request_id, 'request_id')}/reject/",
            _decision(notes, revision),
        )

    async def request_changes(
        request_id: RequestId,
        notes: Annotated[str, Field(min_length=1, description="What the submitter should change.")],
        revision: Annotated[int | None, Field(ge=0, description=REVISION_HELP)] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Send the request back to the submitter for changes, as a designated approver."""
        return await client.post(
            org,
            f"requests/{uid(request_id, 'request_id')}/request-changes/",
            _decision(notes, revision),
        )

    return [
        write(submit_request),
        read(get_form_options),
        read(list_requests),
        read(get_request),
        read(get_request_activity),
        read(list_request_comments),
        write(add_request_comment),
        write(edit_request_comment, idempotent=True),
        destructive(delete_request_comment, idempotent=True),
        write(react_to_request_comment, idempotent=True),
        write(update_request, idempotent=True),
        destructive(cancel_request, idempotent=True),
        destructive(approve_request),
        destructive(start_request),
        destructive(reject_request),
        destructive(request_changes),
    ]
