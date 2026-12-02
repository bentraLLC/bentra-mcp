# Operating the hosted server

This is how mcp.bentralabs.com runs, and how to run your own instance in front of Bentra.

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

**Kubernetes:** image `ghcr.io/bentrallc/mcp` (signed; deploy by digest), chart `oci://ghcr.io/bentrallc/charts/bentra-mcp`:

```bash
helm install bentra-mcp oci://ghcr.io/bentrallc/charts/bentra-mcp \
  --set mcp.bentraUrl=https://app.bentralabs.com --set mcp.authkitDomain=auth.bentralabs.com \
  --set mcp.existingSecret=bentra-mcp-service-token \
  --set ingress.enabled=true --set ingress.className=nginx --set autoscaling.enabled=true
```

Pods are stateless, so scale horizontally (the chart's HPA scales on CPU, 2–6 replicas). Each
tool call is about one Bentra request, plus one token exchange per user and org every 15
minutes; Bentra's API is the bottleneck, so both sides rate-limit.
