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
claude mcp add --transport http bentra https://mcp.bentra.io/mcp
```

In Cursor or Claude Desktop, add a remote MCP server with the URL `https://mcp.bentra.io/mcp`.
The first tool call opens a browser to sign in. Each sign-in shows up under **Settings > API
Access > AI agent sessions** in Bentra, where you can revoke it. If you belong to several
organizations, tell the agent which one to use (or let it call `list_organizations`).

The rest of this README covers running the server locally with a personal API token, and
operating the hosted server.

## Local: 1. Create an API token

In Bentra, open **Settings > API Access** and generate a token with the scopes for what you want
the agent to do:

| Scope | Lets the agent |
|---|---|
| `read:workflows` | List workflows, read files, settings, versions, the form schema |
| `edit:workflows` | Create local workflows, edit files, publish versions, change settings/status |
| `read:variables` / `edit:variables` | Read / manage variable collections and workflow variables |
| `read:requests` | List and read form submissions |
| `submit:workflow_requests` | Submit forms and cancel your own requests |
| `approve:workflow_requests` | Approve, reject, or request changes (as a designated approver) |
| `read:runs` / `manage:runs` | Follow runs / re-run and cancel them |
| `trigger:workflow_runs` | Start job workflows |

For a read-only assistant, give only the `read:*` scopes and set `BENTRA_READ_ONLY=true`.

## Local: 2. Add it to your agent

Settings come from environment variables:

| Variable | Required | Meaning |
|---|---|---|
| `BENTRA_URL` | yes | e.g. `https://app.bentra.io` |
| `BENTRA_ORG` | yes | Your organization's slug (from `/orgs/<slug>/` in Bentra URLs) |
| `BENTRA_API_TOKEN` | yes | The token from step 1 |
| `BENTRA_TOOLSETS` | no | Comma list of `workflows,files,variables,requests,runs` (default: all) |
| `BENTRA_READ_ONLY` | no | `true` to expose only read tools |

**Claude Code**

```bash
claude mcp add bentra \
  -e BENTRA_URL=https://app.bentra.io -e BENTRA_ORG=acme -e BENTRA_API_TOKEN=... \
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
        "BENTRA_URL": "https://app.bentra.io",
        "BENTRA_ORG": "acme",
        "BENTRA_API_TOKEN": "..."
      }
    }
  }
}
```

Requires [uv](https://docs.astral.sh/uv/). Treat the token like a password: it carries your
permissions.

## What's included

- **Every tool takes an optional `org`** (organization slug). `list_organizations` shows the
  choices; with one organization (or a local token) you never need it.
- **Tools (38 + `list_organizations`)** in five toolsets: `workflows`, `files` (local workflow files and versions),
  `variables`, `requests` (submit, follow, approve/reject), `runs`. Read tools are marked
  read-only; deletes, overwrites, publishing, archiving and approvals are marked destructive.
- **Resource** `bentra://schemas/form`: the JSON schema `.bento/form/form.yml` must satisfy.
- **Prompt** `create_request_workflow`: walks the agent through gathering requirements and
  building a form-driven workflow, confirming each step with you.

Secret variable values are write-only in Bentra, so the agent can never read them back.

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
| `MCP_RESOURCE_URL` | Public URL, e.g. `https://mcp.bentra.io/mcp` (also Bentra's `MCP_RESOURCE_URL`) |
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

**Kubernetes:** image `ghcr.io/bentrallc/mcp`, chart `oci://ghcr.io/bentrallc/charts/bentra-mcp`:

```bash
helm install bentra-mcp oci://ghcr.io/bentrallc/charts/bentra-mcp \
  --set mcp.bentraUrl=https://app.bentra.io --set mcp.authkitDomain=auth.bentra.io \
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
