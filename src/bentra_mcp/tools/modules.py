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
    Field(description='Folder in the repository holding module.yaml; "" for its root.'),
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
        """Modules in the organization's registry. `latest_version` is null until a version is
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

    async def discover_modules(
        connector_id: ConnectorId,
        repository: Repository,
        ref: Ref,
        ref_type: RefType = "branch",
        working_directory: Annotated[
            str | None,
            Field(description="Inspect this one folder instead of listing every module."),
        ] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Find modules in a repository. Without `working_directory`: every folder holding a
        module.yaml (`registered_as` names the module already registered from it). With it:
        that folder's manifest and `issues` (file, line, message, hint), which is what
        register_module would check. Registers nothing."""
        body = _present(
            connector_id=uid(connector_id, "connector_id"),
            repository=repository,
            ref=ref,
            ref_type=ref_type,
            working_directory=working_directory,
        )
        return await client.post(org, "modules/discover/", body)

    async def register_module(
        connector_id: ConnectorId,
        repository: Repository,
        ref: Ref,
        working_directory: WorkingDirectory,
        ref_type: RefType = "branch",
        display_name: Annotated[str | None, Field(max_length=100)] = None,
        description: Annotated[str | None, Field(max_length=500)] = None,
        category: Category | None = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Add a module to the registry from a repository folder. The module takes its name
        from metadata.name in module.yaml, and that name never changes. Fails with `issues`
        if the source isn't valid. Registering publishes nothing: call
        publish_module_version to release a version."""
        body = _present(
            connector_id=uid(connector_id, "connector_id"),
            repository=repository,
            ref=ref,
            ref_type=ref_type,
            working_directory=working_directory,
            display_name=display_name,
            description=description,
            category=category,
        )
        return await client.post(org, "modules/", body)

    async def update_module(
        module_id: ModuleId,
        display_name: Annotated[str | None, Field(max_length=100)] = None,
        description: Annotated[str | None, Field(max_length=500)] = None,
        category: Category | None = None,
        icon: Annotated[str | None, Field(description="A Lucide icon name, e.g. cloud.")] = None,
        status: Annotated[
            Literal["active", "archived"] | None,
            Field(description="archived hides it from the registry; pinned versions keep working."),
        ] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Change how a module is listed, or archive it. Doesn't touch its source or its
        published versions."""
        body = _present(
            display_name=display_name,
            description=description,
            category=category,
            icon=icon,
            status=status,
        )
        if not body:
            raise ToolError(
                "Pass at least one of display_name, description, category, icon, status."
            )
        return await client.patch(org, module(module_id), body)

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
        """Re-read the module's source and record its latest commit and validation result
        (`source.validation_state`, `source.issues`). Never publishes a version."""
        return await client.post(org, module(module_id) + "refresh/")

    async def delete_module(module_id: ModuleId, org: Org = None) -> dict[str, Any]:
        """Delete a module with its versions and packages. Refused (409) while a workflow
        version pins one of its versions or it still has connections; archive it with
        update_module instead."""
        return await client.delete(org, module(module_id))

    # -- publishing --------------------------------------------------------------------

    async def validate_module(module_id: ModuleId, org: Org = None) -> dict[str, Any]:
        """Run the full publication checks on the current source without publishing. Returns a
        publication to poll with get_module_publication: `validated` with any warnings, or
        `failed` with `issues` to fix in the repository."""
        return await client.post(
            org, module(module_id) + "publications/", {"version": "0.0.0", "dry_run": True}
        )

    async def publish_module_version(
        module_id: ModuleId,
        version: Version,
        expected_sha: Annotated[
            str | None,
            Field(
                description="The commit you reviewed (`source.source_sha`). The publication "
                "fails if the branch has moved since."
            ),
        ] = None,
        release_notes: Annotated[str | None, Field(max_length=5000)] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Publish the module's current source as an immutable version. A published version
        can never be changed or replaced: to change anything, publish a new version. Confirm
        the version number with the user first. Returns a publication (status pending); poll
        get_module_publication until it is `published` or `failed` (with `issues`)."""
        body = _present(version=version, expected_sha=expected_sha, release_notes=release_notes)
        return await client.post(org, module(module_id) + "publications/", body)

    async def get_module_publication(
        module_id: ModuleId,
        publication_id: Annotated[str, Field(description="The `id` a publish call returned.")],
        org: Org = None,
    ) -> dict[str, Any]:
        """A publication's status: pending, running, published, validated (a dry run that
        passed) or failed, with `issues` and `error`."""
        return await client.get(
            org, f"{module(module_id)}publications/{uid(publication_id, 'publication_id')}/"
        )

    async def list_module_publications(module_id: ModuleId, org: Org = None) -> dict[str, Any]:
        """Release history, newest first: every publication and dry run, failed ones
        included."""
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
                description="What workflow steps reference, e.g. terraform-production. "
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
        write(discover_modules, idempotent=True),
        write(register_module),
        write(update_module, idempotent=True),
        write(update_module_source, idempotent=True),
        write(refresh_module, idempotent=True),
        destructive(delete_module, idempotent=True),
        write(validate_module),
        destructive(publish_module_version),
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
