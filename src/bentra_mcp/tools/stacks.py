"""Stacks: Terraform or OpenTofu deployments, each with its own code (a repository source, or
what the engine's CLI uploads),
state, variables, roles and run history: their attached collections, operations (validate,
plan, apply, refresh, destroy), saved plans, resources and outputs; and the organization's
state backends.

There is deliberately no tool to download a stack's state or roll it back. State holds secrets
in plaintext, and those two endpoints need scopes Bentra never delegates to an AI agent's token
(`read:stack_state`, `manage:stack_state`): the API refuses them anyway. Plan approval is not
here either: a stack run waiting at its apply step is decided with approve_run / reject_run."""

from typing import Annotated, Any, Literal

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, ConfigDict, Field

from ..client import BentraClient
from . import Org, ToolSpec, destructive, read, uid, write

StackId = Annotated[str, Field(description="Stack UUID (the `id` from list_stacks).")]
PlanId = Annotated[str, Field(description="Plan UUID (list_stack_plans).")]
VariableId = Annotated[str, Field(description="Stack variable UUID (list_stack_variables).")]
CollectionId = Annotated[str, Field(description="Variable collection UUID.")]
BackendId = Annotated[str, Field(description="State backend UUID (list_state_backends).")]
Page = Annotated[int, Field(ge=1)]
PageSize = Annotated[int, Field(ge=1, le=100)]
StackStatus = Literal[
    "new", "in_progress", "needs_approval", "applied", "failed", "destroyed", "archived"
]
ResourceSort = Literal["address", "-address", "type", "-type", "provider", "-provider"]
Operation = Literal["validate", "plan", "apply", "refresh", "destroy"]
StackRole = Annotated[
    Literal["admin", "editor"],
    Field(
        description="editor: change settings and variables, queue operations, approve plans. "
        "admin: also roles and state history. The workspace's Admins are admins anyway."
    ),
]
Category = Annotated[
    Literal["terraform", "env"],
    Field(
        description="terraform: an input variable (written to the tfvars file). env: an "
        "environment variable of the engine process."
    ),
]
BackendType = Literal["azurerm", "s3", "gcs"]
Tags = Annotated[
    list[Annotated[str, Field(min_length=1, max_length=192)]],
    Field(
        max_length=50,
        description='Each "key" or "key:value", e.g. "env:prod". Replaces all tags; [] clears.',
    ),
]
BackendConfig = Annotated[
    dict[str, str | bool],
    Field(
        description="The type's settings, never credentials. azurerm: storage_account_name, "
        "container_name (required), resource_group_name, subscription_id, tenant_id, "
        "key_prefix. s3: bucket, region (required), key_prefix, use_lockfile, dynamodb_table, "
        "kms_key_id, role_arn. gcs: bucket (required), prefix, kms_encryption_key."
    ),
]
ConnectionType = Literal["vcs", "cli"]
CliMatchMode = Annotated[
    Literal["name", "tags"] | None,
    Field(
        description="CLI stacks only: whether the code's `cloud` block names the stack by its "
        "name (the default) or by its tags."
    ),
]
CHAT_SAFETY_NOTE = (
    "Never ask the user to paste a secret into chat: for credentials prefer attaching a "
    "variable collection the user fills in Bentra (attach_stack_collection), or a cloud "
    "identity provider (select_stack_identity_provider). A secret value is write-only and never "
    "returned."
)


class StackSource(BaseModel):
    """Where a stack's code is: the whole source each time."""

    model_config = ConfigDict(extra="forbid")

    connector_id: str = Field(description="The connector that reads it (list_connectors).")
    repository: str = Field(description="The repository's https URL (list_repositories).")
    ref: str = Field(min_length=1, description="The branch or tag (list_repository_refs).")
    ref_type: Literal["branch", "tag"] = "branch"
    directory: str = Field(
        default="", description="The deployment root in the repository; empty = top level."
    )

    def to_body(self) -> dict[str, Any]:
        return {**self.model_dump(), "connector_id": uid(self.connector_id, "connector_id")}


class StackVariable(BaseModel):
    key: str = Field(min_length=1, max_length=255)
    value: str = ""
    category: Literal["terraform", "env"] = "terraform"
    is_secret: bool = False
    hcl: bool = Field(default=False, description="Parse the value as HCL (lists, maps, numbers).")


def _hide_secret(variable: Any) -> Any:
    if isinstance(variable, dict) and variable.get("is_secret"):
        return {**variable, "value": None}
    return variable


def _without_secret_values(payload: Any) -> Any:
    """Bentra never returns a secret variable's value; this makes sure no tool output does."""
    if isinstance(payload, dict) and isinstance(payload.get("results"), list):
        return {**payload, "results": [_hide_secret(v) for v in payload["results"]]}
    return _hide_secret(payload)


def _without_sensitive_values(payload: Any) -> Any:
    """Bentra lists a sensitive output without its value; this makes sure no tool output has
    one."""
    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        return payload
    results = [
        {k: v for k, v in output.items() if k != "value"}
        if isinstance(output, dict) and output.get("sensitive")
        else output
        for output in payload["results"]
    ]
    return {**payload, "results": results}


def _new_source(
    connection_type: str,
    connector_id: str | None,
    repository: str | None,
    ref: str | None,
    ref_type: Literal["branch", "tag"],
    directory: str,
) -> dict[str, Any] | None:
    """A new stack's source: whole for a repository stack, none for a CLI one."""
    if connection_type == "cli":
        if connector_id or repository or ref or directory:
            raise ToolError("A CLI stack has no repository: leave out the source arguments.")
        return None
    if not (connector_id and repository and ref):
        raise ToolError("Pass connector_id, repository and ref, or connection_type=cli.")
    return StackSource(
        connector_id=connector_id,
        repository=repository,
        ref=ref,
        ref_type=ref_type,
        directory=directory,
    ).to_body()


def _place(target: str | None) -> str | None:
    """Where a state goes, as the API names it: "" is Bentra."""
    return "" if target is not None and target.lower() == "bentra" else target


def build(client: BentraClient) -> list[ToolSpec]:
    def stack(stack_id: str) -> str:
        return f"stacks/{uid(stack_id, 'stack_id')}/"

    def plan(stack_id: str, plan_id: str) -> str:
        return f"{stack(stack_id)}plans/{uid(plan_id, 'plan_id')}/"

    def backend(backend_id: str) -> str:
        return f"state-backends/{uid(backend_id, 'backend_id')}/"

    # -- stacks ----------------------------------------------------------------------

    async def list_stacks(
        status: StackStatus | None = None,
        workspace: Annotated[str | None, Field(description="Only this workspace (slug).")] = None,
        tags: Annotated[
            list[str] | None, Field(description='A stack must carry every one, e.g. ["env:prod"].')
        ] = None,
        project: Annotated[
            str | None,
            Field(description='Only this project\'s (UUID, list_projects), or "none".'),
        ] = None,
        query: Annotated[str, Field(description="Search name, description and tags.")] = "",
        page: Page = 1,
        page_size: PageSize = 25,
        org: Org = None,
    ) -> dict[str, Any]:
        """Stacks you can see (those of your workspaces), newest first: status, engine,
        workspace, project, tags, `state_managed`, `resource_count`.
        Paginated (`count`, `next`, `results`)."""
        return await client.get(
            org,
            "stacks/",
            status=status,
            workspace=workspace,
            tag=tags or None,
            project=uid(project, "project") if project and project != "none" else project,
            q=query or None,
            page=page,
            page_size=page_size,
        )

    async def get_stack(stack_id: StackId, org: Org = None) -> dict[str, Any]:
        """One stack: settings, status, engine and version, `connection_type` (`vcs`: runs from
        its repository; `cli`: from the engine's CLI), `source` (connector, repository, branch
        or tag, directory; null for a CLI stack), runner pool, where its state lives (`state`:
        Bentra-managed with its serial, or a state backend and key), `auto_apply`, attached
        `collections`, `latest_run` and `created_by`."""
        return await client.get(org, stack(stack_id))

    async def create_stack(
        workspace: Annotated[str, Field(description="The workspace (slug) the stack belongs to.")],
        name: Annotated[
            str,
            Field(
                min_length=1,
                max_length=100,
                description="Letters, digits, spaces, `.`, `_` and `-`; starts with a letter "
                "or digit.",
            ),
        ],
        engine: Literal["opentofu", "terraform"],
        engine_version: Annotated[
            str,
            Field(description='Exact release, e.g. "1.8.5" (Terraform up to 1.5.7).'),
        ],
        connection_type: Annotated[
            ConnectionType,
            Field(
                description="vcs: its code is in a repository (connector_id, repository and ref "
                "are required) and Bentra starts its runs. cli: no repository; people start its "
                "runs from the Terraform or OpenTofu CLI, with the code there."
            ),
        ] = "vcs",
        connector_id: Annotated[
            str | None, Field(description="The connector that reads the code (list_connectors).")
        ] = None,
        repository: Annotated[
            str | None,
            Field(description="The repository's https URL (list_repositories gives `html_url`)."),
        ] = None,
        ref: Annotated[
            str | None, Field(description="The branch or tag (list_repository_refs).")
        ] = None,
        ref_type: Literal["branch", "tag"] = "branch",
        directory: Annotated[
            str, Field(description="The deployment root in the repository; empty = top level.")
        ] = "",
        cli_match_mode: CliMatchMode = None,
        description: Annotated[str, Field(max_length=2000)] = "",
        tags: Tags | None = None,
        variables: Annotated[
            list[StackVariable] | None,
            Field(description="Starting variables. " + CHAT_SAFETY_NOTE),
        ] = None,
        state_backend: Annotated[
            str | None,
            Field(
                description="A state backend's id or name (list_state_backends) to keep the "
                "state in your own storage: the organization's or this workspace's. Omit for "
                "Bentra-managed state. move_stack_state can change it later."
            ),
        ] = None,
        state_key: Annotated[
            str | None,
            Field(
                description="The stack's key in that backend, inside the organization's folder "
                "(`<prefix>/<organization id>/...`). Default: one per stack."
            ),
        ] = None,
        collections: Annotated[
            list[str] | None,
            Field(
                max_length=20,
                description="Variable collection UUIDs to attach (e.g. cloud settings).",
            ),
        ] = None,
        identity_provider_ids: Annotated[
            list[str] | None,
            Field(
                max_length=20,
                description="Identity providers the runs sign in to clouds with "
                "(list_identity_providers): for each cloud one, or one for the plan and one "
                "for the apply. They must be available to the stack's workspace and project. For "
                "a cloud without one, runs use any cloud credentials set as environment variables "
                "on the stack, such as ARM_*, AWS_* or GOOGLE_* in its variables or attached "
                "collections, and otherwise the runner's own identity.",
            ),
        ] = None,
        runner_pool_id: Annotated[
            str | None,
            Field(description="Runner pool to run on (list_runner_pools; org admins only)."),
        ] = None,
        auto_apply: Annotated[
            bool,
            Field(
                description="Apply and refresh without approval. A destroy always stops. true "
                "is refused (403 `scope_required`) with the token an AI agent signs in with: "
                "leave it false and ask the user to turn it on in Bentra."
            ),
        ] = False,
        project_id: Annotated[
            str | None, Field(description="Project to put it in (list_projects).")
        ] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Create a stack from a repository (the code at `directory` on `ref`, run with the
        given engine) or, with connection_type `cli`, one driven from the engine's CLI. Needs a
        workspace Admin or, in a project, its maintain or admin role (attaching `collections`:
        admin). Bentra packs the source before the first run. Queues nothing: start an operation
        next (run_stack_operation, usually `plan`). For a CLI stack the user copies its `cloud`
        block from the stack's Settings -> Version Control in Bentra and runs the engine in their
        own directory. A workflow can also create stacks with a `stack:` step
        (bentra://guides/infrastructure). Team plan and above. Confirm the source, name, state
        location and variables with the user first."""
        source = _new_source(connection_type, connector_id, repository, ref, ref_type, directory)
        if source is not None and cli_match_mode:
            raise ToolError("cli_match_mode needs connection_type=cli.")
        body: dict[str, Any] = {
            "workspace": workspace,
            "name": name,
            "engine": engine,
            "engine_version": engine_version,
            "description": description,
            "tags": tags or [],
            "variables": [v.model_dump() for v in variables or []],
            "collections": [uid(c, "collection id") for c in collections or []],
            "auto_apply": auto_apply,
        }
        if source is None:
            body["connection_type"] = "cli"
        else:
            body["source"] = source
        if cli_match_mode:
            body["cli_match_mode"] = cli_match_mode
        if state_backend:
            body["state_backend"] = state_backend
        if state_key:
            body["state_key"] = state_key
        if identity_provider_ids:
            body["identity_providers"] = [
                uid(p, "identity provider id") for p in identity_provider_ids
            ]
        if runner_pool_id:
            body["runner_pool"] = uid(runner_pool_id, "runner_pool_id")
        if project_id:
            body["project"] = uid(project_id, "project_id")
        return _without_secret_values(await client.post(org, "stacks/", body))

    async def update_stack(
        stack_id: StackId,
        name: Annotated[str | None, Field(min_length=1, max_length=100)] = None,
        description: Annotated[str | None, Field(max_length=2000)] = None,
        tags: Tags | None = None,
        engine_version: Annotated[
            str | None, Field(description='Exact release of the stack\'s engine, e.g. "1.8.5".')
        ] = None,
        source: Annotated[
            StackSource | None,
            Field(description="Where its code is. The whole source: it replaces the current one."),
        ] = None,
        connection_type: Annotated[
            ConnectionType | None,
            Field(
                description="cli: run it from the engine's CLI, which clears the source. vcs: run "
                "it from a repository; pass `source` too."
            ),
        ] = None,
        cli_match_mode: CliMatchMode = None,
        runner_pool_id: Annotated[
            str | None, Field(description="Runner pool to run on (list_runner_pools).")
        ] = None,
        use_default_runner_pool: Annotated[
            bool, Field(description="Clear the stack's pool: use the organization's default.")
        ] = False,
        project_id: Annotated[
            str | None, Field(description="Move it to this project (list_projects).")
        ] = None,
        remove_from_project: Annotated[
            bool, Field(description="Take it out of its project.")
        ] = False,
        auto_apply: Annotated[
            bool | None,
            Field(
                description="true: apply and refresh run without approval. false: they stop "
                "for approval. A destroy always stops for approval. true is refused with the "
                "token an AI agent signs in with; false works."
            ),
        ] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Change a stack's name, description, tags, project, runner pool, auto-apply, engine
        version, source or connection. Only what you pass changes, all or nothing. The engine
        never changes, and the state location only with move_stack_state.

        A new source, version or connection counts from the next run: other code can plan to
        destroy what the stack holds, so confirm it with the user and read the next plan with
        them. The source and connection can't change while a run is open (409
        `stack_has_open_runs`).

        Turning auto-apply **on** is refused (403 `scope_required`) with the token an AI agent
        signs in with, whatever the user's role, and nothing else in the call is saved. Ask
        the user to turn it on in Bentra (the stack's Settings -> General), or leave it off and
        approve each plan with approve_run. Turning it off works."""
        body: dict[str, Any] = {
            k: v
            for k, v in {
                "name": name,
                "description": description,
                "tags": tags,
                "engine_version": engine_version,
                "connection_type": connection_type,
                "cli_match_mode": cli_match_mode,
            }.items()
            if v is not None
        }
        if source is not None:
            body["source"] = source.to_body()
        if use_default_runner_pool:
            body["runner_pool"] = None
        elif runner_pool_id:
            body["runner_pool"] = uid(runner_pool_id, "runner_pool_id")
        if remove_from_project:
            body["project"] = None
        elif project_id:
            body["project"] = uid(project_id, "project_id")
        if auto_apply is not None:
            body["auto_apply"] = auto_apply
        if not body:
            raise ToolError("Pass at least one change.")
        return await client.patch(org, stack(stack_id), body)

    async def archive_stack(stack_id: StackId, org: Org = None) -> dict[str, Any]:
        """Retire a stack that holds no infrastructure: a destroyed one, or a new one that
        never had state. Refused (409 `not_archivable`) otherwise or while it has runs in
        progress. An archived stack takes no operations or changes. Confirm with the user."""
        return await client.post(org, stack(stack_id) + "archive/")

    async def run_stack_operation(
        stack_id: StackId,
        operation: Annotated[
            Operation,
            Field(
                description="validate; plan (review only); apply (plan, then apply after "
                "approval if anything changes); refresh (refresh-only plan, then apply after "
                "approval); destroy (destroy plan, then apply after approval, always)."
            ),
        ],
        org: Org = None,
    ) -> dict[str, Any]:
        """Queue an operation on a stack. Returns the queued run (`id`, `status`): follow it
        with get_run and get_run_logs. Runs of a stack start one at a time, oldest first.
        When an apply, refresh or destroy stops for approval (run status `needs_approval`),
        read the plan (list_stack_plans, get_stack_plan) and show the user what will change;
        only on their word approve it with approve_run on that run (reject_run discards it).
        A destroy plan is approved by a person in Bentra: give them the run's `url`.
        A CLI stack takes no operations here (409 `stack_is_cli`): its runs start from the CLI.
        apply and destroy change real infrastructure, and destroy deletes all of it: confirm
        with the user before queuing either."""
        return await client.post(org, stack(stack_id) + "operations/", {"operation": operation})

    async def list_stack_runs(
        stack_id: StackId, page: Page = 1, page_size: PageSize = 25, org: Org = None
    ) -> dict[str, Any]:
        """The stack's runs, newest first: `operation`, `status`, who queued it and timing.
        get_run has the steps; approve_run decides a run waiting at its apply step."""
        return await client.get(org, stack(stack_id) + "runs/", page=page, page_size=page_size)

    # -- plans and inventory -------------------------------------------------------------

    async def list_stack_plans(
        stack_id: StackId,
        status: Annotated[
            Literal["pending", "approved", "applied", "discarded", "expired", "superseded"] | None,
            Field(description="Only plans in this state."),
        ] = None,
        page: Page = 1,
        page_size: PageSize = 25,
        org: Org = None,
    ) -> dict[str, Any]:
        """The stack's saved plans, newest first: `status`, counts (`add`, `change`,
        `destroy`, `replace`), `destroy_plan`, `refresh_only`, `expires_at` (72 hours after
        the plan) and its `run_id`. A pending plan is approved with approve_run on its run."""
        return await client.get(
            org, stack(stack_id) + "plans/", status=status, page=page, page_size=page_size
        )

    async def get_stack_plan(stack_id: StackId, plan_id: PlanId, org: Org = None) -> dict[str, Any]:
        """One plan's summary, `change_count` and the first `changes` (resource `address`,
        `type`, `name`, `actions`), deletes and replacements first. When `change_count` is
        higher than the changes listed, read the rest with list_stack_plan_changes. No attribute
        values, never the plan file. Show this to the user before they approve the run, and say
        so if you show only part of it."""
        return await client.get(org, plan(stack_id, plan_id))

    async def list_stack_plan_changes(
        stack_id: StackId,
        plan_id: PlanId,
        page: Page = 1,
        page_size: PageSize = 100,
        org: Org = None,
    ) -> dict[str, Any]:
        """Every change of a plan, paged (`count`, `next`, `results`), deletes and replacements
        first: resource `address`, `type`, `name` and `actions`. No attribute values."""
        return await client.get(
            org, plan(stack_id, plan_id) + "changes/", page=page, page_size=page_size
        )

    async def list_stack_resources(
        stack_id: StackId,
        query: Annotated[str, Field(description="Search address and type.")] = "",
        type: Annotated[str, Field(description="Only this exact resource type.")] = "",
        sort: Annotated[ResourceSort, Field(description="`-` in front: descending.")] = "address",
        page: Page = 1,
        page_size: PageSize = 100,
        org: Org = None,
    ) -> dict[str, Any]:
        """The resources in the stack's state as of its last run (address, mode, type, name,
        provider, module, index). `count` is how many match; `query`, `type` and `sort` work
        across every page. No attribute values are kept."""
        return await client.get(
            org,
            stack(stack_id) + "resources/",
            q=query or None,
            type=type or None,
            sort=sort if sort != "address" else None,
            page=page,
            page_size=page_size,
        )

    async def list_stack_outputs(
        stack_id: StackId,
        query: Annotated[str, Field(description="Search the name.")] = "",
        page: Page = 1,
        page_size: PageSize = 100,
        org: Org = None,
    ) -> dict[str, Any]:
        """The stack's root module outputs by name. A sensitive output has `sensitive: true`
        and no `value`."""
        return _without_sensitive_values(
            await client.get(
                org,
                stack(stack_id) + "outputs/",
                q=query or None,
                page=page,
                page_size=page_size,
            )
        )

    async def list_stack_state_versions(
        stack_id: StackId, page: Page = 1, page_size: PageSize = 25, org: Org = None
    ) -> dict[str, Any]:
        """The history of a Bentra-managed stack's state, newest first: metadata only (`serial`,
        `lineage`, `size`, `sha256`, `source`, `resource_count`, `current`). A stack whose state
        moved to a state backend keeps the versions from before, none of them current; one that was
        always on a backend has none (409 `state_not_managed`). Downloading or rolling back state is
        not available to an agent: a stack admin, or someone with the write role or higher on its
        project, does it in Bentra."""
        return await client.get(
            org, stack(stack_id) + "state/versions/", page=page, page_size=page_size
        )

    async def get_stack_state_location(
        stack_id: StackId,
        target: Annotated[
            str | None,
            Field(
                description="Also say what a move would do: a state backend's id or name, or "
                "`bentra` for Bentra."
            ),
        ] = None,
        state_key: Annotated[
            str | None, Field(description="With a backend as `target`: the key there.")
        ] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Where a stack's state is kept (`state`), why it can't move now (`blocked`, null when
        it can) and the `last_move`. With `target`, what move_stack_state would do: the `key`
        runs would look at, whether the stack was there before (`former_key`), the Bentra
        version that would be current again, and whether auto-apply is switched off."""
        return await client.get(
            org,
            stack(stack_id) + "state/backend/",
            state_backend=_place(target),
            state_key=state_key or None,
        )

    async def move_stack_state(
        stack_id: StackId,
        target: Annotated[
            str,
            Field(
                min_length=1,
                description="A state backend's id or name (list_state_backends with "
                "`usable_in`), or `bentra` for Bentra.",
            ),
        ],
        state_key: Annotated[
            str | None,
            Field(
                description="The key in that backend, inside the organization's folder. Default: "
                "the one the stack had there before, else one per stack."
            ),
        ] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Change where a stack's state is kept: Bentra, or a state backend. **Nothing is
        copied**: runs look at the new place from now on, and without a state there the next
        plan creates every resource again. Someone copies the state file first; you can't.
        Before calling it, show the user get_stack_state_location with this `target` and get
        their confirmation that the state is (or will be) there. It switches auto-apply off;
        read the next plan (get_stack_plan, `state_warning`) with the user before anything is
        applied. Back to Bentra, its last version is current again, without later changes.
        Needs the stack's admin role or its project's maintain role. 409 while a run is open."""
        body: dict[str, Any] = {"state_backend": _place(target) or None}
        if state_key:
            body["state_key"] = state_key
        return await client.put(org, stack(stack_id) + "state/backend/", body)

    # -- variables and collections -------------------------------------------------------

    async def list_stack_variables(
        stack_id: StackId, page: Page = 1, page_size: PageSize = 100, org: Org = None
    ) -> dict[str, Any]:
        """The stack's own variables by category and key. A secret's `value` is always
        null. Collection variables are listed with list_stack_collections."""
        return _without_secret_values(
            await client.get(org, stack(stack_id) + "variables/", page=page, page_size=page_size)
        )

    async def set_stack_variable(
        stack_id: StackId,
        key: Annotated[str, Field(min_length=1, max_length=255)],
        value: Annotated[str, Field(description="The value. " + CHAT_SAFETY_NOTE)],
        category: Category = "terraform",
        is_secret: bool = False,
        hcl: Annotated[
            bool, Field(description="Parse the value as HCL (lists, maps, numbers).")
        ] = False,
        org: Org = None,
    ) -> dict[str, Any]:
        """Add a stack variable, or replace the one with the same category and key. An `env`
        variable wins over a collection variable of the same name. Applies to the stack's
        next run."""
        body = {
            "key": key,
            "value": value,
            "category": category,
            "is_secret": is_secret,
            "hcl": hcl,
        }
        return _without_secret_values(await client.post(org, stack(stack_id) + "variables/", body))

    async def update_stack_variable(
        stack_id: StackId,
        variable_id: VariableId,
        value: Annotated[str | None, Field(description="New value. " + CHAT_SAFETY_NOTE)] = None,
        is_secret: bool | None = None,
        hcl: bool | None = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Change a stack variable's value, secrecy or HCL flag (its key and category are
        fixed). A secret keeps its value when none is sent, and needs a new value to stop
        being secret."""
        body = {
            k: v
            for k, v in {"value": value, "is_secret": is_secret, "hcl": hcl}.items()
            if v is not None
        }
        if not body:
            raise ToolError("Pass at least one of value, is_secret or hcl.")
        url = f"{stack(stack_id)}variables/{uid(variable_id, 'variable_id')}/"
        return _without_secret_values(await client.patch(org, url, body))

    async def delete_stack_variable(
        stack_id: StackId, variable_id: VariableId, org: Org = None
    ) -> dict[str, Any]:
        """Delete a stack variable (and its secret value). The stack's next run no longer
        gets it."""
        return await client.delete(
            org, f"{stack(stack_id)}variables/{uid(variable_id, 'variable_id')}/"
        )

    async def list_stack_collections(stack_id: StackId, org: Org = None) -> dict[str, Any]:
        """Variable collections attached to the stack, in attach order (a later one wins a
        name). Their variables reach the stack's runs as environment variables."""
        return await client.get(org, stack(stack_id) + "collections/", page_size=100)

    async def attach_stack_collection(
        stack_id: StackId, collection_id: CollectionId, org: Org = None
    ) -> dict[str, Any]:
        """Attach a variable collection to the stack (at most 20): the usual way to give
        its runs cloud settings or credentials as environment variables, kept and filled
        in Bentra, never in chat. The collection must be usable in the stack's
        workspace (list_variable_collections)."""
        return await client.post(
            org,
            stack(stack_id) + "collections/",
            {"collection_id": uid(collection_id, "collection_id")},
        )

    async def detach_stack_collection(
        stack_id: StackId, collection_id: CollectionId, org: Org = None
    ) -> dict[str, Any]:
        """Detach a variable collection from the stack. Its next run no longer gets those
        variables, which can break a plan or apply that needs them."""
        return await client.delete(
            org, f"{stack(stack_id)}collections/{uid(collection_id, 'collection_id')}/"
        )

    # -- roles ---------------------------------------------------------------------------

    async def list_stack_permissions(
        stack_id: StackId, page: Page = 1, page_size: PageSize = 100, org: Org = None
    ) -> dict[str, Any]:
        """Who holds a role on the stack, paged (`count`, `next`, `results`): each grant's `id`,
        `role` (admin or editor) and `principal` (a user with email, or a group with name). The
        workspace's Admins are admins without a grant. Roles on the stack's project count too and
        aren't listed here (list_project_grants); everyone else in the workspace can only read
        the stack."""
        return await client.get(
            org, stack(stack_id) + "permissions/", page=page, page_size=page_size
        )

    async def set_stack_permission(
        stack_id: StackId,
        role: StackRole,
        user_id: Annotated[
            str | None, Field(description="A workspace member's user id (list_workspace_members).")
        ] = None,
        group_id: Annotated[
            str | None, Field(description="A group with access to the workspace (list_groups).")
        ] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Give a user or a group a role on the stack, replacing any role they had. Pass
        exactly one of user_id or group_id. Needs the stack's admin role. Confirm with the
        user."""
        if (user_id is None) == (group_id is None):
            raise ToolError("Pass exactly one of user_id or group_id.")
        principal = (
            {"type": "user", "id": user_id}
            if user_id is not None
            else {"type": "group", "id": uid(group_id, "group_id")}
        )
        return await client.post(
            org, stack(stack_id) + "permissions/", {"role": role, "principal": principal}
        )

    async def remove_stack_permission(
        stack_id: StackId,
        grant_id: Annotated[str, Field(description="The grant's `id` (list_stack_permissions).")],
        org: Org = None,
    ) -> dict[str, Any]:
        """Take a role on the stack away. Needs the stack's admin role. Confirm with the
        user."""
        return await client.delete(
            org, f"{stack(stack_id)}permissions/{uid(grant_id, 'grant_id')}/"
        )

    # -- cloud identities ----------------------------------------------------------------

    async def list_stack_identities(stack_id: StackId, org: Org = None) -> dict[str, Any]:
        """How the stack's next run signs in to each cloud: the selected `provider`, or one for
        the plan and one for the apply (`slot`), and per setting the value, the environment
        variable that overrides it and where the value comes from. `missing_phase`: the cloud has
        no provider for that phase, so a run that needs it fails. `problem`: why it can't sign in.
        Secret values are never returned; people who only read the stack see names. Change it with
        select_stack_identity_provider / clear_stack_identity_provider."""
        return await client.get(org, stack(stack_id) + "identities/", page_size=100)

    # -- state backends ------------------------------------------------------------------

    async def list_state_backends(
        query: Annotated[str, Field(description="Search the name.")] = "",
        backend_type: Annotated[BackendType | None, Field(description="Only this type.")] = None,
        workspace: Annotated[
            str | None, Field(description="Only the ones that belong to this workspace (slug).")
        ] = None,
        usable_in: Annotated[
            str | None,
            Field(
                description="Only what stacks of this workspace (slug) can use: the "
                "organization's and the workspace's own."
            ),
        ] = None,
        page: Page = 1,
        page_size: PageSize = 100,
        org: Org = None,
    ) -> dict[str, Any]:
        """State backends (your own Azure Storage, S3 or GCS) by name, each with `config`,
        `stack_count` and `workspace` (null: the whole organization's). They hold settings only, no
        credentials."""
        return await client.get(
            org,
            "state-backends/",
            q=query or None,
            type=backend_type,
            workspace=workspace,
            usable_in=usable_in,
            page=page,
            page_size=page_size,
        )

    async def get_state_backend(backend_id: BackendId, org: Org = None) -> dict[str, Any]:
        """One state backend: name, type, `workspace`, `config` and how many stacks use it."""
        return await client.get(org, backend(backend_id))

    async def create_state_backend(
        name: Annotated[str, Field(min_length=1, max_length=100)],
        backend_type: Annotated[BackendType, Field(description="azurerm, s3 or gcs.")],
        config: BackendConfig,
        workspace: Annotated[
            str | None,
            Field(
                description="Slug: only this workspace's stacks can use it. Omit for the whole "
                "organization. Not the default workspace, and it can't change later."
            ),
        ] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Add a state backend: your own storage stacks can keep their state in (Bentra then never
        stores, reads or versions that state). Bentra stores only non-secret settings: never pass
        keys, passwords, access keys, SAS tokens or client secrets (refused with
        `credential_not_allowed`). The engine signs in with the identity provider the stack selects
        for that cloud (preferred), else the stack's `env` variables and collections, else the
        runner's own identity. Organization owners and admins, or with `workspace` that workspace's
        Admins."""
        body: dict[str, Any] = {"name": name, "type": backend_type, "config": config}
        if workspace:
            body["workspace"] = workspace
        return await client.post(org, "state-backends/", body)

    async def update_state_backend(
        backend_id: BackendId,
        name: Annotated[str | None, Field(min_length=1, max_length=100)] = None,
        backend_type: Annotated[
            BackendType | None, Field(description="azurerm, s3 or gcs.")
        ] = None,
        config: Annotated[
            dict[str, str | bool] | None,
            Field(description="The whole config (replaces it); settings only, no credentials."),
        ] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Rename a state backend or change its settings. While stacks use it, its type and
        location (account, container, bucket, region) can't change; a prefix can (existing
        stacks keep their key). Never pass credentials: Bentra stores settings only."""
        body = {
            k: v
            for k, v in {"name": name, "type": backend_type, "config": config}.items()
            if v is not None
        }
        if not body:
            raise ToolError("Pass at least one of name, backend_type or config.")
        return await client.patch(org, backend(backend_id), body)

    async def delete_state_backend(backend_id: BackendId, org: Org = None) -> dict[str, Any]:
        """Delete a state backend no stack uses (archived stacks count; 409 `backend_in_use`
        otherwise). The state in that storage is untouched."""
        return await client.delete(org, backend(backend_id))

    return [
        read(list_stacks),
        read(get_stack),
        write(create_stack),
        write(update_stack, idempotent=True),
        destructive(archive_stack, idempotent=True),
        destructive(run_stack_operation),
        read(list_stack_runs),
        read(list_stack_plans),
        read(get_stack_plan),
        read(list_stack_plan_changes),
        read(list_stack_resources),
        read(list_stack_outputs),
        read(list_stack_state_versions),
        read(get_stack_state_location),
        destructive(move_stack_state, idempotent=True),
        read(list_stack_variables),
        write(set_stack_variable, idempotent=True),
        write(update_stack_variable, idempotent=True),
        destructive(delete_stack_variable, idempotent=True),
        read(list_stack_collections),
        write(attach_stack_collection),
        destructive(detach_stack_collection, idempotent=True),
        read(list_stack_identities),
        read(list_stack_permissions),
        write(set_stack_permission, idempotent=True),
        destructive(remove_stack_permission, idempotent=True),
        read(list_state_backends),
        read(get_state_backend),
        write(create_state_backend),
        write(update_state_backend, idempotent=True),
        destructive(delete_state_backend, idempotent=True),
    ]
