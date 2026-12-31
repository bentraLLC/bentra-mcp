"""Workflows: find them, create them (stored in Bentra or backed by a repository), and change
their details, intake settings and status."""

from typing import Annotated, Any, Literal

from mcp.server.mcpserver.exceptions import ToolError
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
        identity: Annotated[
            Literal["denied"] | None,
            Field(
                description="denied: only workflows of workspaces you administer whose recent runs "
                "failed because their identity lacks a permission (get_workflow_identity)."
            ),
        ] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """List workflows you can access, newest first. Paginated (`count`, `next`, `results`).

        workflow_type is `request` (people fill in a form; may need approval) or `job`
        (triggered manually, by API, or on a schedule)."""
        return await client.get(
            org, "workflows/", page=page, page_size=page_size, identity=identity
        )

    async def get_workflow(workflow_id: WorkflowId, org: Org = None) -> dict[str, Any]:
        """Get one workflow: name, slug, type, status, workspace, owner, tags, runner pool and
        `source` (local, or the repository with its branch or pinned tag and working directory)."""
        return await client.get(org, f"workflows/{uid(workflow_id, 'workflow_id')}/")

    async def create_workflow(
        workspace: Annotated[str, Field(description="Slug of a workspace you belong to.")],
        name: Annotated[str, Field(min_length=1, max_length=255)],
        workflow_type: Annotated[
            Literal["request", "job"],
            Field(
                description="request (a form, optionally approved) or job (manual, API or "
                "schedule). Infrastructure is not a workflow type: a step can create a stack "
                "(bentra://guides/infrastructure)."
            ),
        ],
        description: str = "",
        tags: list[Tag] | None = None,
        repository: Annotated[
            str | None,
            Field(
                description="owner/repo to read the workflow's files from. Omit to store "
                "the files in Bentra instead."
            ),
        ] = None,
        connector_id: Annotated[
            str | None, Field(description="VCS connector for `repository` (list_connectors).")
        ] = None,
        branch: Annotated[
            str | None, Field(description="Branch to track. Default: the repo's default branch.")
        ] = None,
        tag: Annotated[
            str | None, Field(description="Pin a tag (a fixed version) instead of a branch.")
        ] = None,
        working_directory: Annotated[
            str | None,
            Field(
                description="Folder in the repository that holds this workflow's `workflow.yml`, "
                "`form.yml` and `README.md` (`.yaml` works too), e.g. `inventory`. Steps start "
                'there and can reach the rest of the repo (`../tools`). "" is the repo root.'
            ),
        ] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Create a workflow. You become its admin.

        Without `repository` the files are stored in Bentra: it starts with starter files
        (`workflow.yml`, plus `form.yml` for request workflows) and a published v1; edit
        them, then publish_version.

        With `repository` (and `connector_id`) Bentra finds `workflow.yml`, `form.yml` (request
        workflows) and `README.md` by name in `working_directory` of that
        repo, at `branch` or pinned `tag`. There are no file paths to set. Many workflows may
        share one repository, one folder each. Find connectors, repos and tags with
        list_connectors, list_repositories and list_repository_refs."""
        body: dict[str, Any] = {
            "workspace": workspace,
            "name": name,
            "workflow_type": workflow_type,
            "description": description,
            "tags": [t.model_dump() for t in tags or []],
        }
        if repository:
            if not connector_id:
                raise ToolError("connector_id is required with repository; see list_connectors.")
            source = {
                "type": "vcs",
                "connector_id": uid(connector_id, "connector_id"),
                "repository": repository,
                "branch": branch,
                "tag": tag,
                "working_directory": working_directory,
            }
            body["source"] = {k: v for k, v in source.items() if v is not None}
        return await client.post(org, "workflows/", body)

    async def update_workflow(
        workflow_id: WorkflowId,
        name: Annotated[str | None, Field(min_length=1, max_length=255)] = None,
        description: str | None = None,
        tags: Annotated[
            list[Tag] | None, Field(description="Replaces all tags. Pass [] to clear.")
        ] = None,
        runner_pool_id: Annotated[
            str | None, Field(description="Runner pool to run on (list_runner_pools).")
        ] = None,
        use_default_runner_pool: Annotated[
            bool, Field(description="Clear the runner pool pin.")
        ] = False,
        connector_id: Annotated[str | None, Field(description="Switch VCS connector.")] = None,
        branch: Annotated[str | None, Field(description="Track this branch.")] = None,
        tag: Annotated[str | None, Field(description="Pin this tag (a fixed version).")] = None,
        tag_pattern: Annotated[
            str | None,
            Field(
                description="Follow the highest semantic-version tag matching a glob, e.g. "
                "`v*` (pre-releases only if the pattern has a `-`)."
            ),
        ] = None,
        working_directory: Annotated[
            str | None,
            Field(
                description="Folder in the repository that holds this workflow's `workflow.yml`, "
                "`form.yml` and `README.md` (`.yaml` works too), e.g. `inventory`. Steps start "
                'there and can reach the rest of the repo (`../tools`). "" is the repo root.'
            ),
        ] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Change a workflow's name, description, tags or runner pool, and for repo-backed
        workflows its connector, tracked branch, pinned tag or tag pattern and working
        directory. Only what you pass changes; a source change queues a sync (see
        get_sync_status). Returns the workflow with its `source`."""
        body: dict[str, Any] = {
            k: v for k, v in {"name": name, "description": description}.items() if v is not None
        }
        if tags is not None:
            body["tags"] = [t.model_dump() for t in tags]
        if use_default_runner_pool:
            body["runner_pool_id"] = None
        elif runner_pool_id:
            body["runner_pool_id"] = uid(runner_pool_id, "runner_pool_id")
        source = {
            k: v
            for k, v in {
                "connector_id": connector_id and uid(connector_id, "connector_id"),
                "branch": branch,
                "tag": tag,
                "tag_pattern": tag_pattern,
                "working_directory": working_directory,
            }.items()
            if v is not None
        }
        if source:
            body["source"] = source
        if not body:
            raise ToolError("Pass at least one thing to change.")
        return await client.patch(org, f"workflows/{uid(workflow_id, 'workflow_id')}/", body)

    async def get_workflow_identity(workflow_id: WorkflowId, org: Org = None) -> dict[str, Any]:
        """Get the workflow's own identity (`workflow/<slug>`): whether it is active and the
        `permissions` it holds, each on the workspace or one project, stack, collection or
        workflow. `stack:` and `trigger_workflow:` steps and scripts that call Bentra act as it.
        `can_manage` says whether you may change it. The workflow's Editors and workspace Admins
        can read it. A workspace Admin grants permissions in Bentra under the workflow's
        Settings > Execution > Execution Identity, never here."""
        return await client.get(org, f"workflows/{uid(workflow_id, 'workflow_id')}/identity/")

    async def get_workflow_settings(workflow_id: WorkflowId, org: Org = None) -> dict[str, Any]:
        """Intake settings. Request workflows: API intake, form visibility, request
        portal listing and categories, form icon, approval (require_approvers,
        required_approvals) and auto-deploy. Job workflows: manual trigger / API intake and
        schedule. Notifications: get_workflow_notifications."""
        return await client.get(org, f"workflows/{uid(workflow_id, 'workflow_id')}/settings/")

    async def update_workflow_settings(
        workflow_id: WorkflowId,
        description: str | None = None,
        api_enabled: bool | None = None,
        listed_in_forms: bool | None = None,
        form_visibility: Annotated[
            Literal["this_workspace", "selected_workspaces", "all_workspaces"] | None,
            Field(
                description="selected_workspaces: share with the workspaces added by "
                "share_form_with_workspace."
            ),
        ] = None,
        portal_enabled: Annotated[
            bool | None, Field(description="List the form in the org's request portal.")
        ] = None,
        icon: Annotated[
            Literal[
                "file-text",
                "cloud",
                "server",
                "database",
                "layout-grid",
                "shield",
                "lock",
                "users",
                "code-xml",
                "git-branch",
                "key-round",
                "zap",
            ]
            | None,
            Field(
                description="Built-in icon shown next to the form in the Forms list and the "
                "portal. Picking one replaces any custom_icon."
            ),
        ] = None,
        custom_icon: Annotated[
            str | None,
            Field(
                description="An uploaded icon's `id` (list_form_icons with this workflow_id): "
                "the org library or this workflow's own. Shown instead of `icon`, which stays "
                "as the fallback."
            ),
        ] = None,
        clear_custom_icon: Annotated[
            bool | None,
            Field(description="true: stop using the custom icon; the built-in icon shows."),
        ] = None,
        categories: Annotated[
            list[str] | None,
            Field(
                description="Category ids (list_form_categories) to file the form under, "
                "replacing its current ones; [] for none. Where requestors and members find "
                "the form, independent of the icon."
            ),
        ] = None,
        form_theme: Annotated[
            Literal["brand", "emerald", "lavender", "neutral"] | None,
            Field(
                description="How the form looks. brand follows the org's portal colour, or is "
                "Bentra Blue when the org has none."
            ),
        ] = None,
        form_background: Annotated[
            Literal["default", "tinted", "gradient"] | None,
            Field(description="The form page's background, in the theme's colours."),
        ] = None,
        form_surface: Annotated[
            Literal["white", "tinted"] | None,
            Field(description="The form container: plain, or tinted with the theme's colour."),
        ] = None,
        form_decoration: Annotated[
            Literal["none", "subtle"] | None,
            Field(description="subtle adds a faint gradient glow behind the form."),
        ] = None,
        require_approvers: bool | None = None,
        required_approvals: Annotated[int | None, Field(ge=1, le=20)] = None,
        allow_self_approval: Annotated[
            bool | None,
            Field(
                description="Let a designated approver approve their own request. Off by "
                "default: a submitter's approval doesn't count."
            ),
        ] = None,
        auto_deploy_on_approval: bool | None = None,
        manual_trigger_enabled: bool | None = None,
        schedule: Schedule | None = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Change only the settings you pass; everything else stays as is. Form, portal
        and approval settings apply to request workflows; manual_trigger_enabled
        and schedule to job workflows. Passing a setting of the other type is rejected.
        Approvers themselves are managed with add_approver. Making approval easier
        (require_approvers false, a lower required_approvals, allow_self_approval true) is
        refused with the token an AI agent signs in with (403 `skip_approval_required`): a
        person does it in Bentra, don't retry."""
        changes = {
            key: value
            for key, value in {
                "description": description,
                "api_enabled": api_enabled,
                "listed_in_forms": listed_in_forms,
                "form_visibility": form_visibility,
                "portal_enabled": portal_enabled,
                "icon": icon,
                "categories": categories,
                "form_theme": form_theme,
                "form_background": form_background,
                "form_surface": form_surface,
                "form_decoration": form_decoration,
                "require_approvers": require_approvers,
                "required_approvals": required_approvals,
                "allow_self_approval": allow_self_approval,
                "auto_deploy_on_approval": auto_deploy_on_approval,
                "manual_trigger_enabled": manual_trigger_enabled,
            }.items()
            if value is not None
        }
        if schedule is not None:
            changes["schedule"] = schedule.model_dump()
        if custom_icon is not None:
            changes["custom_icon"] = uid(custom_icon, "custom_icon")
        elif clear_custom_icon:
            changes["custom_icon"] = None
        return await client.patch(
            org, f"workflows/{uid(workflow_id, 'workflow_id')}/settings/", changes
        )

    async def get_form(workflow_id: WorkflowId, org: Org = None) -> dict[str, Any]:
        """A request workflow's form.yml: the draft for Bentra-stored workflows, or the file
        at the tracked branch / pinned tag for repo-backed ones."""
        return await client.get(org, f"workflows/{uid(workflow_id, 'workflow_id')}/form/")

    async def update_form(
        workflow_id: WorkflowId,
        yaml: Annotated[str, Field(min_length=1, description="The whole new form.yml.")],
        commit_message: Annotated[
            str, Field(description="Repo-backed only: commit and PR title.")
        ] = "",
        branch_name: Annotated[
            str, Field(description="Repo-backed only: branch to create for the PR.")
        ] = "",
        acknowledge_invalid: Annotated[
            bool, Field(description="Save even if the form doesn't validate.")
        ] = False,
        org: Org = None,
    ) -> dict[str, Any]:
        """Change a request workflow's form. Bentra-stored: saves the draft (then
        publish_version). Repo-backed: opens a pull request against the tracked branch and
        returns its URL; the form changes once it's merged. Read bentra://schemas/form first;
        validation errors are returned unless acknowledge_invalid."""
        body: dict[str, Any] = {"yaml": yaml, "acknowledge_invalid": acknowledge_invalid}
        if commit_message:
            body["commit_message"] = commit_message
        if branch_name:
            body["branch_name"] = branch_name
        return await client.put(org, f"workflows/{uid(workflow_id, 'workflow_id')}/form/", body)

    async def get_workflow_file(workflow_id: WorkflowId, org: Org = None) -> dict[str, Any]:
        """A workflow's workflow.yml: the draft for Bentra-stored workflows, or the published
        version (with its path in the repository) for repo-backed ones."""
        return await client.get(org, f"workflows/{uid(workflow_id, 'workflow_id')}/workflow-file/")

    async def update_workflow_file(
        workflow_id: WorkflowId,
        yaml: Annotated[str, Field(min_length=1, description="The whole new workflow.yml.")],
        commit_message: Annotated[str, Field(description="Commit and PR title.")] = "",
        branch_name: Annotated[str, Field(description="Branch to create for the PR.")] = "",
        acknowledge_invalid: Annotated[
            bool, Field(description="Open the PR even if workflow.yml has problems.")
        ] = False,
        org: Org = None,
    ) -> dict[str, Any]:
        """Change a repo-backed workflow's workflow.yml: opens a pull request against the
        tracked branch and returns its URL; the steps change once it's merged and synced.
        Bentra-stored workflows use update_file, then publish_version. Check the text with
        validate_workflow first; problems are returned unless acknowledge_invalid."""
        body: dict[str, Any] = {"yaml": yaml, "acknowledge_invalid": acknowledge_invalid}
        if commit_message:
            body["commit_message"] = commit_message
        if branch_name:
            body["branch_name"] = branch_name
        return await client.put(
            org, f"workflows/{uid(workflow_id, 'workflow_id')}/workflow-file/", body
        )

    async def set_workflow_status(
        workflow_id: WorkflowId, status: Literal["active", "paused", "archived"], org: Org = None
    ) -> dict[str, Any]:
        """Pause, resume, or archive a workflow. Paused and archived workflows accept no new
        submissions or runs. Archiving needs delete permission."""
        return await client.post(
            org, f"workflows/{uid(workflow_id, 'workflow_id')}/status/", {"status": status}
        )

    async def delete_workflow(workflow_id: WorkflowId, org: Org = None) -> dict[str, Any]:
        """Permanently delete a workflow with its files, versions, requests, runs, logs and
        datasets. Can't be undone; confirm with the user first, and suggest archiving to keep
        the history. A linked repository is not touched. Refused while a run is queued or
        running, or a request is still open, changes requested, approved or executing (close
        or finish those first)."""
        return await client.delete(org, f"workflows/{uid(workflow_id, 'workflow_id')}/")

    return [
        read(list_workflows),
        read(get_workflow),
        write(create_workflow),
        write(update_workflow, idempotent=True),
        read(get_workflow_identity),
        read(get_workflow_settings),
        write(update_workflow_settings, idempotent=True),
        read(get_form),
        write(update_form),
        read(get_workflow_file),
        write(update_workflow_file),
        destructive(set_workflow_status, idempotent=True),
        destructive(delete_workflow),
    ]
