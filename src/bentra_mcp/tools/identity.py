"""Cloud identity providers: how stacks sign in to a cloud without a stored secret. A provider is
defined once (organization-wide or for one workspace), limited to places if needed, and selected
per cloud on a stack. Bentra decides who may do what: organization admins manage every provider,
a workspace's Admins their workspace's, and write access to a stack selects one."""

from typing import Annotated, Any, Literal

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ..client import BentraClient
from . import Org, ToolSpec, destructive, read, uid, write

ProviderId = Annotated[str, Field(description="Identity provider UUID (list_identity_providers).")]
StackId = Annotated[str, Field(description="Stack UUID (list_stacks).")]
Page = Annotated[int, Field(ge=1)]
PageSize = Annotated[int, Field(ge=1, le=100)]
Cloud = Annotated[
    Literal["azure", "aws", "gcp", "oidc"],
    Field(description="azure, aws, gcp, or oidc (the bare token, for anything else)."),
]
Mode = Annotated[
    Literal["bentra", "runner"],
    Field(
        description="bentra: each run gets a 10-minute Bentra-issued OIDC token that the runner "
        "exchanges with the cloud (the cloud trusts Bentra's issuer). runner: the runner's own "
        "managed or workload identity; Bentra issues nothing (not for oidc)."
    ),
]
Phase = Annotated[
    Literal["both", "plan", "apply"],
    Field(
        description="What it signs in: both, or only the plan or the apply, so a plan can have "
        "a read-only role."
    ),
]
Config = Annotated[
    dict[str, str],
    Field(
        description="The whole set of settings (nothing is merged): identifiers only, never a "
        "secret. azure: tenant_id, client_id (required), subscription_id. aws: role_arn "
        "(required), session_name, region. gcp: workload_identity_provider (required), "
        "service_account. oidc: env (the variable the runner exports the token as); its audience "
        "is required. Mode runner: all optional hints."
    ),
]
Audience = Annotated[
    str | None,
    Field(max_length=512, description='Replaces the cloud\'s default audience; "" goes back.'),
]
Slugs = Annotated[list[str] | None, Field(description="Workspace slugs (list_workspaces).")]
ProjectIds = Annotated[list[str] | None, Field(description="Project UUIDs (list_projects).")]
StackIds = Annotated[list[str] | None, Field(description="Stack UUIDs (list_stacks).")]
Detach = Annotated[
    bool,
    Field(
        description="Take it off the stacks that would lose it. Their next runs no longer sign in "
        "with it: only after the user agreed to every stack the refused call listed."
    ),
]


def _places(
    workspaces: list[str] | None, projects: list[str] | None, stacks: list[str] | None
) -> dict[str, list[str]]:
    return {
        "workspaces": list(workspaces or []),
        "projects": [uid(value, "project_ids") for value in projects or []],
        "stacks": [uid(value, "stack_ids") for value in stacks or []],
    }


def _provider(provider_id: str) -> str:
    return f"identity-providers/{uid(provider_id, 'provider_id')}/"


def _selection(stack_id: str) -> str:
    return f"stacks/{uid(stack_id, 'stack_id')}/identity-providers/"


def build(client: BentraClient) -> list[ToolSpec]:
    return [*_provider_tools(client), *_availability_tools(client), *_stack_tools(client)]


def _provider_tools(client: BentraClient) -> list[ToolSpec]:
    async def list_identity_providers(
        workspace: Annotated[
            str | None, Field(description="Only the ones that belong to this workspace (slug).")
        ] = None,
        cloud: Cloud | None = None,
        query: Annotated[str, Field(description="Search the name.")] = "",
        page: Page = 1,
        page_size: PageSize = 100,
        org: Org = None,
    ) -> dict[str, Any]:
        """Cloud identity providers by name: all of them for organization admins, else those the
        stacks of your workspaces can use. `config` and `audience` are null unless you
        manage the provider, or are a workspace Admin and it is organization-wide and not
        limited. People with only a Write or Read role always get null."""
        return await client.get(
            org,
            "identity-providers/",
            workspace=workspace,
            cloud=cloud,
            q=query or None,
            page=page,
            page_size=page_size,
        )

    async def get_identity_provider(provider_id: ProviderId, org: Org = None) -> dict[str, Any]:
        """One identity provider: cloud, mode, phase, settings, the workspace it belongs to (null:
        organization-wide), and whether it is limited. People who manage it also get
        `availability`: the workspaces, projects and stacks it is limited to. A workspace
        with projects or stacks listed inside it means those only."""
        provider = await client.get(org, _provider(provider_id))
        if not provider.get("can_manage"):
            return provider
        places = await client.get(org, _provider(provider_id) + "availability/")
        return {**provider, "availability": places}

    async def create_identity_provider(
        name: Annotated[str, Field(min_length=1, max_length=100)],
        cloud: Cloud,
        config: Config,
        mode: Mode = "bentra",
        phase: Phase = "both",
        audience: Audience = None,
        workspace: Annotated[
            str | None,
            Field(
                description="Slug of the workspace it belongs to. Omit for the whole organization "
                "(organization admins only). Fixed once created."
            ),
        ] = None,
        limited: Annotated[
            bool, Field(description="Only the places listed below may select it.")
        ] = False,
        workspaces: Slugs = None,
        project_ids: ProjectIds = None,
        stack_ids: StackIds = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Create a cloud identity provider. Only identifiers go here (tenant, client and
        subscription ids, a role ARN, a provider path): never a secret, key, password or token
        (refused with `credential_not_allowed`). Organization admins, or a workspace's Admins with
        `workspace`. In mode bentra the user must also create the trust in the cloud
        (get_trust_subjects). It signs nothing in until a stack selects it
        (select_stack_identity_provider). Confirm with the user first."""
        places = _places(workspaces, project_ids, stack_ids)
        if any(places.values()) and not limited:
            raise ToolError("Pass limited=true to limit it to workspaces, projects or stacks.")
        body: dict[str, Any] = {
            "name": name,
            "cloud": cloud,
            "mode": mode,
            "phase": phase,
            "config": config,
        }
        if audience:
            body["audience"] = audience
        if workspace:
            body["workspace"] = workspace
        if limited:
            body["availability"] = {"limited": True, **places}
        return await client.post(org, "identity-providers/", body)

    async def update_identity_provider(
        provider_id: ProviderId,
        name: Annotated[str | None, Field(min_length=1, max_length=100)] = None,
        config: Config | None = None,
        mode: Mode | None = None,
        phase: Phase | None = None,
        audience: Audience = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Change an identity provider; every stack that selects it uses the new settings from
        its next run. The cloud and the workspace never change. `phase` can't change while a stack
        selects it: a conflict names those stacks, which have to clear it first
        (clear_stack_identity_provider). A new phase also needs a new trust in the cloud
        (get_trust_subjects). Confirm with the user first."""
        changes = {
            "name": name,
            "config": config,
            "mode": mode,
            "phase": phase,
            "audience": audience,
        }
        body = {key: value for key, value in changes.items() if value is not None}
        if not body:
            raise ToolError("Pass at least one of name, config, mode, phase or audience.")
        return await client.patch(org, _provider(provider_id), body)

    async def delete_identity_provider(
        provider_id: ProviderId, detach: Detach = False, org: Org = None
    ) -> dict[str, Any]:
        """Delete an identity provider. While stacks select it this is refused with a conflict
        that names them, unless `detach`. Also remove the trust in the cloud. Confirm with the
        user first."""
        params = {"detach": "true"} if detach else {}
        return await client.delete(org, _provider(provider_id), **params)

    return [
        read(list_identity_providers),
        read(get_identity_provider),
        write(create_identity_provider),
        write(update_identity_provider, idempotent=True),
        destructive(delete_identity_provider, idempotent=True),
    ]


def _availability_tools(client: BentraClient) -> list[ToolSpec]:
    async def set_identity_provider_availability(
        provider_id: ProviderId,
        limited: Annotated[
            bool,
            Field(
                description="false: every stack in its scope may select it. true: only those in "
                "the places listed."
            ),
        ],
        workspaces: Slugs = None,
        project_ids: ProjectIds = None,
        stack_ids: StackIds = None,
        detach: Detach = False,
        org: Org = None,
    ) -> dict[str, Any]:
        """Choose which stacks may select an identity provider: the whole list each time, which
        replaces the current one (get_identity_provider shows it). A workspace alone means all its
        stacks; projects and stacks narrow it, and each needs its workspace in the list (not for
        a workspace's own provider). Refused with a conflict that
        names the stacks that would lose it, unless `detach`. Confirm with the user first."""
        places = _places(workspaces, project_ids, stack_ids)
        if any(places.values()) and not limited:
            raise ToolError("Pass limited=true to limit it to workspaces, projects or stacks.")
        body: dict[str, Any] = {"limited": limited}
        if limited:
            body |= places
        if detach:
            body["detach"] = True
        return await client.put(org, _provider(provider_id) + "availability/", body)

    async def get_trust_subjects(
        scope: Literal["organization", "workspace", "project", "stack"],
        id: Annotated[
            str | None,
            Field(
                description="The workspace's slug, or the project's or stack's UUID; `none` with "
                "scope project for the stacks without a project. Not for organization."
            ),
        ] = None,
        workspace: Annotated[
            str | None, Field(description="Workspace slug, only for project `none`.")
        ] = None,
        phase: Phase = "both",
        org: Org = None,
    ) -> dict[str, Any]:
        """What a cloud's trust policy has to accept: `issuer` and `subject`, with `names` for
        the ids in it. `match` is `exact` for a stack, else `pattern` (ends in * or *:plan /
        *:apply). Use the provider's own `phase`. AWS and Google Cloud take patterns; Azure
        matches exact subjects only, one federated credential per stack and phase. A pattern for
        both phases also accepts plan and apply tokens. Show the names, but the trust takes the
        ids. For a limited provider trust only its places (get_identity_provider, `availability`),
        one subject each, never its whole workspace or organization. For people who manage
        identity providers there."""
        if scope != "organization" and not id:
            raise ToolError(f"Pass `id`: the {scope} to trust.")
        if scope == "project" and id == "none" and not workspace:
            raise ToolError("Pass `workspace` with project `none`.")
        target = id
        if scope == "stack" or (scope == "project" and id != "none"):
            target = uid(str(id), "id")
        return await client.get(
            org,
            "identity-providers/subjects/",
            scope=scope,
            id=target if scope != "organization" else None,
            workspace=workspace,
            phase=phase,
        )

    return [
        destructive(set_identity_provider_availability, idempotent=True),
        read(get_trust_subjects),
    ]


def _stack_tools(client: BentraClient) -> list[ToolSpec]:
    async def list_stack_identity_options(
        stack_id: StackId,
        cloud: Cloud | None = None,
        phase: Phase | None = None,
        query: Annotated[str, Field(description="Search the name.")] = "",
        page: Page = 1,
        page_size: PageSize = 100,
        org: Org = None,
    ) -> dict[str, Any]:
        """The identity providers a stack may select, with `selected` and `slot` (both, plan or
        apply) on the ones it did."""
        return await client.get(
            org,
            _selection(stack_id),
            cloud=cloud,
            phase=phase,
            q=query or None,
            page=page,
            page_size=page_size,
        )

    async def select_stack_identity_provider(
        stack_id: StackId, cloud: Cloud, provider_id: ProviderId, org: Org = None
    ) -> dict[str, Any]:
        """Have a stack's runs sign in to a cloud with a provider (list_stack_identity_options).
        It fills the slot of the provider's phase: one for both replaces separate plan and apply
        providers, and a plan or apply one replaces one for both, so a stack that gets only one of
        them can't sign in for the other until it has that too. Counts from the next attempt a
        runner claims, a run waiting for approval included. Needs write access to the stack.
        Confirm with the user first."""
        return await client.put(
            org, f"{_selection(stack_id)}{cloud}/", {"provider": uid(provider_id, "provider_id")}
        )

    async def clear_stack_identity_provider(
        stack_id: StackId,
        cloud: Cloud,
        phase: Annotated[
            Literal["plan", "apply"] | None,
            Field(description="Only this slot. Omit to clear the cloud."),
        ] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Take a cloud's identity provider off a stack: its next runs no longer sign in that way,
        and a run waiting to apply its plan can fail. The provider itself stays. Confirm with the
        user first."""
        params = {"phase": phase} if phase else {}
        return await client.delete(org, f"{_selection(stack_id)}{cloud}/", **params)

    return [
        read(list_stack_identity_options),
        write(select_stack_identity_provider, idempotent=True),
        destructive(clear_stack_identity_provider, idempotent=True),
    ]
