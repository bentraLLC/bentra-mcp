# bentra-mcp

An [MCP](https://modelcontextprotocol.io) server that lets AI agents (Claude Code, Cursor,
Claude Desktop, or your own) work in Bentra **as you**. It calls Bentra's API with your personal
API token, so the agent can do exactly what you can do in Bentra, and nothing more.

Ask your agent things like *"create a request workflow with a form that collects a bucket name
and region, needing one approval"* or *"approve the pending requests on the provision-bucket
workflow"*. Your MCP client asks before running any tool that changes something.

## 1. Create an API token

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

## 2. Add it to your agent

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

- **Tools (38)** in five toolsets: `workflows`, `files` (local workflow files and versions),
  `variables`, `requests` (submit, follow, approve/reject), `runs`. Read tools are marked
  read-only; deletes, overwrites, publishing, archiving and approvals are marked destructive.
- **Resource** `bentra://schemas/form`: the JSON schema `.bento/form/form.yml` must satisfy.
- **Prompt** `create_request_workflow`: walks the agent through gathering requirements and
  building a form-driven workflow, confirming each step with you.

Secret variable values are write-only in Bentra, so the agent can never read them back.

## Development

```bash
uv sync
uv run pytest            # unit tests (Bentra is mocked)
uv run ruff check . && uv run ruff format --check .
npx @modelcontextprotocol/inspector uv run bentra-mcp   # poke at it interactively
```

`uv run pytest -m integration` is reserved for tests against a real Bentra (`BENTRA_*` set).
