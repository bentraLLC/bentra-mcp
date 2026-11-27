# bentra-mcp

An [MCP](https://modelcontextprotocol.io) server that lets AI agents (Claude Code, Cursor,
Claude Desktop, or your own) work in Bentra **as you**. It calls Bentra's API with your personal
API token, so the agent can do exactly what you can do in Bentra, and nothing more.

Ask your agent things like *"create a request workflow with a form that collects a bucket name
and region, needing one approval"* or *"approve the pending requests on the provision-bucket
workflow"*. Your MCP client asks before running any tool that changes something.

## Hosted (recommended)

Add the hosted server by URL and sign in with your normal Bentra login; nothing to install and
no token to copy.

```bash
claude mcp add --transport http bentra https://mcp.bentralabs.com/mcp
```

In Cursor or Claude Desktop, add a remote MCP server with the URL `https://mcp.bentralabs.com/mcp`.
The first tool call opens a browser to sign in. Each sign-in shows up under **Settings > API
Access > AI agent sessions** in Bentra, where you can revoke it. If you belong to several
organizations, tell the agent which one to use (or let it call `list_organizations`).

The rest of this README covers running the server locally with a personal API token, and
operating the hosted server.

## Local: 1. Create an API token

In Bentra, open **Settings > API Access** and generate a personal token. It carries your
permissions (it can do what you can do in Bentra), so treat it like a password. For a read-only
assistant, set `BENTRA_READ_ONLY=true`.

Hosted sign-ins get a short-lived token with these scopes (everything except skipping approval;
the delete scopes only if you tick **Also allow deleting** on the consent page). Each tool needs the
scope of the endpoint it calls:

| Scope | Lets the agent |
|---|---|
| `read:org` | Workspaces, members, groups, VCS connectors (their repositories, branches and tags), runner pools, portal branding |
| `manage:org` | Change the organization's description and request-portal branding (name, colours, font, icon and logo), add organizations to the account |
| `manage:connectors` | Rename connectors, change their maintainers and which workspaces can use them, test their connection |
| `manage:workspaces` | Create and rename workspaces |
| `manage:members` | Invite members, change roles, workspace members, groups |
| `read:workflows` | List workflows, read files, settings, versions, approvers, form sharing, the form schema |
| `edit:workflows` | Create workflows (local or repo-backed), change details, settings and status, edit files, publish versions |
| `manage:workflow_access` | Change approvers, workflow roles and which workspaces see a form |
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
| `delete:workflows` / `delete:variables` / `delete:workspaces` | Delete workflows, variable collections and variables, workspaces (opt-in) |
| `remove:members` | Remove members from the organization or a workspace (opt-in) |
| `delete:org` | Delete the organization, owners only (opt-in) |

## Local: 2. Add it to your agent

Settings come from environment variables:

| Variable | Required | Meaning |
|---|---|---|
| `BENTRA_URL` | yes | e.g. `https://app.bentralabs.com` |
| `BENTRA_ORG` | yes | Your organization's ID (Settings → Organization → URL ID; the `<id>` in `/orgs/<id>/`) |
| `BENTRA_API_TOKEN` | yes | The token from step 1 |
| `BENTRA_TOOLSETS` | no | Comma list of `org,workflows,access,files,variables,requests,runs,datasets,admin,audit,modules` (default: all) |
| `BENTRA_READ_ONLY` | no | `true` to expose only read tools |
| `BENTRA_TIMEOUT_SECONDS` | no | Seconds a call to Bentra may take before the tool fails (default 30) |

**Claude Code**

```bash
claude mcp add bentra \
  -e BENTRA_URL=https://app.bentralabs.com -e BENTRA_ORG=k3j9x2m4pqrt -e BENTRA_API_TOKEN=... \
  -- uvx --from git+https://github.com/bentrallc/bentra-mcp bentra-mcp
```

**Cursor** (`~/.cursor/mcp.json`) / **Claude Desktop** (`claude_desktop_config.json`)

```json
{
  "mcpServers": {
    "bentra": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/bentrallc/bentra-mcp", "bentra-mcp"],
      "env": {
        "BENTRA_URL": "https://app.bentralabs.com",
        "BENTRA_ORG": "k3j9x2m4pqrt",
        "BENTRA_API_TOKEN": "..."
      }
    }
  }
}
```

Requires [uv](https://docs.astral.sh/uv/). Treat the token like a password: it carries your
permissions.

## What's included

- **Every tool takes an optional `org`** (organization ID; names can repeat). `list_organizations`
  shows the choices with their plan; with one organization (or a local token) you never need it.
- **Toolsets**: `org` (workspaces, connectors, repositories, branches/tags, runner pools),
  `workflows` (create local or repo-backed, details, settings, schedule, portal listing,
  status), `access` (approvers, workflow roles, form sharing), `files` (local workflow files,
  versions, pinning a version), `variables`, `requests` (submit, follow, comment, update,
  approve/reject), `runs` (including logs), `datasets` (job datasets: promote, freeze, data
  sharing and read grants), `admin` (organization, plan and usage, account organizations, your theme preference, portal branding, icon and logo,
  members, invitations, workspaces, groups), `audit` (the organization audit log,
  Enterprise: `list_audit_events`), `modules` (the module registry: inspect,
  register, refresh (which releases a new module.yaml version), validate, choose the active version and deprecate modules).
  Read tools are marked read-only; deletes,
  overwrites, publishing, archiving, removals and approvals are marked destructive.
- **Resources**: `bentra://schemas/form`, the JSON schema `form.yml` must satisfy;
  `bentra://schemas/module` for a module's `module.yaml`; `bentra://guides/modules`;
  task guides `bentra://guides/create-workflow` (repo or Bentra-stored, version pinning,
  approvers, schedule, portal listing), `bentra://guides/requests` (lifecycle, approvals,
  comments, debugging runs), `bentra://guides/set-up-portal` and
  `bentra://guides/administration`.
- **Prompts**: `set_up_workflow` gathers requirements and creates and configures a workflow or
  job; `create_request_workflow` builds a form-driven workflow stored in Bentra. Both confirm
  each step with you.

Secret variable values are write-only in Bentra, so the agent can never read them back.
Connectors, runner tokens and API tokens hold secrets too: they're set up in Bentra's
Settings pages. The agent can list connectors and runner pools, and rename, re-share, test
and change the maintainers of a connector, but never sees or changes its credentials. For single sign-on
the agent can manage allowed domains and provisioning and hand you a setup link, but you
connect the identity provider yourself in the WorkOS assistant.

## Operating the hosted server

`BENTRA_TRANSPORT=http` runs stateless streamable HTTP as an OAuth resource server for WorkOS
AuthKit. It never forwards a user's access token: it exchanges it with Bentra
(`/api/v1/mcp/token/`) for a short-lived API token per organization.

```
MCP client ──OAuth──▶ AuthKit (MCP environment) ──▶ Bentra login + consent (Login URI)
MCP client ◀──access token (aud = MCP_RESOURCE_URL, sub = Bentra grant id)── AuthKit
MCP client ──access token──▶ bentra-mcp
bentra-mcp ──service token + access token──▶ Bentra /api/v1/mcp/token/ ──▶ 15-min org token
bentra-mcp ──org token──▶ Bentra /orgs/<org>/api/v1/...
```

| Variable | Meaning |
|---|---|
| `BENTRA_TRANSPORT` | `http` |
| `BENTRA_URL` | Bentra base URL |
| `BENTRA_MCP_SERVICE_TOKEN` | Shared secret; Bentra's `MCP_SERVICE_TOKEN_SHA256` is its sha256 |
| `AUTHKIT_DOMAIN` | AuthKit domain of the MCP WorkOS environment, e.g. `<id>.authkit.app` (Bentra's `WORKOS_AUTHKIT_DOMAIN`) |
| `MCP_RESOURCE_URL` | Public URL, e.g. `https://mcp.bentralabs.com/mcp` (also Bentra's `MCP_RESOURCE_URL`) |
| `MCP_ALLOWED_HOSTS` | Host names to answer for (default: the resource URL's host) |
| `PORT`, `HOST` | Listen address (default `0.0.0.0:8000`) |
| `MCP_RATE_PER_MINUTE`, `MCP_RATE_BURST` | Per-user limit (default 60/min, burst 20) |

**WorkOS setup:** use a **dedicated WorkOS environment** for MCP, separate from the one Bentra
users sign in with. Sign-in goes through Bentra (AuthKit Standalone Connect), and the Login URI
it needs applies to every hosted sign-in in its environment. In that environment's Connect
configuration:
- enable Client ID Metadata Documents (and Dynamic Client Registration for older clients);
- add `MCP_RESOURCE_URL` as a resource indicator;
- set the Login URI to `<Bentra URL>/accounts/sso/mcp/authorize/`.

Give Bentra that environment's API key as `MCP_WORKOS_API_KEY`. See
https://workos.com/docs/authkit/connect/standalone.

**Kubernetes:** image `ghcr.io/bentrallc/mcp` (production: `acrbentraprod.azurecr.io/bentra-mcp`, signed, deploy by digest), chart `oci://ghcr.io/bentrallc/charts/bentra-mcp`:

```bash
helm install bentra-mcp oci://ghcr.io/bentrallc/charts/bentra-mcp \
  --set mcp.bentraUrl=https://app.bentralabs.com --set mcp.authkitDomain=auth.bentralabs.com \
  --set mcp.existingSecret=bentra-mcp-service-token \
  --set ingress.enabled=true --set ingress.className=nginx --set autoscaling.enabled=true
```

Pods are stateless, so scale horizontally (the chart's HPA scales on CPU, 2–6 replicas). Each
tool call is about one Bentra request, plus one token exchange per user and org every 15
minutes; Bentra's API is the bottleneck, so both sides rate-limit.

## Development

```bash
uv sync
uv run pytest            # unit tests (Bentra is mocked)
uv run ruff check . && uv run ruff format --check .
npx @modelcontextprotocol/inspector uv run bentra-mcp   # poke at it interactively
```

`uv run pytest -m integration` is reserved for tests against a real Bentra (`BENTRA_*` set).
`uv run pytest -m container tests/container` runs a built image (`MCP_IMAGE=<image>@sha256:...`)
against test doubles. Releases, the tool contract suite and the container suite:
[docs/RELEASING.md](docs/RELEASING.md).
