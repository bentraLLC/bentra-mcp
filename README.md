# Bentra MCP Server

[![CI](https://github.com/bentraLLC/bentra-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/bentraLLC/bentra-mcp/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/bentraLLC/bentra-mcp)](https://github.com/bentraLLC/bentra-mcp/releases/latest)
[![License](https://img.shields.io/github/license/bentraLLC/bentra-mcp)](LICENSE)

An [MCP](https://modelcontextprotocol.io) server that lets AI agents (Claude Code, Cursor,
Claude Desktop, or your own) work in [Bentra](https://bentralabs.com) **as you**.

## About

Bentra is a workflow automation platform: teams turn infrastructure tasks into forms,
approvals and runs. This server exposes Bentra's public API to AI agents as MCP tools,
resources and prompts. It calls the API with your identity, so the agent can do exactly what
you can do in Bentra, and nothing more; every action lands in your organization's audit log.

Ask your agent things like *"create a request workflow with a form that collects a bucket name
and region, needing one approval"* or *"approve the pending requests on the provision-bucket
workflow"*. Your MCP client asks before running any tool that changes something.

You need a Bentra account to use it. The Bentra service itself is not part of this repository.

## Ways to run it

| Option | How | When |
|---|---|---|
| **Hosted** (recommended) | `https://mcp.bentralabs.com/mcp`, sign in with your Bentra login | Nothing to install, no token to copy, revocable per session |
| **Local** | `uvx --from git+https://github.com/bentrallc/bentra-mcp bentra-mcp` with a personal API token | Air-gapped clients, read-only assistants, development |
| **Self-hosted** | Image `ghcr.io/bentrallc/mcp`, chart `oci://ghcr.io/bentrallc/charts/bentra-mcp` | Running the HTTP server yourself: [docs/hosting.md](docs/hosting.md) |

## Quick start: hosted

```bash
claude mcp add --transport http bentra https://mcp.bentralabs.com/mcp
```

In Cursor or Claude Desktop, add a remote MCP server with the URL `https://mcp.bentralabs.com/mcp`.
The first tool call opens a browser to sign in. Each sign-in shows up under **Settings > API
Access > Connected AI agents** in Bentra, where you can disconnect it. If you belong to several
organizations, tell the agent which one to use (or let it call `list_organizations`). The
scopes a sign-in grants are listed in [docs/scopes.md](docs/scopes.md).

## Quick start: local

### 1. Create an API token

In Bentra, open **Settings > API Access** and generate a personal token. It carries your
permissions (it can do what you can do in Bentra), so treat it like a password. For a read-only
assistant, set `BENTRA_READ_ONLY=true`.

### 2. Add it to your agent

Settings come from environment variables:

| Variable | Required | Meaning |
|---|---|---|
| `BENTRA_URL` | yes | e.g. `https://app.bentralabs.com` |
| `BENTRA_ORG` | yes | Your organization's ID (Settings → Organization → URL ID; the `<id>` in `/orgs/<id>/`) |
| `BENTRA_API_TOKEN` | yes | The token from step 1 |
| `BENTRA_ACCOUNT` | no | For the `account` tools: your account's ID (the `<id>` in the account console's URL, `/account/<id>/`). With it, `BENTRA_ORG` and `BENTRA_API_TOKEN` become optional |
| `BENTRA_ACCOUNT_TOKEN` | with `BENTRA_ACCOUNT` | An account API token (account console → API tokens). A different credential from the organization token |
| `BENTRA_TOOLSETS` | no | Comma list of `org,workflows,access,files,variables,requests,runs,datasets,admin,audit,modules,stacks,account` (default: all) |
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
  status), `access` (approvers, workflow roles, form sharing, which workflows may trigger a workflow), `files` (local workflow files,
  versions, pinning a version), `variables`, `requests` (submit, follow, comment, update,
  approve/reject), `runs` (including logs), `datasets` (job datasets: promote, freeze, data
  sharing and read grants), `admin` (organization, plan and usage, account organizations, your theme preference, portal branding, icon and logo,
  members, invitations, workspaces, groups), `audit` (the organization audit log,
  Enterprise: `list_audit_events`), `modules` (the module registry: inspect,
  register, refresh (which releases a new module.yaml version), validate, choose the active version and deprecate modules),
  `stacks` (Terraform and OpenTofu stacks: create them from a repository or for the engine's CLI, change (source included) and archive them, group them in projects, give stack and project roles (admin, maintain, write, read), queue validate, plan,
  apply, refresh and destroy, read their plans, resources, outputs and state version history,
  their variables, attached collections, the cloud identity providers they sign in with (secretless: Bentra-issued
  OIDC tokens or the runner's own identity, one for both or separate for plan and apply), what a
  cloud has to trust, the state backends of the organization and its workspaces, and moving a stack's state between them and Bentra; a plan
  waiting for approval is approved with `approve_run`, except one that destroys or replaces a resource: approving that and turning auto-apply on are left to a person in Bentra; no tool downloads, copies or rolls back state),
  `account` (the account console, Enterprise, account admins only: `list_accounts`,
  `get_account`, the account's admins, its identity configuration (single sign-on, directory, domains, each
  organization's automatic join), its users (invite, suspend, reactivate, remove,
  assign to organizations and workspaces), its groups (create, members, assign to
  organizations and workspaces), its service principals (create, assign, disable, revoke a
  token; tokens are issued in the console, never through an agent), its previews, its
  organizations (list, create with a named
  owner), and the account's own audit log. These act on an
  account, take `account` not `org`, and use an account token: locally
  `BENTRA_ACCOUNT_TOKEN`, hosted only if you tick **Let it administer the account** when
  connecting).
  Read tools are marked read-only; deletes,
  overwrites, publishing, archiving, removals and approvals are marked destructive.
- **Resources**: `bentra://schemas/form`, the JSON schema `form.yml` must satisfy;
  `bentra://schemas/module` for a module's `module.yaml`; `bentra://guides/modules`;
  `bentra://guides/infrastructure` (stacks);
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
and change the maintainers of a connector, but never sees or changes its credentials. Single sign-on
belongs to the account: with the account tools an account admin's agent can manage allowed
domains and each organization's automatic join and hand you a setup link, but you connect
the identity provider yourself in the WorkOS assistant.

## Releases and support policy

- Versions follow [Semantic Versioning](https://semver.org), computed from the Conventional Commit
  titles of merged pull requests; each [GitHub Release](https://github.com/bentraLLC/bentra-mcp/releases)
  lists what changed.
- Fixes, including security fixes, go into the latest release. The hosted server always runs a
  current release.
- Release images are scanned, tested on amd64 and arm64, and signed with Sigstore cosign
  (keyless, from this repository's release workflow) before they are tagged:

```bash
cosign verify ghcr.io/bentrallc/mcp:<version> \
  --certificate-identity-regexp '^https://github.com/bentraLLC/bentra-mcp/' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com
```

## How to interact with the repository

- **Bug**: [open a bug report](https://github.com/bentraLLC/bentra-mcp/issues/new?template=bug-report.yml). Never paste tokens or secrets.
- **New tool or toolset**: [open a feature request](https://github.com/bentraLLC/bentra-mcp/issues/new?template=feature-request.yml).
- **Question**: [Discussions](https://github.com/bentraLLC/bentra-mcp/discussions).
- **Security vulnerability**: report it privately, see [SECURITY.md](SECURITY.md).
- **Contributing**: pull requests are welcome, see [CONTRIBUTING.md](CONTRIBUTING.md). Commits need a DCO sign-off.
- **Help with your Bentra account or workflows**: see [SUPPORT.md](SUPPORT.md).

## FAQ

**Can the agent do more than I can?** No. Every call is made as you and checked by Bentra
against your permissions, and hosted sessions are further limited to the scopes you approved.

**How do I keep an agent read-only?** Run it locally with `BENTRA_READ_ONLY=true`, which exposes
only read tools. A hosted session can use what you approved on the consent page, and your
client still asks before each change.

**Can the agent read my secrets?** No. Secret variable values are write-only in Bentra, and
connector, runner and API token credentials are never exposed through the API.

**How do I disconnect an agent?** Revoke the session under **Settings > API Access > AI agent
sessions**, or revoke the API token you gave a local install.

**Where is the Bentra server code?** Bentra is a hosted service and its control plane is not
open source. This server only uses Bentra's public API.

## Development

```bash
uv sync
uv run pytest            # unit tests (Bentra is mocked)
uv run ruff check . && uv run ruff format --check .
npx @modelcontextprotocol/inspector uv run bentra-mcp   # poke at it interactively
```

More in [CONTRIBUTING.md](CONTRIBUTING.md); releases, the tool contract suite and the
container suite in [docs/RELEASING.md](docs/RELEASING.md).

## License

Apache License 2.0, see [LICENSE](LICENSE) and [NOTICE](NOTICE). "Bentra" and the Bentra logo
are trademarks of Bentra LLC and are not covered by the license.
