"""Workflows: find them, create local ones, and change intake settings and status."""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

from ..client import BentraClient
from . import Org, ToolSpec, destructive, read, uid, write

WorkflowId = Annotated[str, Field(description="Workflow UUID (the `id` from list_workflows).")]


class Tag(BaseModel):
    key: str = Field(max_length=100)
    value: str = Field(default="", max_length=255)


class Schedule(BaseModel):
    enabled: bool
    cron: str = Field(default="", description="5-field cron, e.g. '0 3 * * *'. Min 5 minutes.")
    timezone: str = Field(default="UTC", description="IANA timezone, e.g. 'Europe/London'.")


def build(client: BentraClient) -> list[ToolSpec]:
    async def list_workflows(
        page: Annotated[int, Field(ge=1)] = 1,
        page_size: Annotated[int, Field(ge=1, le=100)] = 25,
        org: Org = None,
    ) -> dict[str, Any]:
        """List workflows you can access, newest first. Paginated (`count`, `next`, `results`).

        workflow_type is `request` (people fill in a form; may need approval) or `job`
        (triggered manually, by API, or on a schedule)."""
        return await client.get(org, "workflows/", page=page, page_size=page_size)

    async def get_workflow(workflow_id: WorkflowId, org: Org = None) -> dict[str, Any]:
        """Get one workflow's metadata: name, slug, type, status, owner, tags."""
        return await client.get(org, f"workflows/{uid(workflow_id, 'workflow_id')}/")

    async def create_workflow(
        workspace: Annotated[str, Field(description="Slug of a workspace you belong to.")],
        name: Annotated[str, Field(min_length=1, max_length=255)],
        workflow_type: Literal["request", "job"],
        description: str = "",
        tags: list[Tag] | None = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Create a workflow whose files are stored in Bentra.

        It starts active with starter files (`.bento/workflow/workflow.yml`, `requirements.txt`,
        plus `.bento/form/form.yml` for request workflows) and a published v1, and you become
        its admin. Next, edit the files and call publish_version to make them live."""
        body = {
            "workspace": workspace,
            "name": name,
            "workflow_type": workflow_type,
            "description": description,
            "tags": [t.model_dump() for t in tags or []],
        }
        return await client.post(org, "workflows/", body)

    async def get_workflow_settings(workflow_id: WorkflowId, org: Org = None) -> dict[str, Any]:
        """Intake settings. Request workflows: web form / API intake, form visibility, approval
        (require_approvers, required_approvals), auto-deploy and notifications. Job workflows:
        manual trigger / API intake and schedule."""
        return await client.get(org, f"workflows/{uid(workflow_id, 'workflow_id')}/settings/")

    async def update_workflow_settings(
        workflow_id: WorkflowId,
        description: str | None = None,
        web_form_enabled: bool | None = None,
        api_enabled: bool | None = None,
        listed_in_forms: bool | None = None,
        form_visibility: Literal["this_workspace", "all_workspaces"] | None = None,
        require_approvers: bool | None = None,
        required_approvals: Annotated[int | None, Field(ge=1, le=20)] = None,
        auto_deploy_on_approval: bool | None = None,
        notify_submission: bool | None = None,
        notify_approval: bool | None = None,
        notify_rejection: bool | None = None,
        notify_completion: bool | None = None,
        notify_failure: bool | None = None,
        manual_trigger_enabled: bool | None = None,
        schedule: Schedule | None = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Change only the settings you pass; everything else stays as is. Form, approval and
        notification settings apply to request workflows; manual_trigger_enabled and schedule
        to job workflows. Passing a setting of the other type is rejected."""
        changes = {
            key: value
            for key, value in {
                "description": description,
                "web_form_enabled": web_form_enabled,
                "api_enabled": api_enabled,
                "listed_in_forms": listed_in_forms,
                "form_visibility": form_visibility,
                "require_approvers": require_approvers,
                "required_approvals": required_approvals,
                "auto_deploy_on_approval": auto_deploy_on_approval,
                "notify_submission": notify_submission,
                "notify_approval": notify_approval,
                "notify_rejection": notify_rejection,
                "notify_completion": notify_completion,
                "notify_failure": notify_failure,
                "manual_trigger_enabled": manual_trigger_enabled,
            }.items()
            if value is not None
        }
        if schedule is not None:
            changes["schedule"] = schedule.model_dump()
        return await client.patch(
            org, f"workflows/{uid(workflow_id, 'workflow_id')}/settings/", changes
        )

    async def set_workflow_status(
        workflow_id: WorkflowId, status: Literal["active", "paused", "archived"], org: Org = None
    ) -> dict[str, Any]:
        """Pause, resume, or archive a workflow. Paused and archived workflows accept no new
        submissions or runs. Archiving needs delete permission."""
        return await client.post(
            org, f"workflows/{uid(workflow_id, 'workflow_id')}/status/", {"status": status}
        )

    return [
        read(list_workflows),
        read(get_workflow),
        write(create_workflow),
        read(get_workflow_settings),
        write(update_workflow_settings, idempotent=True),
        destructive(set_workflow_status, idempotent=True),
    ]
