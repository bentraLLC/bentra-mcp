# Changelog

## [0.2.0]
- Hosted mode (`BENTRA_TRANSPORT=http`): streamable HTTP with WorkOS AuthKit sign-in; Bentra
  token exchange for short-lived per-org tokens; per-user rate limit; `/healthz`.
- Every tool takes an optional `org`; new `list_organizations` tool.
- Docker image (`ghcr.io/bentrallc/mcp`) and Helm chart (`charts/bentra-mcp`).

## [0.1.0]
- Local stdio server with 38 tools, the form schema resource and the
  `create_request_workflow` prompt.
