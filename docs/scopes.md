# Scopes

Hosted sign-ins get a short-lived token with these scopes (everything except skipping approval;
each delete scope only if you tick it under **Allow deleting** on the consent page). Each tool
needs the scope of the endpoint it calls. Deleting the organization is not available: there is no
tool for it, and Bentra refuses it for an AI agent's token. Neither is downloading or rolling back a
stack's state (`read:stack_state`, `manage:stack_state`): state holds secrets in plaintext, so
Bentra never gives those scopes to an agent's token and there are no tools for them.

| Scope | Lets the agent |
|---|---|
| `read:org` | Workspaces, members, groups, VCS connectors (their repositories, branches and tags), runner pools, portal branding |
| `manage:org` | Change the organization's description and request-portal branding (name, colours, font, icon and logo), add organizations to the account |
| `manage:connectors` | Rename connectors, change their maintainers and which workspaces can use them, test their connection |
| `manage:workspaces` | Create and rename workspaces |
| `manage:members` | Invite members, change roles, workspace members, groups |
| `read:workflows` | List workflows, read files, settings, versions, approvers, form sharing, the form schema |
| `edit:workflows` | Create workflows (local or repo-backed), change details, settings and status, edit files, publish versions |
| `read:workflow_identity` | What a workflow may do in Bentra by itself: its identity and permissions (workspace Admins and the workflow's Editors). Granting them (`manage:workflow_identity`) is never given to an agent's token |
| `manage:workflow_access` | Change approvers, workflow roles, which workspaces see a form and which workflows may trigger a workflow (letting one skip approval, removing an approver or otherwise making approval easier also takes `skip:workflow_approval`, never given to an agent's token) |
| `read:variables` / `edit:variables` | Read / manage variable collections and workflow variables |
| `read:requests` | List and read form submissions, their history and comments |
| `comment:requests` | Comment on requests |
| `submit:workflow_requests` | Submit forms, update and cancel your own requests |
| `approve:workflow_requests` | Approve, reject, or request changes (as a designated approver) |
| `read:runs` / `manage:runs` | Follow runs and read their logs / re-run and cancel them |
| `trigger:workflow_runs` | Start job workflows |
| `manage:data_sharing` | Promote or freeze job datasets, change data sharing and read grants |
| `read:modules` | The module registry: modules, versions, actions (with the auth each module accepts), publications |
| `manage:modules` | Register modules, change their source and details, refresh them |
| `publish:modules` | Validate modules, choose the active version, deprecate or revoke versions (releases come from `version` in module.yaml) |
| `read:stacks` | Stacks: their runs, plan summaries and changes, resources, outputs, variables (never a secret value), attached collections, stack and project role grants and state version metadata |
| `manage:stacks` | Create stacks, change their settings, variables, roles and attached collections, archive them, move where their state is kept; create, change and delete projects and give roles on them |
| `operate:stacks` | Queue validate, plan, apply, refresh and destroy on stacks (approving a plan is `manage:runs`; one that destroys or replaces a resource is approved by a person in Bentra, never through this server) |
| `read:state_backends` / `manage:state_backends` | Read / create, change and delete state backends, the organization's or a workspace's (settings only, never credentials) |
| `read:identity_providers` | Cloud identity providers (identifiers only), where they are available and the subjects a cloud has to trust |
| `manage:identity_providers` | Create, change and delete cloud identity providers and choose where they are available (selecting one on a stack is `manage:stacks`) |
| `delete:workflows` / `delete:variables` / `delete:workspaces` | Delete workflows, variable collections and variables, workspaces (opt-in) |
| `remove:members` | Remove members from the organization or a workspace (opt-in) |

## Account administration

The `account` tools call Bentra's account API, not an organization's, with a separate
credential: an account API token. An organization token never works there, and an account
token never works on an organization.

| Scope | Lets the agent |
|---|---|
| `read:account` | Read the account, its identity configuration, admins, users, invitations, groups, service principals, organizations, previews and the account's own audit log |
| `manage:account` | Make and remove account admins; invite, suspend, reactivate and remove users; assign users to organizations and workspaces; create, change and delete account groups, their members and their organization and workspace assignments; create organizations; create, assign, disable and delete service principals and revoke their tokens; switch previews on and off; add, verify and remove the account's sign-in domains, get a setup link for its identity provider, and set each organization's automatic join |

- **Hosted:** off by default. The agent gets an account token only if you are an account
  admin and tick **Let it administer the account** on the consent page. It stops working
  the moment you stop being an account admin.
- **Local:** set `BENTRA_ACCOUNT` and `BENTRA_ACCOUNT_TOKEN`. Create the token in the
  account console under API tokens, with read-only access if the agent should only look.
- The account console must be on the plan (Enterprise); otherwise the tools answer that it
  isn't available on the plan.
- Issuing or rotating a service principal's token is not a tool: a new token is shown once
  and must not pass through an agent's conversation. Do it in the account console, or call
  the account API from your own script.

