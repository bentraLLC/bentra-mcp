# Changelog

## [0.7.0] - 2026-12-07
- Connectors: the new `set_connector_write_access` tool (destructive) turns a connector's
  opt-in write features on or off: `form_pull_requests` and `workflow_dispatch`. Bentra 1.1.1+
  makes connectors read-only by default; `list_connectors` shows them as `write_access`.
- Open-source repository files (Apache-2.0); contact@bentralabs.com for conduct, security and
  support.

## [Unreleased]
- Licensed under Apache-2.0, with contributing guide (DCO sign-off, checked in CI), code of
  conduct, security policy, support page, issue forms and a pull request template. The image
  carries `org.opencontainers.image.licenses`.
- README reorganized; the scope table moved to `docs/scopes.md` and running the HTTP server to
  `docs/hosting.md`.

## [0.6.0] - 2026-11-27
- Releases: a manual `release.yml` builds the image once, scans that digest (Docker Scout),
  runs the container suite against it on amd64 and arm64 (runtime, MCP protocol over HTTP and
  stdio, AuthKit sign-in, tenant wiring), copies the same digest to ACR
  (`acrbentraprod.azurecr.io/bentra-mcp`), signs it with cosign in both registries and only
  then tags it. Pushes (main or tags) no longer publish anything, and there is no `edge` image:
  `release.yml` is the only workflow that publishes. The chart's image tag defaults to its
  `appVersion`.
  `docs/RELEASING.md`.
- Every registered tool is covered by the tool contract suite, discovered from the server.
- The hosted server answers GET on the MCP endpoint with 405: in stateless mode it never sends
  server-initiated messages, and each open GET stream held a connection indefinitely.
- `BENTRA_TIMEOUT_SECONDS` sets how long a call to Bentra may take (default 30).
- `opentelemetry-api` 1.45.2 (two denial-of-service advisories in 1.45.0's trace header parsing).
- The image's base images are pinned by digest, its code is root-owned, Debian security updates
  are applied at build and pip is removed.
- Hosted auth hardening: AuthKit signing keys are no longer cached by `kid` (a key removed
  from the JWKS stops verifying once the 5-minute key-set cache expires), the JWKS fetch times
  out after 5 s, the shared HTTP clients never keep cookies (no cookie can cross users), an
  exchange 503 says Bentra can't verify the sign-in right now, and a malformed exchange
  response is a tool error.
- Portal branding: `update_portal_branding` also sets `brand_color`, `portal_font` and
  `prefer_logo`; `upload_portal_logo` / `remove_portal_logo` become `upload_portal_image` /
  `remove_portal_image` with `kind` (`icon` up to 256 KB, `logo` up to 512 KB).
- Workspace members at scale: `list_workspace_members` is paged and takes `query`;
  `add_workspace_member` takes `users` and `groups` lists with one `role` (all or nothing);
  the new `list_workspace_groups` lists the groups with access to a workspace.
- Audit log: the new `audit` toolset's `list_audit_events` reads the organization audit log
  (Enterprise; owners and admins; Bentra scope `read:audit`), filtered by action, actor and
  date, paged with `cursor`.
- Groups at scale: `get_group` returns `member_count` and no longer lists every member; the
  new `list_group_members` tool pages a group's direct members (`query` searches them).
- Nested groups: `add_group_member` takes `users` and `groups` lists (a nested group's members
  count as members of the parent), `remove_group_member` takes a `user` or a `group`,
  `add_group_owner` takes `users`; `list_groups` takes `query`; `get_group` returns
  `member_groups`.
- Batch adds behind every picker: `grant_group_workspace_access`, `add_connector_maintainer` and
  `add_collection_maintainer` send the list payloads Bentra now takes (`workspaces`, `users`,
  `groups`).
- Runner 0.23.0: the server instructions say a workflow installs its own dependencies in a
  step (uv, npm) instead of `requirements.txt` being installed for it; `create_workflow`'s
  starter files no longer list `requirements.txt`; the modules guide covers `setup` and
  `dependencies.env`.
- Approval steps: new `approve_run` and `reject_run` tools; `list_runs` takes `status`
  (including `needs_approval`); `get_run` returns `approval`; `cancel_run` also cancels a run
  waiting for approval. The create-workflow guide covers `approval:` on a step.
- New `validate_workflow` tool and `bentra://schemas/workflow` resource: check a workflow.yml
  (problems with lines, plus the steps outline) before publishing. `publish_version` and
  `activate_version` are refused with `issues` while the file has problems.
- The create-workflow guide covers failure handlers (`failure()`, `always()`,
  `steps.<id>.outcome == 'failure'`) and step results.
- The create-workflow guide covers conditional steps (`if:`) and step outputs
  (`$BENTRA_OUTPUT_FILE`); `get_run` steps carry `decision` and `outputs` from the API.
- Modules: module connections are removed, along with `list_module_connections`,
  `get_module_connection`, `validate_module_connection`, `create_module_connection`,
  `update_module_connection` and `delete_module_connection`. A module's `auth` (on
  `get_module` and `get_module_version`) lists the methods a calling workflow step passes in
  `module.auth`, with secret fields from `${{ vars.NAME }}` or `${{ inputs.field }}`. The
  modules guide covers the new contract (`$BENTRA_AUTH_FILE`).
- Modules: versions come from `version:` in module.yaml, and Bentra releases each new one
  automatically (on register, `refresh_module` or a push). `publish_module_version` is removed;
  `validate_module` sends only `dry_run`. New `set_active_module_version` picks the active
  version (omit `version` to follow the newest). Module payloads carry `active_version` and
  `active_version_pinned` instead of `latest_version`; releases carry a `trigger`.
- Modules: `discover_modules` is replaced by `inspect_module_source`, which reads only the
  module's working directory and returns its actions, README and issues. `register_module`
  no longer takes `display_name`, `description` or `category`, and `update_module` only
  archives or restores: those details come from `module.yaml`. The modules guide now has the
  repository layout, a complete module and the action contract.
- New `modules` toolset for Bentra's module registry: `list_modules`, `get_module`,
  `list_module_versions`, `get_module_version`, `get_module_action`, `inspect_module_source`,
  `register_module`, `update_module`, `update_module_source`, `refresh_module`,
  `delete_module`, `validate_module`, `publish_module_version`, `get_module_publication`,
  `list_module_publications`, `set_module_version_status`, and for connections
  `list_module_connections`, `get_module_connection`, `validate_module_connection`,
  `create_module_connection`, `update_module_connection`, `delete_module_connection`.
  Registering or refreshing never publishes; `publish_module_version` does and is marked
  destructive. Connection secrets can't be set or read here. New resources
  `bentra://schemas/module` and `bentra://guides/modules`. Scopes: `read:modules`,
  `manage:modules`, `publish:modules`, `manage:module_connections`. Needs Bentra with modules.
- Repository workflows are set up with a working directory instead of file paths.
  `create_workflow` takes `working_directory`; `workflow_file_path`, `form_file_path` and
  `readme_path` are removed from `create_workflow` and `update_workflow`. Bentra finds
  `workflow.yml`, `form.yml` and `README.md` by name in that folder, steps start there, and the
  whole repository is available to them. Bentra-stored workflows keep their files at the top
  level (`workflow.yml`, `form.yml`) instead of under `.bento/`. Instructions and the
  `create-workflow` guide describe the layout. Needs Bentra with working directories.
- Workflow roles are `editor` and `admin` (Bentra's `reader` and `writer` are gone; everyone in
  a workspace can view and submit). `grant_workflow_role` and `change_workflow_role` accept
  only those two, and the user or group must be in the workflow's workspace.
- `update_approver` is removed and `add_approver` no longer takes `is_required`: Bentra dropped
  the flag, which never affected approval. Workflow admins, workspace owners and org admins
  can approve without being listed.
- `share_form_with_workspace` no longer takes `permission`: sharing grants submitting and
  viewing runs, never editing. Needs Bentra with workspace RBAC.

## [0.5.0] - 2026-10-31
- Server instructions and the `create-workflow` guide describe the `github_workflow_dispatch`
  step (trigger a GitHub Actions workflow and wait for it; runner 0.11.0+), its two `inputs`
  shapes and the receiving workflow's contract.
- Connectors and variable collections have maintainers (users and groups) who manage them,
  and a list of workspaces that can use them (or every workspace). Payloads carry
  `visibility`, `shared_with` and `maintainers`. Needs Bentra with resource maintainers.
- New `update_connector` (rename, or set `visibility` / `workspaces`) and `test_connector` in
  the `org` toolset, behind the new `manage:connectors` scope, plus `add_connector_maintainer`
  and `remove_connector_maintainer`. `list_connectors` takes `workspace` to list the
  connectors a workspace's workflows can use.
- New `set_collection_sharing` (`visibility` / `workspaces`), `add_collection_maintainer` and
  `remove_collection_maintainer` in the `variables` toolset. `create_variable_collection`
  takes `workspaces` (the ones that can attach it) and `visibility`; the creator becomes its
  maintainer. `list_variable_collections` includes collections shared with your workspaces,
  and `workspace` lists the ones that workspace can attach.

## [0.4.0] - 2026-10-27
- New notification recipient tools in the `access` toolset: `list_notification_recipients`,
  `add_notification_recipient` (an org member or any email, per event) and
  `remove_notification_recipient`.
- New `get_plan`, `list_account_organizations`, `create_account_organization` and
  `delete_organization` in the `admin` toolset. Organizations are addressed by ID (names can
  repeat); `list_organizations` shows each one's plan.
- `list_workspaces` takes `query` to filter by workspace name.
- New `start_request`: starts an approved request that is waiting to run because its
  workflow doesn't start runs on approval. Needs Bentra with `POST requests/<id>/start/`.
- New `get_preferences` / `update_preferences` in the `admin` toolset: read and set your own
  UI theme (system, light or dark). Needs Bentra with Settings → Appearance.
- New single sign-on tools in the `admin` toolset: `get_sso`, `update_sso` (member
  provisioning), `add_sso_domain`, `verify_sso_domain`, `remove_sso_domain` and
  `get_sso_setup_link` (single-use link to the WorkOS setup assistant). Needs Bentra with
  per-organization SSO.
- New `delete_workflow`: permanently deletes a workflow and everything it owns (refused while
  a run is queued or running).
- `update_workflow_settings` no longer takes `web_form_enabled`: Bentra removed the web form
  intake switch.
- `update_workflow_settings` takes `category`: the request portal category (access,
  infrastructure, data, developer_tools, security, operations, people, other), set
  independently of the form icon.
- `update_workflow_settings` takes `icon`: the Lucide icon shown for a request form in the
  Forms list (file-text, cloud, server, database, layout-grid, shield, lock, users, code-xml,
  git-branch, key-round, zap).

## [0.3.0]
- New `org` toolset: `list_workspaces`, `list_connectors`, `list_repositories`,
  `list_repository_refs`, `list_runner_pools`.
- `create_workflow` creates repo-backed workflows (`repository`, `connector_id`, `branch` or
  pinned `tag`, file paths). New `update_workflow` changes name, tags, runner pool, connector,
  branch/tag pin and paths. `update_workflow_settings` sets `portal_enabled`, `category` and
  `form_visibility=selected_workspaces`.
- New `access` toolset: approvers (`list_approvers`, `add_approver`, `update_approver`,
  `remove_approver`), workflow roles (`list_workflow_permissions`, `grant_workflow_role`,
  `change_workflow_role`, `revoke_workflow_role`) and form sharing (`get_form_visibility`,
  `share_form_with_workspace`, `unshare_form_with_workspace`). Users by username or email,
  groups by name.
- Requests: `get_request` shows each approver's decision and your capabilities;
  `list_requests(awaiting_me=true)`; new `get_request_activity`, `list_request_comments`,
  `add_request_comment`, `update_request` (resubmit answers).
- Runs: `get_run` includes attempts, steps and the error; new `get_run_logs`; `trigger_run`
  returns the `run_id` to follow.
- `get_form` / `update_form`: read and change a request workflow's form.yml (draft for
  Bentra-stored workflows, a pull request for repo-backed ones).
- Files: `activate_version` pins or rolls back a Bentra-stored workflow's running version.
- Variables: `update_variable_collection`, `delete_variable_collection`.
- New `datasets` toolset: `list_job_datasets`, `get_job_dataset`, `promote_dataset_version`,
  `freeze_dataset`, `get_data_sharing`, `update_data_sharing`, `grant_data_access`,
  `revoke_data_access`, `get_data_access`.
- New `admin` toolset: organization details, portal branding and logo upload (base64), members,
  invitations, workspaces and their members, groups (members, owners, workspace access).
- Guides `bentra://guides/create-workflow`, `requests`, `set-up-portal`, `administration`, and
  the `set_up_workflow` prompt. 502 errors from Bentra now carry the upstream message.

## [0.2.0]
- Hosted mode (`BENTRA_TRANSPORT=http`): streamable HTTP with WorkOS AuthKit sign-in; Bentra
  token exchange for short-lived per-org tokens; per-user rate limit; `/healthz`.
- Every tool takes an optional `org`; new `list_organizations` tool.
- Docker image (`ghcr.io/bentrallc/mcp`) and Helm chart (`charts/bentra-mcp`).

## [0.1.0]
- Local stdio server with 38 tools, the form schema resource and the
  `create_request_workflow` prompt.
