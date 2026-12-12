# Security

The Bentra MCP server lets an AI agent act in Bentra as the person who connected it. It holds
no credentials of its own: locally it uses the API token you give it, and the hosted server
exchanges each signed-in user's access token for a short-lived, organization-scoped Bentra
token. Whatever the agent does, Bentra checks against that person's permissions and records in
the organization's audit log.

## Reporting a vulnerability

Report it privately, never in a public issue, pull request or discussion:

- [Open a private security advisory](https://github.com/bentraLLC/bentra-mcp/security/advisories/new) on this repository, or
- email contact@bentralabs.com.

Include the version, whether you use the hosted server (mcp.bentralabs.com), a local install
or your own deployment of the chart, and how to reproduce it. We acknowledge reports within
three business days and keep you updated until a fix ships. Please give us a reasonable time to
release a fix before disclosing.

In scope: this repository's code, image and Helm chart, and the hosted server at
mcp.bentralabs.com. Problems in the Bentra service itself (app.bentralabs.com) go to
contact@bentralabs.com as well.

## Supported versions

Fixes, including security fixes, go into the latest release only. The hosted server always
runs a current release; a local `uvx` install from `main` picks up fixes the next time `uvx`
refreshes it (`uvx --refresh`).

## Using it safely

- A personal API token carries your permissions: treat it like a password, and prefer the
  hosted server, which never needs one.
- `BENTRA_READ_ONLY=true` exposes only read tools; `BENTRA_TOOLSETS` limits the toolsets.
- Hosted sign-ins get each delete scope only when you tick it under **Allow deleting** on the
  consent page (workflows, variables, workspaces, removing members, one checkbox each). The
  organization itself can never be deleted through this server. Each sign-in can be
  disconnected under **Settings > API Access > Connected AI agents**.
- Secret values are write-only in Bentra: the agent can set them but never read them back.
- Your MCP client asks before running any tool marked destructive. Keep that confirmation on.
