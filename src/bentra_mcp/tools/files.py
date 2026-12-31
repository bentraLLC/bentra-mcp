"""Files of workflows stored in Bentra, every workflow's published versions, and syncing a
repository workflow's versions from its repository."""

from typing import Annotated, Any

from pydantic import Field

from ..client import BentraClient
from . import Org, ToolSpec, destructive, read, uid, write

WorkflowId = Annotated[str, Field(description="UUID of a workflow whose files live in Bentra.")]
AnyWorkflowId = Annotated[str, Field(description="UUID of a workflow.")]
RepoWorkflowId = Annotated[
    str, Field(description="UUID of a workflow whose files are read from a repository.")
]
FilePath = Annotated[
    str,
    Field(
        description="Relative path such as `workflow.yml`, `form.yml` or `src/main.py`. "
        "Allowed extensions: .py .js .sh .yml .yaml .txt .json .md .cfg .toml .ini"
    ),
]
VersionId = Annotated[
    str | None, Field(description="Read a published version instead of the editable draft.")
]


def build(client: BentraClient) -> list[ToolSpec]:
    def base(workflow_id: str) -> str:
        return f"workflows/{uid(workflow_id, 'workflow_id')}"

    async def list_files(
        workflow_id: WorkflowId, version_id: VersionId = None, org: Org = None
    ) -> dict[str, Any]:
        """List file paths in the workflow's draft (or a published version). Required files
        can't be deleted."""
        return await client.get(org, f"{base(workflow_id)}/files/", version=version_id)

    async def read_file(
        workflow_id: WorkflowId, path: FilePath, version_id: VersionId = None, org: Org = None
    ) -> dict[str, Any]:
        """Read one file's content from the draft (or a published version)."""
        return await client.get(
            org, f"{base(workflow_id)}/files/content/", path=path, version=version_id
        )

    async def create_file(
        workflow_id: WorkflowId, path: FilePath, content: str = "", org: Org = None
    ) -> dict[str, Any]:
        """Add a new file to the draft. Fails if the path already exists (use update_file).
        Not live until publish_version."""
        return await client.post(
            org, f"{base(workflow_id)}/files/", {"path": path, "content": content}
        )

    async def update_file(
        workflow_id: WorkflowId, path: FilePath, content: str, org: Org = None
    ) -> dict[str, Any]:
        """Replace an existing draft file's whole content. Not live until publish_version."""
        return await client.put(
            org, f"{base(workflow_id)}/files/content/", {"path": path, "content": content}
        )

    async def delete_file(
        workflow_id: WorkflowId, path: FilePath, org: Org = None
    ) -> dict[str, Any]:
        """Delete a file from the draft. Required files can't be deleted."""
        return await client.delete(org, f"{base(workflow_id)}/files/content/", path=path)

    async def list_versions(workflow_id: AnyWorkflowId, org: Org = None) -> dict[str, Any]:
        """Published versions, newest first; `is_active` marks the one that runs. A repository
        workflow's versions carry the `commit_sha` they were published from."""
        return await client.get(org, f"{base(workflow_id)}/versions/")

    async def validate_workflow(
        workflow_id: AnyWorkflowId,
        content: Annotated[
            str | None,
            Field(
                description="workflow.yml text to check. Omit to check what is stored: the "
                "draft, or a repository workflow's running version."
            ),
        ] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Check a workflow.yml without saving it. Returns `valid`, every problem in `errors`
        and `warnings` (each with `message` and `line`), and `steps`: the outline Bentra reads
        from the file (name, kind, `if`, id). Call it before update_file + publish_version;
        a version can't be published or made active while `errors` is not empty."""
        body = {} if content is None else {"content": content}
        return await client.post(org, f"{base(workflow_id)}/files/validate/", body)

    async def publish_version(
        workflow_id: WorkflowId,
        label: Annotated[
            str, Field(max_length=255, description="Short note, e.g. 'add region'")
        ] = "",
        org: Org = None,
    ) -> dict[str, Any]:
        """Snapshot the draft into a new version and make it the one that runs. Refused (400)
        while workflow.yml, or form.yml for request workflows, has problems: `error` is the
        first and `issues` lists them all with `file` and `line`. validate_workflow shows the
        same problems beforehand."""
        return await client.post(org, f"{base(workflow_id)}/versions/", {"label": label})

    async def activate_version(
        workflow_id: AnyWorkflowId,
        version_id: Annotated[str, Field(description="`id` from list_versions.")],
        org: Org = None,
    ) -> dict[str, Any]:
        """Make an existing version the one that runs: pin a known-good version or roll back.
        The draft isn't changed. On a repository workflow, an older version turns automatic
        sync off so the next push doesn't undo the rollback; the newest turns it back on.
        Refused (400, with `issues`) when that version's workflow.yml is not valid."""
        return await client.post(
            org, f"{base(workflow_id)}/versions/{uid(version_id, 'version_id')}/activate/"
        )

    async def get_sync_status(workflow_id: RepoWorkflowId, org: Org = None) -> dict[str, Any]:
        """How a repository workflow's published version relates to its repository: `state`
        (synced, pending, syncing, failed, connection_expired), the active version and commit,
        the last sync time and error, and whether the repo has a newer unpublished commit.
        `active_version.warnings` lists what the published snapshot left out (symlinks that
        point outside the repository, to a folder or nowhere, and special files): `total`,
        `more` and the first `items` (`path`, `reason`, `message`). Links to files inside the
        repository are copied in and never listed. Warnings don't stop a sync."""
        return await client.get(org, f"{base(workflow_id)}/sync/")

    async def sync_workflow(workflow_id: RepoWorkflowId, org: Org = None) -> dict[str, Any]:
        """Sync a repository workflow from its tracked branch or tag. Bentra does this in the
        background (call get_sync_status to follow it) and publishes a new version only if the
        repository changed. Requests already submitted keep the version they were submitted
        against."""
        return await client.post(org, f"{base(workflow_id)}/sync/")

    return [
        read(list_files),
        read(read_file),
        write(create_file),
        destructive(update_file, idempotent=True),
        destructive(delete_file, idempotent=True),
        read(list_versions),
        read(validate_workflow),
        destructive(publish_version),
        destructive(activate_version, idempotent=True),
        read(get_sync_status),
        write(sync_workflow, idempotent=True),
    ]
