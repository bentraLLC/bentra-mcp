"""Which workflows may start a workflow with a `trigger_workflow` step: the target's switch and
scope, and one grant per source workflow."""

from typing import Annotated, Any, Literal

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ..client import BentraClient
from . import Org, ToolSpec, destructive, read, uid, write

TargetId = Annotated[str, Field(description="UUID of the workflow that gets started (the target).")]
GrantId = Annotated[str, Field(description="Grant `id` (list_workflow_trigger_grants).")]
TriggerScope = Annotated[
    Literal["workspace", "organization"] | None,
    Field(
        description="Where the workflows allowed to start it may live: its own workspace, or any "
        "workspace of the organization."
    ),
]


def build(client: BentraClient) -> list[ToolSpec]:
    def path(workflow_id: str, rest: str = "") -> str:
        return f"workflows/{uid(workflow_id, 'workflow_id')}/workflow-triggers/{rest}"

    async def get_workflow_trigger_settings(
        workflow_id: TargetId, org: Org = None
    ) -> dict[str, Any]:
        """Whether other workflows may start this one with a `trigger_workflow` step
        (`accepts_workflow_triggers`), from where (`scope`), and how many are allowed to
        (`grant_count`; list_workflow_trigger_grants lists them)."""
        return await client.get(org, path(workflow_id))

    async def update_workflow_trigger_settings(
        workflow_id: TargetId,
        accepts_workflow_triggers: Annotated[
            bool | None, Field(description="Let the workflows with a grant start this one.")
        ] = None,
        scope: TriggerScope = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Change whether other workflows may start this one, and from where. Off by default.
        Each source workflow also needs a grant (grant_workflow_trigger). Needs the workflow's
        admin role. When it would put a grant with auto-approve to work, it is refused (403)
        with the token an AI agent signs in with. Confirm with the user first."""
        body = {
            k: v
            for k, v in {
                "accepts_workflow_triggers": accepts_workflow_triggers,
                "scope": scope,
            }.items()
            if v is not None
        }
        if not body:
            raise ToolError("Pass at least one of accepts_workflow_triggers or scope.")
        return await client.put(org, path(workflow_id), body)

    async def list_workflow_trigger_grants(
        workflow_id: TargetId,
        page: Annotated[int, Field(ge=1)] = 1,
        page_size: Annotated[int, Field(ge=1, le=100)] = 100,
        org: Org = None,
    ) -> dict[str, Any]:
        """The workflows allowed to start this one, paged (`count`, `next`, `results`): each
        grant's `id`, `source` workflow, `allow_auto_approve`, and `active` with the `reason`
        when it doesn't count now."""
        return await client.get(org, path(workflow_id, "grants/"), page=page, page_size=page_size)

    async def grant_workflow_trigger(
        workflow_id: TargetId,
        source_workflow_ids: Annotated[
            list[str],
            Field(
                min_length=1,
                max_length=50,
                description="UUIDs of the workflows whose steps may start it. All or nothing.",
            ),
        ],
        org: Org = None,
    ) -> dict[str, Any]:
        """Allow workflows to start this one with a `trigger_workflow` step. Requests they
        submit still need this workflow's approval. The source's own identity also needs the
        permission on this workflow (`workflows:trigger` for a form, `jobs:run` for a job:
        get_workflow_identity), which a person gives on the source's Identity tab in Bentra.
        Needs the workflow's admin role. Confirm with the user first."""
        ids = [uid(source, "source workflow id") for source in source_workflow_ids]
        return await client.post(org, path(workflow_id, "grants/"), {"workflows": ids})

    async def update_workflow_trigger_grant(
        workflow_id: TargetId,
        grant_id: GrantId,
        allow_auto_approve: Annotated[
            bool,
            Field(
                description="Let the source's step skip this workflow's approval. true is "
                "refused with the token an AI agent signs in with; false works."
            ),
        ],
        org: Org = None,
    ) -> dict[str, Any]:
        """Change whether a source workflow may skip this one's approval. Turning it **on** is
        skipping approval, so with an AI agent's token it is refused (403) whatever the user's
        role: a person allows it in Bentra (the workflow's Settings -> Triggers). Turning it
        off works."""
        return await client.patch(
            org,
            path(workflow_id, f"grants/{uid(grant_id, 'grant_id')}/"),
            {"allow_auto_approve": allow_auto_approve},
        )

    async def revoke_workflow_trigger(
        workflow_id: TargetId, grant_id: GrantId, org: Org = None
    ) -> dict[str, Any]:
        """Stop a workflow from starting this one. Its next `trigger_workflow` step that names
        this workflow fails. Confirm with the user first."""
        return await client.delete(org, path(workflow_id, f"grants/{uid(grant_id, 'grant_id')}/"))

    return [
        read(get_workflow_trigger_settings),
        write(update_workflow_trigger_settings, idempotent=True),
        read(list_workflow_trigger_grants),
        write(grant_workflow_trigger),
        write(update_workflow_trigger_grant, idempotent=True),
        destructive(revoke_workflow_trigger, idempotent=True),
    ]
