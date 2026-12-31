"""The organization audit log (Enterprise; owners and admins): who changed what, newest first.
Events are recorded on every plan; reading them needs the audit_logs feature (402 otherwise)."""

from typing import Annotated, Any, Literal

from pydantic import Field

from ..client import BentraClient
from . import Org, ToolSpec, read, uid

ActorType = Literal["user", "api_token", "mcp", "identity", "service", "runner", "system"]


def build(client: BentraClient) -> list[ToolSpec]:
    async def list_audit_events(
        action: Annotated[
            str | None,
            Field(description="Exact action, e.g. member.role_changed or workflow.deleted."),
        ] = None,
        actor_type: Annotated[
            ActorType | None,
            Field(
                description="user, api_token, mcp (an AI agent), identity (a workflow's own "
                "identity), service (a service principal), runner or system (Bentra)."
            ),
        ] = None,
        actor: Annotated[str | None, Field(description="The actor's email.")] = None,
        identity: Annotated[
            str | None,
            Field(
                description="A workflow identity's `id` (get_workflow_identity): what it did and "
                "what was changed about it."
            ),
        ] = None,
        since: Annotated[str | None, Field(description="From this date (YYYY-MM-DD).")] = None,
        until: Annotated[str | None, Field(description="Up to this date (YYYY-MM-DD).")] = None,
        cursor: Annotated[
            str | None, Field(description="`next_cursor` from the previous page.")
        ] = None,
        page_size: Annotated[int, Field(ge=1, le=200)] = 50,
        org: Org = None,
    ) -> dict[str, Any]:
        """Audit events, newest first: `results` (action, label, actor, target, metadata,
        created_at) and `next_cursor` for the next (older) page. Never contains secret
        values. Owners and admins of an Enterprise organization only."""
        return await client.get(
            org,
            "audit/",
            action=action,
            actor_type=actor_type,
            actor=actor,
            identity=uid(identity, "identity") if identity else None,
            since=since,
            until=until,
            cursor=cursor,
            page_size=page_size,
        )

    return [read(list_audit_events)]
