"""Task guides served as `bentra://guides/<topic>` resources, so the always-loaded server
instructions stay short and agents read the detail when a task needs it."""

CREATE_WORKFLOW = """\
# Setting up a workflow in Bentra

## 1. Pick the type
- `request`: people fill in a form (web, request portal or API). Submissions can need approval
  before they run.
- `job`: runs manually, by API, or on a schedule. No form.

## 2. Pick where the files live
- **Stored in Bentra** (create_workflow without `repository`): starter files and a published v1
  are created for you. Edit them with update_file, then publish_version. The version that runs
  is the published one.
- **A repository** (create_workflow with `repository` and `connector_id`): set
  `working_directory` to the folder that holds the workflow (omit it for the repo root). Bentra
  finds the files there by name: `workflow.yml`, `form.yml` for request workflows, and an
  optional `README.md` (`.yaml`, `WORKFLOW.*` / `FORM.*` and `readme.md` are accepted; two
  names for the same file fail the sync). There are no file paths to configure. Any number of
  workflows can share one repository, one folder each:
      inventory/workflow.yml   inventory/form.yml   inventory/README.md
      release/workflow.yml     release/form.yml
      tools/common.sh
  Steps start in the working directory and the whole repository is there, so a step in
  `inventory` can run `../tools/common.sh`. Bentra publishes the repo as versions in the
  background (v1 right after create_workflow; get_sync_status to follow it, sync_workflow to
  pull new commits). Runs use the published version, never the live repo, and a submitted
  request keeps the version it was submitted against.
  1. list_connectors. If there is none, the user adds one in Settings -> Connectors (it needs a
     token, which never goes through chat).
  2. list_repositories(connector_id, query=...) to find `owner/repo`.
  3. list_repository_refs to choose a `branch` to track (each sync publishes its latest
     commit) or a `tag` to pin (move it later with update_workflow(tag=...)).

## 3. Steps and form
workflow.yml:

    name: "Create bucket"
    steps:
      - name: "Create"
        run: |
          #!/bin/bash
          set -e
          echo "Creating $BUCKET_NAME"

Each form field `id` reaches the steps as an UPPER_CASE environment variable. Read
`bentra://schemas/form` before writing form.yml. get_form / update_form read and change the
form: Bentra-stored workflows save the draft (then publish_version); repo-backed ones get a
pull request against the tracked branch, which someone must merge.
get_workflow_file / update_workflow_file do the same for a repo-backed workflow's
workflow.yml (a pull request); Bentra-stored ones change it with update_file.

### GitHub Actions steps
A step can trigger a GitHub Actions workflow instead of running bash. It passes only when the
GitHub run concludes `success` (needs a repo-backed workflow: it uses the
workflow's GitHub connector, which needs Actions: write, and the target repo must belong to
the connector's owner).

    steps:
      - name: "Deploy"
        github_workflow_dispatch:
          repo: acme/platform
          workflow: deploy.yml      # must have `on: workflow_dispatch`
          ref: main
          inputs: bentra.form_payload

`inputs` is one of:
- `bentra.form_payload`: the whole form as one JSON input. The GitHub workflow declares
  `bentra_form_payload` (type string) and reads `fromJSON(inputs.bentra_form_payload).form.<id>`.
- a list of form field ids, e.g. `[environment, region]`: each becomes a GitHub input of the
  same name, which the GitHub workflow must declare (at most 25; lists comma-joined).
- omitted: no inputs.
Password fields are never sent. Optional: `wait: false` (pass once dispatched),
`timeout_minutes` (1-360). In the GitHub workflow, pass values to `run:` through `env:`, never
`${{ }}` inside the script.

### Conditional steps and step outputs
A step with `if:` runs only when the condition is true; otherwise it is skipped and the run
continues (needs runner 0.19.1+). GitHub Actions syntax, `${{ }}` optional:

    steps:
      - id: lookup
        name: "Look up bucket"
        run: |
          if aws s3api head-bucket --bucket "$BUCKET_NAME" 2>/dev/null; then
            echo "exists=true" >> "$BENTRA_OUTPUT_FILE"
          else
            echo "exists=false" >> "$BENTRA_OUTPUT_FILE"
          fi
      - name: "Update"
        if: steps.lookup.outputs.exists == true
        run: ./update.sh
      - name: "Create"
        if: steps.lookup.outputs.exists != true
        run: ./create.sh
      - name: "Production only"
        if: inputs.environment == 'production' && inputs.instance_count > 3
        run: ./notify.sh

- A condition reads `inputs.<form field id>`, `vars.<NAME>`, `steps.<id>.outputs.<name>` and
  `steps.<id>.outcome` / `.conclusion` (`success`, `failure`, `skipped`) of an EARLIER step.
- Operators `== != < <= > >= && || !`, `'text'` in single quotes, numbers, `true`, `false`,
  `null`; functions `contains(a, b)`, `startsWith(a, b)`, `endsWith(a, b)`.
- Stricter than GitHub: the result must be true or false (`if: inputs.name` is an error, write
  `inputs.name != null`); values are never converted (`'3' == 3` is false); text is
  case-sensitive; `<` `>` need numbers. A missing value is `null`.
- Secret variables and password fields can't be used.
- A step's result is `success`, `failure` (failed or timed out) or `skipped`. `outcome` is what
  happened; `conclusion` is the same, except a failed step with `continue_on_error` reads
  `success`.
- After a step fails, the rest are skipped and the run is failed, EXCEPT steps whose `if:`
  asks about the failure (runner 0.20.0+): `failure()` (an earlier step failed), `always()`
  (runs either way, for cleanup), or a comparison such as
  `steps.apply.outcome == 'failure'` (roll back when that step failed). `success()` exists
  too. A timeout ends the run at once.

      - id: apply
        name: "Apply"
        run: terraform apply -auto-approve
      - name: "Roll back"
        if: steps.apply.outcome == 'failure'
        run: ./rollback.sh
      - name: "Release lock"
        if: always()
        run: ./lock.sh release

- Outputs: a `run` step writes `name=value` lines (or one JSON object) to
  `$BENTRA_OUTPUT_FILE`; values keep their JSON type (`true`, `404`). The step needs an `id`.
  Scripts read earlier outputs from the JSON file at `$BENTRA_STEP_OUTPUTS`.
- Approval steps (runner 0.21.0+): add `approval: true` or `approval: {message: "..."}` to a
  step. When the run reaches it (and its `if:` is true) the run stops, releases its runner and
  shows `needs_approval`. The workflow's editors and admins, or the form's approvers, approve
  or reject it in Bentra (or approve_run / reject_run). Approved: a runner continues from
  that step. Rejected: the run fails. Nobody answers in 14 days: Bentra cancels it. The
  message may use `${{ steps.<id>.outputs.<name> }}`, `${{ inputs.<field> }}` and
  `${{ vars.<NAME> }}`.

      - id: plan
        name: "Plan"
        run: |
          terraform plan -out=tfplan
          CHANGES=$(terraform show -json tfplan | jq '.resource_changes | length')
          echo "changes=$CHANGES" >> "$BENTRA_OUTPUT_FILE"
      - name: "Apply"
        approval:
          message: "Apply ${{ steps.plan.outputs.changes }} changes to production?"
        run: |
          terraform plan -out=tfplan     # a fresh workspace: plan again
          terraform apply tfplan

  IMPORTANT: the runner that continues has a fresh copy of the workflow's files. Step
  outputs, step results, inputs and variables carry across the pause; files written by
  earlier steps do NOT. Pass what later steps need through outputs, or recreate it.
- Every `if:` is checked by validate_workflow and at publish_version (syntax, functions, and
  that it only reads earlier steps). get_run shows each step's `decision` (expression, values,
  result) and `outputs`.
- Not supported, and refused at publish: `retry`, `env`, `uses`, `with`, `needs`, and
  `timeout_minutes` on a script step.

## 4. Who approves (request workflows)
- update_workflow_settings(require_approvers=true, required_approvals=N): N approvals needed.
- add_approver(user=... | group=...) for each designated approver. Groups stay live.
- auto_deploy_on_approval (default true) runs it as soon as it is approved.

## 5. Where people find it (request workflows)
- Request portal: update_workflow_settings(portal_enabled=true).
  Requestors (portal-only members) only see portal-listed forms.
- Workspaces: form_visibility `this_workspace`, `all_workspaces`, or `selected_workspaces` plus
  share_form_with_workspace for each one.
- api_enabled turns API submissions on or off.

## 6. When it runs (jobs)
update_workflow_settings(schedule={"enabled": true, "cron": "0 3 * * *", "timezone": "UTC"}).
Minimum interval is 5 minutes. manual_trigger_enabled / api_enabled control the other channels.

## 7. Where it runs and who can change it
- update_workflow(runner_pool_id=...) to pin a runner pool (list_runner_pools).
- grant_workflow_role(user|group, role) for editor / admin access (everyone in the workspace
  can already view and submit).
- Variables: add_workflow_variable, or attach_collection for shared sets. Secrets are
  write-only; let the user enter secret values in Bentra.

## 8. Check it
get_workflow (source and pin), get_workflow_settings, list_approvers. For a job, trigger_run and
follow get_run; for a request, submit_request.
"""

REQUESTS = """\
# Working with requests

A request is one submission of a request workflow's form.

Status: `pending` -> `approved` -> `executing` -> `completed` | `failed`. From `pending` an
approver can `reject` (closed) or `request_changes` (back to the submitter as
`changes_requested`); the submitter can `cancel`, or update the answers with update_request,
which clears approvals and returns it to `pending`. Requests that don't need approval start
running as soon as they're submitted.

- Submit: submit_request(workflow_id, form_data). Field ids come from the form; dropdowns
  whose options come from job data: get_form_options. Validation errors list each bad field.
  Send only the fields that have an answer: an optional field left out (or sent as "" or
  null) is not stored and its environment variable is not set in the run. Answers are stored
  in the field's type exactly as a form submission stores them: number fields as numbers, an
  option as form.yml declares its value (true is a boolean, "1.30" is text), multiple
  dropdowns and checkboxes as lists. Computed fields are calculated by Bentra; don't send them.
- Follow: get_request shows each approver's decision (`approvals`) and what you can do
  (`capabilities`). get_request_activity is the full history, newest first.
- Your approval queue: list_requests(awaiting_me=true).
- Decide: approve_request with the `revision` of the answers you read (get_request; notes
  optional), reject_request / request_changes (notes required: they're shown to the submitter).
  Only designated approvers can decide. A conflict means the submitter changed the answers:
  read the request again and show the user what is new before deciding.
- Held: if the workflow doesn't start runs on approval, an approved request waits; start it
  with start_request (`capabilities.can_start`).
- Talk: list_request_comments (threads, newest first, with replies and reactions);
  add_request_comment (Markdown; `parent` to reply); edit_request_comment and
  delete_request_comment for your own; react_to_request_comment.
- The run: get_request's `run_id`, then get_run and get_run_logs (pass `after=next_after` to
  page). A failed run's `error_message` and the failing step's logs explain why; rerun
  re-runs it.

Before approving or rejecting on someone's behalf, show them the request and confirm.
"""

SET_UP_PORTAL = """\
# Setting up the request portal

The request portal (`/orgs/<org>/portal/`) is where requestors (portal-only members) find
forms, submit requests and follow them. Members can use it too.

1. Branding (organization admins): update_portal_branding(portal_name, welcome_message,
   brand_color="#0f172a", accent_color="#1f6feb", portal_font, prefer_logo);
   upload_portal_image(kind="icon" or "logo") with the image base64-encoded (PNG, JPEG or
   WebP; icon up to 256 KB, logo up to 512 KB). get_portal_branding to check, including
   the accent's contrast against white.
2. Categories (organization admins): list_form_categories shows the org's list (new
   organizations start with a default set); create_form_category(name, icon),
   update_form_category, reorder_form_categories, delete_form_category maintain it.
3. Form icons (optional): upload_form_icon(name, image_base64, image_format) adds an image
   to the organization's library (organization admins; PNG, JPEG or WebP up to 128 KB and
   1024x1024, no SVG), and any form can use it; with workflow_id it is that workflow's own.
   list_form_icons shows them; delete_form_icon puts forms that used one back on their
   built-in icon.
4. Forms: for each request workflow to offer, update_workflow_settings(portal_enabled=true,
   categories=[<category ids>], icon or custom_icon=<icon id>). A form can be in any number
   of categories, or none (then it only shows under All forms). The workflow must be active.
5. Approvals: approvers act from the portal too: add_approver on each workflow.
6. People: invite_member(email, role="requester") for people who should only use the portal.
   With single sign-on set up for the account, an account admin can let people at its
   verified domains join as requestors automatically:
   set_organization_auto_join(organization, jit_role="requester").
"""

ADMINISTRATION = """\
# Administering an organization

Needs the matching admin rights; a refused call means the user lacks them.

- Organization: get_organization, update_organization(description).
- Members: list_members (roles: owner, admin, member, requester). invite_member(email, role),
  list_invitations, revoke_invitation. change_member_role; making someone a requestor removes
  them from all workspaces and revokes their tokens. remove_member takes them out completely
  (workspaces, groups, roles, tokens). The last owner can't be demoted or removed.
- Workspaces: create_workspace (you become its Admin), update_workspace (the slug
  stays), delete_workspace (empty, non-default only). Members: list_workspace_members
  (paged, query), list_workspace_groups, add_workspace_member(users and/or groups, role; org
  admins for any workspace, a workspace's Admins for theirs), change_workspace_member_role,
  remove_workspace_member, change_workspace_group_role, remove_workspace_group. The roles
  are admin and member. Requestors can't join workspaces.
- Groups: create_group (you become owner), add_group_member (users and/or groups) /
  remove_group_member, add_group_owner / remove_group_owner (owners manage members; groups
  can't be owners), grant_group_workspace_access
  (admins only). Groups can be approvers (add_approver) and hold workflow roles
  (grant_workflow_role).
- Variable collections: create_variable_collection, update_variable_collection,
  delete_variable_collection, variables inside them, attach_collection to workflows.
- Single sign-on is the account's, managed by account admins with the account tools:
  get_account_identity shows the connection, domains and each organization's automatic
  join. add_account_domain, then the user adds the returned DNS TXT record and you call
  verify_account_domain. set_organization_auto_join sets what a first-time SSO sign-in at
  a verified domain becomes in an organization (off / requester / member).
  get_account_setup_link gives a single-use link to the WorkOS assistant; the user
  connects the identity provider there, you can't. Organizations have no SSO tools.
- Not here (they hold secrets): VCS connectors, runner pools and tokens, API tokens.
  Point the user to Bentra's Settings pages.
"""

MODULES = """\
# Modules

A module is a reusable package of actions (e.g. http-check: check_url, check_many) that
workflow steps call. It lives in one folder of a repository (its working
directory) with a `module.yaml`, is registered in the organization's private registry, and is
released as immutable versions. `bentra://schemas/module` is the exact schema for
`module.yaml`, with descriptions and a complete example: read it before writing one. Complete
example modules for every runtime: https://github.com/bentraLLC/bentra-module-examples

## Rules to keep straight
- The working directory is the boundary. Bentra lists, reads and packages only that folder and
  what is nested in it. Nothing outside it exists for the module: no `../`, no shared code in a
  parent folder. Vendor shared code into each module or publish it as a package.
- The version lives in module.yaml (`version: 1.2.0`, strict semver). Bentra releases every
  version it sees on the tracked branch or tag that it hasn't released: when the module is
  registered, on refresh_module, and on a push. Bumping `version` and pushing IS releasing:
  confirm the new version number with the user before you commit it.
- A released version can never be changed. Changing files without bumping `version` releases
  nothing (refresh_module then shows a `version_not_bumped` warning).
- Workflows pin an exact version. A new release changes nothing for them. The module's active
  version is the default new steps use (set_active_module_version).
- Display name, description, category and icon come only from `module.yaml`.
- A module never holds credentials. Its `auth` section says what it accepts; the workflow
  step calling it passes the values in `module.auth`, secrets from `${{ vars.NAME }}` or
  `${{ inputs.field }}`. Never put a secret value in a file, and never ask for one in chat.

## Lay out the repository
Put modules under `bentra/modules/<name>/`, one folder per module (a repository can also be one
module at its root):

    .github/
    bentra/
      modules/
        http-check/                 # working directory: bentra/modules/http-check
          module.yaml               # or module.yml
          README.md                 # any letter case; shown in Bentra
          requirements.txt          # pinned versions
          actions/
            check_url.py

## Write a module
module.yaml:

    apiVersion: bentra/v1
    kind: Module
    version: 1.0.0                  # bump to release; strict semver, no "v"
    metadata:
      name: http-check              # what workflows reference; never changes
      display_name: HTTP check
      description: Check that URLs answer with the expected status.
      category: monitoring
    runtime:
      language: python              # python | node | bash | binary
      version: ">=3.11"
    dependencies:
      file: requirements.txt        # python: installed with uv; node: package.json + lockfile
      env: [UV_INDEX_URL]           # optional: workflow variables the install and setup get
    setup: |                        # optional: bash, run once when the environment is built
      uv pip install example-cli==1.2.3
    auth:                           # omit when the module needs no credentials
      required: false               # default true
      methods:                      # token | basic | api_key | oauth2_client_credentials | custom
        - type: token
          description: Bearer token sent with the request.
    actions:
      - name: check_url
        description: Request one URL and report its status.
        entrypoint: actions/check_url.py
        inputs:
          type: object
          properties:
            url: {type: string}
            expected_status: {type: integer, default: 200}
          required: [url]
        outputs:
          type: object
          properties:
            status: {type: integer}
            ok: {type: boolean}

actions/check_url.py:

    import json, os, requests

    inputs = json.load(open(os.environ["BENTRA_INPUT_FILE"]))
    auth = {}
    if os.environ.get("BENTRA_AUTH_FILE"):
        auth = json.load(open(os.environ["BENTRA_AUTH_FILE"]))
    headers = {"Authorization": f"Bearer {auth['token']}"} if auth.get("type") == "token" else {}
    response = requests.get(inputs["url"], headers=headers, timeout=30)
    ok = response.status_code == inputs.get("expected_status", 200)
    print(f"{inputs['url']} answered {response.status_code}")   # stdout is the step log
    with open(os.environ["BENTRA_OUTPUT_FILE"], "w") as out:
        json.dump({"status": response.status_code, "ok": ok}, out)
    raise SystemExit(0 if ok else 1)

The action contract (every runtime):
- `BENTRA_INPUT_FILE`: JSON object of the step's inputs, already checked against `inputs`.
- `BENTRA_OUTPUT_FILE`: write one JSON object (at most 1 MB) matching `outputs`. On failure you
  may write `{"error": {"code": "...", "message": "..."}}` and exit non-zero.
- `BENTRA_AUTH_FILE`: `{"type": <method>, <field>: value}` from the step's `module.auth`; only
  set when the step passes auth. Never print it. Its values are masked in logs anyway.
  Built-in fields: token `token`; basic `username`, `password`; api_key `key`;
  oauth2_client_credentials `client_id`, `client_secret`, `token_url`, `scope`. A `custom`
  method (with a `name`) declares its own `fields`.
- `BENTRA_CONTEXT_FILE`: run_id, job_id, workflow_id, step {id, name, index}, module {name,
  version, action}. `BENTRA_STEP_OUTPUTS`: outputs of earlier steps.
- `BENTRA_MODULE_DIR` is the module folder; `BENTRA_TEMP_DIR`, `HOME` and `TMPDIR` are scratch.
- Only PATH, locale, TZ, proxy and CA variables come through from the runner. Workflow
  variables and secrets reach an action only as inputs.
- Exit 0 is success. stdout and stderr are the step log.
- Environment: the runner builds it the first time a job uses the version (nothing is
  installed at release). python: `runtime.version` is installed by uv when the runner image
  lacks it, then `dependencies.file`. `setup` runs after that, once, in the module folder
  with the environment active; what it installs into the environment is on the action's
  PATH. The install and `setup` get only the workflow variables named in `dependencies.env`
  (for a private package index); actions never get them. Pass credentials to installers
  through those variables only: a build that writes one into the environment is refused.
  Changing dependencies or setup means bumping `version`.
- node: CommonJS entrypoints (`.js` / `.cjs` with `require`), package.json + lockfile.
  bash: `set -euo pipefail`, use jq for JSON. binary: ship `bin/<os>-<arch>/<entrypoint>` and
  list `runtime.platforms`.

## Register a module
1. list_connectors, list_repositories, list_repository_refs to find the repository and ref.
2. inspect_module_source with the `working_directory` (e.g. `bentra/modules/http-check`):
   its manifest, actions, README and `issues` (file, line, message, hint). Fix issues in the
   repository and inspect again.
3. register_module with the same source. An invalid source is refused with `issues`.

## Release a version
1. Change the module, bump `version` in module.yaml (a removed action or a new required input
   is a breaking change: bump MAJOR), optionally set `release_notes`, and push to the tracked
   branch or tag.
2. refresh_module (or wait for the push): the release is queued. Read `source.version`,
   `source.issues`, then poll list_module_publications until the newest is `published` or
   `failed` (with `issues`).
3. validate_module runs every release check without releasing, useful before you push.
4. set_active_module_version picks the version new workflow steps use; omit `version` to
   follow the newest release.
5. set_module_version_status deprecates a version (still runs) or revokes it (stops every
   workflow pinning it, permanent).

## Use a module in a workflow
Read get_module_action for the action's input schema and get_module_version for its `auth`,
then add a step to `workflow.yml`:

    steps:
      - id: check
        name: Check the API
        module:
          name: http-check
          version: "1.0.0"              # exact and quoted
          action: check_url
          auth:                         # only when the module declares auth
            type: token                 # one of its methods (a custom method's name)
            token: ${{ vars.MONITORING_TOKEN }}
          inputs:
            url: ${{ inputs.api_url }}
      - name: Report
        run: jq -r '.check.status' "$BENTRA_STEP_OUTPUTS"

- A step has `module` or `run`, not both. `id` is needed to read a step's outputs later.
- `${{ }}` expressions work only inside `module.inputs` and `module.auth`:
  `steps.<id>.outputs.<name>` (an earlier step with that id; not in auth),
  `inputs.<form field id>`, `vars.<VARIABLE>`. A step's `if:` is separate: see
  bentra://guides/create-workflow.
- A secret auth field must be exactly one `${{ vars.NAME }}` or `${{ inputs.field }}`. Ask the
  user to add the variable (as a secret) in Bentra; never set its value yourself.
- publish_version checks all of this and refuses with the step and line when something is
  wrong.
"""

INFRASTRUCTURE = """\
# Stacks

A **stack** is one Terraform or OpenTofu deployment: its own code (a directory of a
repository, on a branch or tag), engine and version, state, variables, roles, resources,
outputs and run history. Stacks belong to a workspace, not to a workflow. Team plan and
above (Beta: try it on non-production infrastructure first).

## 1. Create a stack
- **By hand**: create_stack(workspace, name, connector_id, repository, ref, engine,
  engine_version, directory, ...). Find the parts with list_connectors, list_repositories
  (`html_url`) and list_repository_refs. Needs a workspace Admin.
  With `connection_type="cli"` it has no repository: people run it with the Terraform or OpenTofu
  CLI from their own directory, through the `cloud` block shown on the stack's Settings ->
  Version Control. run_stack_operation doesn't work on such a stack; you still read its runs and
  plans and approve them. update_stack changes a stack's source, engine version and connection.
  `identity_provider_ids` selects the identity providers its runs sign in with. Creating queues
  nothing;
  Bentra packs the source before the first run.
- **From a workflow**: a `stack:` step creates a stack and queues its first run; the
  workflow's run waits for that run, then continues. A workflow may have any number of
  `stack:` steps, with ordinary steps before and after:

      steps:
        - id: ipam
          run: ./reserve.sh            # writes cidr to $BENTRA_OUTPUT_FILE
        - id: network
          name: Create network stack
          stack:
            name: "${{ inputs.env }}-network"
            source:
              connector: infra-git     # a connector usable in the workspace, by name
              repository: https://git.example.test/acme/infra
              ref: main                # ref_type: branch (default) or tag
              directory: envs/network
            engine: opentofu
            engine_version: "1.8.5"
            state_backend: prod-state  # optional: Bentra-managed when left out
            variables:
              cidr: "${{ steps.ipam.outputs.cidr }}"
            collections: [cloud-prod]
            tags: ["env:${{ inputs.env }}"]
            auto_apply: false          # the stack's lasting setting
            initial_run:
              operation: apply         # plan or apply (default apply)
              auto_apply: true         # this first run only
            timeout_minutes: 120
        - run: ./register.sh "$(jq -r '.network.stack.id' "$BENTRA_STEP_OUTPUTS")"

  The same step can be written `type: bentra.stack.create` with the block under `with:`
  (runner 0.30.0+; on an older one the run waits).

  The step acts as the **workflow's own identity**, never as the person who started the run. It
  needs `stacks:create` where the stack goes, the permission of its first operation
  (`stacks:plan` or `stacks:apply`), `stacks:approve` with either auto_apply, and with
  collections `stacks:manage_collections` there and `collections:read` for each (a plan can expose
  the collection's secrets, so say so before asking for it). `project:` puts the stack in a project,
  and the grants on that project are enough; without it they must be on the whole workspace.
  A workflow has no permissions until a workspace Admin grants them under its Settings > Execution >
  Execution Identity: get_workflow_identity shows what it has, list_workflows(identity="denied")
  the ones that need some. You can't grant them. Whoever can edit the YAML can use all of them.

  Values may read `${{ inputs.<field> }}` and earlier steps' outputs, never `vars`. A
  password answer may only go into a variable, which becomes a secret variable.
  `initial_run.auto_apply` applies the first run without approval and nothing after it: a
  later apply waits for approval unless the stack's own `auto_apply` is on. The step's
  outputs are `conclusion`, `run_id`, `url` and `stack` (`id`, `name`, `status`, `url` and
  the outputs that are not sensitive). A first run that fails fails the step. Needs runner
  0.27.0+. validate_workflow checks the block before publish_version.

With Bentra-managed state, keep `terraform { backend "http" {} }` in the code: Bentra fills
in the address and credentials for every run.

## 2. Who can do what
Workspace members can read a stack. Its **editors** change settings and variables, queue
operations and approve plans; its **admins** also manage roles and the state history. The
workspace's Admins are admins of every stack in it. list_stack_permissions,
set_stack_permission (user or group, `admin` or `editor`), remove_stack_permission. A
`stack:` step can't give roles: put the stack in a project whose roles people already have.

A role on a **project** counts on every stack in it, on top of any role on the stack:
- `read`: see stacks, runs, state metadata and non-sensitive outputs; never raw state
- `write`: also run operations, approve plans, set variables, and download or roll back raw
  state (in Bentra, not here)
- `maintain`: also create, configure and archive stacks, and manage access up to maintain
- `admin`: everything, including the admin role, attaching collections and moving stacks

list_project_grants, grant_project_role (user or group), update_project_role,
revoke_project_role, or `grants` on create_project (workspace Admins). Nobody gives, changes
or revokes a role above their own (403 `role_above_own`): a project admin or a workspace
Admin has to do it.

## 3. Choose where the state lives
- **Bentra-managed** (default): every write is a version (list_stack_state_versions),
  encrypted at rest, with locking.
- **A state backend**: your own Azure Storage, S3 or GCS (list_state_backends with `usable_in`).
  Organization owners and admins add them for every workspace (create_state_backend); a
  workspace's Admins with `workspace`, for its stacks only. Pass it as `state_backend` to
  create_stack, or name it in the `stack:` step. Bentra never stores, reads or versions that
  state, and the runner needs `RUNNER_PLAN_KEY` to save plans of such a stack.

The runner signs in to that storage with the identity provider the stack selects for the
backend's cloud (azurerm: azure, s3: aws, gcs: gcp), so select one for the plan and the apply:
both write, because planning takes the state lock. Without one: the stack's `env` variables,
then attached collections (`ARM_*`, `AWS_*`, `GOOGLE_*`), then the runner's own identity.

**Moving** (move_stack_state; the stack's admins and its project's maintainers) only changes where
runs look: Bentra copies nothing. Order: get_stack_state_location with `target`, the user copies
the state file to its `key`, move_stack_state, then a `plan` you read together. If it creates
resources that exist (`state_warning` on get_stack_plan), don't apply it. Auto-apply is switched
off by the move. Versions Bentra kept stay listed; moving back makes the last one current.

## 4. Credentials: secretless first
An **identity provider** says how stacks sign in to one cloud account. It is defined once, for
the organization or for one workspace, and selected on each stack. It holds identifiers only,
never a secret:
- azure: `tenant_id`, `client_id`, `subscription_id`
- aws: `role_arn`, `session_name`, `region`
- gcp: `workload_identity_provider`, `service_account`
- oidc (anything else that accepts an OIDC token): `env`, and an `audience`

Two modes:
- `bentra` (default): Bentra is an OIDC issuer and gives each run a 10-minute token; the
  runner exchanges it with the cloud for the cloud's own short-lived credentials. The user
  creates the trust once in the cloud (step 3 below).
- `runner`: the runner's own managed or workload identity (AKS workload identity, an Azure
  managed identity, EKS IRSA / Pod Identity, an EC2 instance profile, GKE workload
  identity). Bentra issues nothing; every stack routed to that runner pool can use it.

For a cloud with no provider selected, runs use any cloud credentials set as environment
variables on the stack (`ARM_*`, `AWS_*`, `GOOGLE_*` in its variables or attached collections),
and otherwise the runner's own identity. A cloud with a provider for only the plan or only the
apply doesn't fall back: a run that needs the other fails.

Set one up:
1. list_stack_identity_options(stack_id) or list_identity_providers: is there one already?
2. create_identity_provider(name, cloud, config, ...). Organization admins for the whole
   organization, a workspace's Admins with `workspace`. `phase`: `both` (default), `plan` or
   `apply`, so a plan can sign in with a read-only role. `limited` with workspaces, projects or
   stacks restricts who can select it: a workspace alone means all its stacks, and projects or
   stacks narrow a workspace that is listed too. set_identity_provider_availability changes it.
3. get_trust_subjects(scope, id, phase): the issuer and the subject for the cloud's trust, at the
   provider's own phase. The subject is made of ids, so show the user its `names` too:
   `org:<org id>:workspace:<workspace id>:project:<project id|none>:stack:<stack id>`, ending in
   `:plan` or `:apply` for a provider with that phase. A project, workspace or organization
   gives a pattern ending in `*`, for AWS and Google Cloud; Azure matches exact subjects only,
   one federated credential per stack and phase. Never trust the issuer alone. A pattern ending
   in `:*` also accepts plan and apply tokens: trust an apply role with its `:apply` pattern.
   For a limited provider trust only the places it is limited to, one subject each.
4. select_stack_identity_provider(stack_id, cloud, provider_id): one for both, or one for the
   plan and one for the apply. With only one of the two, runs that need the other fail.
   clear_stack_identity_provider takes one off. Write access to the stack is enough.

list_stack_identities shows what the next run uses and where each value comes from. A stack or
collection `env` variable of the setting's name (e.g. `BENTRA_AWS_RUN_ROLE_ARN`) overrides a
provider's value for that stack, for the plan and the apply. Deleting a provider, or narrowing
where it is available, is refused while stacks select it and names them: ask the user before
passing `detach`. A phase can't change while a stack selects the provider.

A state backend also holds settings only: Bentra refuses keys, passwords, access keys, SAS
tokens and client secrets; the engine reaches it as in step 3. A client secret
in a variable collection attached to the stack (attach_stack_collection) also works but is
not recommended (long-lived, rotated by hand). Never ask the user to paste a secret into
chat. Stack variables (set_stack_variable): `terraform` (input variables) or `env` (the
engine's environment); a secret value is write-only and never shown.

## 5. Operate it
run_stack_operation(stack_id, operation):
- `validate`; `plan` (review only);
- `apply`: plan, then apply after approval when anything changes;
- `refresh`: refresh-only plan, then apply after approval;
- `destroy`: destroy plan, then apply, always after approval. Deletes everything in the
  stack: confirm with the user before queuing it.

Runs of a stack start one at a time, oldest first. Follow one with get_run and get_run_logs.
When it stops for approval (status `needs_approval`): list_stack_plans / get_stack_plan show
the counts and changed addresses, deletes and replacements first (a long plan's rest:
list_stack_plan_changes); show them to the user, and only on their word call
**approve_run** on that run (reject_run discards the plan). It refuses a plan that deletes
anything: see below. A plan expires 72 hours after it
was made and is refused once the state has moved on; queue a new operation then. With
auto-apply on, apply and refresh skip the approval; destroy never does.

**Three things a person does in Bentra.** The token an AI agent signs in with can't do them,
whatever the user's role (don't retry or look for another way):
- **Approve a plan that destroys or replaces any resource**: a destroy, or an apply whose plan
  counts a `destroy` or `replace`. Show the user the plan and give them the run's `url`
  (run_stack_operation and list_stack_runs return it) to approve it.
  You can still queue the destroy, and discard its plan with reject_run.
- **Turn auto-apply on** (create_stack or update_stack with `auto_apply: true`). Create the
  stack with it off, then ask the user to turn it on under the stack's Settings -> General.
  Until then, approve each plan that deletes nothing with approve_run on their word. You can
  turn it off.
- **Confirm the state after a lost apply.** When Bentra lost contact with a runner during an
  apply, it can't know what was changed, so the stack's next runs wait. They start again when
  the runner reports after all, or when someone who may approve its plans has checked the state
  and confirms it on the stack's page. There is no tool for it: tell the user, don't queue more
  runs.

## 6. Read what it holds
get_stack (status, state, latest run), list_stack_resources (addresses, no attribute
values), list_stack_outputs (a sensitive output has no value), list_stack_runs.

## 7. Retire it
run `destroy`, have the user approve it in Bentra, then archive_stack. Only a destroyed stack,
or a new one that never had state, can be archived.

## Not available to an agent
Downloading a stack's state or rolling it back: state holds secrets in plaintext, so Bentra
never gives those scopes to an agent's token and there are no tools for them. A stack admin,
or someone with the write role or higher on its project, does it in Bentra.
"""

GUIDES = {
    "create-workflow": ("Set up a workflow", CREATE_WORKFLOW),
    "requests": ("Work with requests", REQUESTS),
    "set-up-portal": ("Set up the request portal", SET_UP_PORTAL),
    "administration": ("Administer an organization", ADMINISTRATION),
    "modules": ("Build, release and use modules", MODULES),
    "infrastructure": ("Create and run stacks", INFRASTRUCTURE),
}
