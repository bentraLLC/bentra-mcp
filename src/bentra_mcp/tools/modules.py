"""The organization's module registry: reusable, versioned packages of actions that workflow
steps call. Modules are written in a repository, registered here, and published as immutable
versions; connections hold the credentials a module runs with."""

from typing import Annotated, Any, Literal

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ..client import BentraClient
from . import Org, ToolSpec, destructive, read, uid, write

ModuleId = Annotated[str, Field(description="Module UUID (the `id` from list_modules).")]
ConnectionId = Annotated[
    str, Field(description="Connection UUID (the `id` from list_module_connections).")
]
ConnectorId = Annotated[str, Field(description="Connector UUID (the `id` from list_connectors).")]
Version = Annotated[
    str,
    Field(
        pattern=r"^\d+\.\d+\.\d+(-[0-9A-Za-z.-]+)?$",
        description='Exact version, MAJOR.MINOR.PATCH, e.g. "1.2.0" or "1.2.0-rc.1".',
    ),
]
Repository = Annotated[str, Field(description="Repository as owner/name (list_repositories).")]
Ref = Annotated[str, Field(description="Branch or tag name (list_repository_refs).")]
RefType = Literal["branch", "tag"]
WorkingDirectory = Annotated[
    str,
    Field(
        description="The working directory: the folder holding module.yaml, e.g. "
        '"path/to/module"; "" for the repository root. Bentra reads only this '
        "folder and what is nested in it."
    ),
]
Category = Literal[
    "infrastructure",
    "cloud",
    "data",
    "deployment",
    "security",
    "monitoring",
    "notifications",
    "internal",
    "other",
]


def _present(**values: Any) -> dict[str, Any]:
    return {key: value for key, value in values.items() if value is not None}


def build(client: BentraClient) -> list[ToolSpec]:
    def module(module_id: str) -> str:
        return f"modules/{uid(module_id, 'module_id')}/"

    def connection(connection_id: str) -> str:
        return f"module-connections/{uid(connection_id, 'connection_id')}/"

    # -- discovery -------------------------------------------------------------------

    async def list_modules(
        query: Annotated[str, Field(description="Search name and description.")] = "",
        category: Category | None = None,
        state: Annotated[
            Literal["valid", "invalid", "unreachable", "unknown"] | None,
            Field(description="Filter by the source's validation state."),
        ] = None,
        status: Literal["active", "archived", "all"] = "active",
        page: Annotated[int, Field(ge=1)] = 1,
        org: Org = None,
    ) -> dict[str, Any]:
        """Modules in the organization's registry. `active_version` is null until a version is
        published. `source` says where the module is read from and what the last refresh saw:
        `validation_state`, `issues`, and `unpublished_changes` (the source differs from the
        latest version)."""
        return await client.get(
            org,
            "modules/",
            q=query or None,
            category=category,
            state=state,
            status=status,
            page=page,
        )

    async def get_module(module_id: ModuleId, org: Org = None) -> dict[str, Any]:
        """One module: details, source state and latest version. Reading never contacts the
        repository; call refresh_module to re-read the source."""
        return await client.get(org, module(module_id))

    async def list_module_versions(module_id: ModuleId, org: Org = None) -> dict[str, Any]:
        """Published versions, highest first. `status` is published, deprecated (still runs,
        avoid for new workflows) or revoked (can't be used)."""
        return await client.get(org, module(module_id) + "versions/", page_size=100)

    async def get_module_version(
        module_id: ModuleId, version: Version, org: Org = None
    ) -> dict[str, Any]:
        """One published version: its actions, connection fields, README, manifest, commit and
        package sha256."""
        return await client.get(org, f"{module(module_id)}versions/{version}/")

    async def get_module_action(
        module_id: ModuleId,
        version: Version,
        action: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*$")],
        org: Org = None,
    ) -> dict[str, Any]:
        """One action's description and its `inputs` and `outputs` JSON Schemas. Read this
        before writing a workflow step that calls the action."""
        return await client.get(org, f"{module(module_id)}versions/{version}/actions/{action}/")

    # -- registration and source -------------------------------------------------------

    async def inspect_module_source(
        connector_id: ConnectorId,
        repository: Repository,
        ref: Ref,
        working_directory: WorkingDirectory,
        ref_type: RefType = "branch",
        org: Org = None,
    ) -> dict[str, Any]:
        """Read one module folder at a branch or tag, exactly as register_module would: its
        manifest, `actions` (with inputs and outputs), `readme`, `files` and `issues` (file,
        line, message, hint). Bentra reads only the working directory and what is nested in
        it. `registered_as` names the module already registered from this folder. Registers
        nothing."""
        body = {
            "connector_id": uid(connector_id, "connector_id"),
            "repository": repository,
            "ref": ref,
            "ref_type": ref_type,
            "working_directory": working_directory,
        }
        return await client.post(org, "modules/inspect/", body)

    async def register_module(
        connector_id: ConnectorId,
        repository: Repository,
        ref: Ref,
        working_directory: WorkingDirectory,
        ref_type: RefType = "branch",
        org: Org = None,
    ) -> dict[str, Any]:
        """Add a module to the registry from its working directory. Its name, display name,
        description, category and icon all come from module.yaml (change them there, then
        refresh_module); the name never changes. Fails with `issues` if the source isn't
        valid. Registering releases the version module.yaml declares (`version:`);
        later versions are released when version changes there."""
        body = {
            "connector_id": uid(connector_id, "connector_id"),
            "repository": repository,
            "ref": ref,
            "ref_type": ref_type,
            "working_directory": working_directory,
        }
        return await client.post(org, "modules/", body)

    async def update_module(
        module_id: ModuleId,
        status: Annotated[
            Literal["active", "archived"],
            Field(description="archived hides it from the registry; pinned versions keep working."),
        ],
        org: Org = None,
    ) -> dict[str, Any]:
        """Archive or restore a module. Its display name, description, category and icon come
        from module.yaml: edit them there and call refresh_module."""
        return await client.patch(org, module(module_id), {"status": status})

    async def update_module_source(
        module_id: ModuleId,
        connector_id: ConnectorId | None = None,
        repository: Repository | None = None,
        ref: Ref | None = None,
        ref_type: RefType | None = None,
        working_directory: WorkingDirectory | None = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Point a module at another connector, repository, branch, tag or folder, then
        re-read it. The manifest's name must still match the module's. Published versions are
        unaffected and nothing is published."""
        body = _present(
            connector_id=uid(connector_id, "connector_id") if connector_id else None,
            repository=repository,
            ref=ref,
            ref_type=ref_type,
            working_directory=working_directory,
        )
        if not body:
            raise ToolError("Pass at least one source field to change.")
        return await client.patch(org, module(module_id) + "source/", body)

    async def refresh_module(module_id: ModuleId, org: Org = None) -> dict[str, Any]:
        """Check for changes: re-read the module's source and record its commit and
        validation result (`source.validation_state`, `source.issues`, `source.version`).
        If module.yaml declares a version Bentra hasn't released, its release is queued:
        poll list_module_publications. A `version_not_bumped` warning means files changed
        but `version` didn't, so nothing was released."""
        return await client.post(org, module(module_id) + "refresh/")

    async def delete_module(module_id: ModuleId, org: Org = None) -> dict[str, Any]:
        """Delete a module with its versions and packages. Refused (409) while a workflow
        version pins one of its versions or it still has connections; archive it with
        update_module instead."""
        return await client.delete(org, module(module_id))

    # -- releases --------------------------------------------------------------------

    async def validate_module(module_id: ModuleId, org: Org = None) -> dict[str, Any]:
        """Run every release check on the current source without releasing. Returns a
        validation to poll with get_module_publication: `validated` with any warnings, or
        `failed` with `issues` to fix in the repository."""
        return await client.post(org, module(module_id) + "publications/", {"dry_run": True})

    async def set_active_module_version(
        module_id: ModuleId,
        version: Annotated[
            Version | None,
            Field(
                description="The version to make active. Omit to follow the newest release again."
            ),
        ] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Choose the module's active version: what the registry shows and new workflow
        steps use. A chosen version stays active through later releases; omit `version` to
        follow the newest release again. Workflows keep the exact versions they pin."""
        if version is None:
            return await client.post(org, module(module_id) + "follow-newest/")
        return await client.post(org, f"{module(module_id)}versions/{version}/activate/")

    async def get_module_publication(
        module_id: ModuleId,
        publication_id: Annotated[
            str, Field(description="The `id` from list_module_publications or validate_module.")
        ],
        org: Org = None,
    ) -> dict[str, Any]:
        """A release or validation: pending, running, published (released), validated or
        failed, with `trigger` (register, refresh, push, poll, validate), `issues` and
        `error`."""
        return await client.get(
            org, f"{module(module_id)}publications/{uid(publication_id, 'publication_id')}/"
        )

    async def list_module_publications(module_id: ModuleId, org: Org = None) -> dict[str, Any]:
        """Release history, newest first: every release and validation, failed ones
        included, with what triggered each."""
        return await client.get(org, module(module_id) + "publications/", page_size=100)

    async def set_module_version_status(
        module_id: ModuleId,
        version: Version,
        change: Annotated[
            Literal["deprecate", "undeprecate", "revoke"],
            Field(
                description="deprecate: still runs, warns. revoke: can no longer be pinned "
                "or run, and can't be undone."
            ),
        ],
        message: Annotated[str | None, Field(max_length=500)] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Deprecate, restore or revoke a published version. Revoking stops every workflow
        that pins it and is permanent: confirm with the user first."""
        return await client.post(
            org, f"{module(module_id)}versions/{version}/{change}/", _present(message=message)
        )

    # -- connections -------------------------------------------------------------------

    async def list_module_connections(
        module: Annotated[str | None, Field(description="Only this module's (its name).")] = None,
        workspace: Annotated[
            str | None, Field(description="Workspace slug: only what its workflows can use.")
        ] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Connections you maintain or can use. A connection holds the values for the fields
        a module declares; a workflow step names one in `module.connection`. `secrets` only
        says which secret fields are set, never their values."""
        return await client.get(
            org, "module-connections/", module=module, workspace=workspace, page_size=100
        )

    async def get_module_connection(connection_id: ConnectionId, org: Org = None) -> dict[str, Any]:
        """One connection: non-secret `config`, which secret fields are set, `complete` and
        `missing` (required fields without a value), and where it is shared."""
        return await client.get(org, connection(connection_id))

    async def validate_module_connection(
        connection_id: ConnectionId,
        version: Annotated[
            Version | None, Field(description="Check against this published version.")
        ] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Whether a connection has every field its module requires (`complete`, `missing`,
        `undeclared`)."""
        return await client.get(org, connection(connection_id) + "validate/", version=version)

    async def create_module_connection(
        module_id: ModuleId,
        name: Annotated[
            str,
            Field(
                pattern=r"^[a-z][a-z0-9-]{1,62}$",
                description="What workflow steps reference, e.g. production. "
                "Can't be changed later.",
            ),
        ],
        workspaces: Annotated[
            list[str], Field(description="Slugs of the workspaces whose workflows can use it.")
        ],
        config: Annotated[
            dict[str, Any] | None, Field(description="Values for the module's non-secret fields.")
        ] = None,
        display_name: Annotated[str | None, Field(max_length=100)] = None,
        description: Annotated[str | None, Field(max_length=500)] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Create a connection for a module (see its fields with get_module_version). Secret
        fields can't be set here: the result's `missing` lists them, and the user enters them
        in Bentra under Modules -> Connections. Never ask for a secret in chat."""
        body = _present(
            module_id=uid(module_id, "module_id"),
            name=name,
            workspaces=workspaces,
            config=config,
            display_name=display_name,
            description=description,
        )
        return await client.post(org, "module-connections/", body)

    async def update_module_connection(
        connection_id: ConnectionId,
        config: Annotated[
            dict[str, Any] | None,
            Field(description="Non-secret field values to change; null clears one."),
        ] = None,
        display_name: Annotated[str | None, Field(max_length=100)] = None,
        description: Annotated[str | None, Field(max_length=500)] = None,
        workspaces: Annotated[
            list[str] | None, Field(description="Replaces the workspaces that can use it.")
        ] = None,
        visibility: Annotated[
            Literal["selected_workspaces", "all_workspaces"] | None,
            Field(description="Owners and admins only."),
        ] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Change a connection's non-secret values, details or sharing. Secret values are set
        in Bentra. Fails (409, with blocking_workflows) if a workflow using it would lose
        access."""
        body = _present(
            config=config,
            display_name=display_name,
            description=description,
            workspaces=workspaces,
            visibility=visibility,
        )
        if not body:
            raise ToolError("Pass at least one field to change.")
        return await client.patch(org, connection(connection_id), body)

    async def delete_module_connection(
        connection_id: ConnectionId, org: Org = None
    ) -> dict[str, Any]:
        """Delete a connection and its stored secrets. Refused (409, with blocking_workflows)
        while a workflow's running version names it."""
        return await client.delete(org, connection(connection_id))

    return [
        read(list_modules),
        read(get_module),
        read(list_module_versions),
        read(get_module_version),
        read(get_module_action),
        write(inspect_module_source, idempotent=True),
        write(register_module),
        write(update_module, idempotent=True),
        write(update_module_source, idempotent=True),
        write(refresh_module, idempotent=True),
        destructive(delete_module, idempotent=True),
        write(validate_module),
        write(set_active_module_version, idempotent=True),
        read(get_module_publication),
        read(list_module_publications),
        destructive(set_module_version_status, idempotent=True),
        read(list_module_connections),
        read(get_module_connection),
        read(validate_module_connection),
        write(create_module_connection),
        write(update_module_connection, idempotent=True),
        destructive(delete_module_connection, idempotent=True),
    ]
