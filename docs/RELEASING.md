# CI, image publishing and releases

How bentra-mcp is tested, built and released. Workflows are in `.github/workflows/`.

| Event | Workflow | Runs | Publishes |
|---|---|---|---|
| Pull request | `ci.yml` | test (ruff, unit + tool contract suite), security (dependency audit, gitleaks), chart (Helm lint, kubeconform) | nothing |
| Push to `main` | `publish.yml` (calls `ci.yml`) | CI, then the edge build | `ghcr.io/bentrallc/mcp:edge` and `:sha-<7>` (the local cluster's `bentra-local` runs `edge`) |
| Manual, from `main` | `release.yml` (calls `ci.yml`) | prepare + ci → build → scan + test → promote → release | one signed digest in GHCR and ACR as `<version>`, the Helm chart, git tag `v<version>`, GitHub Release |

Pushing a tag publishes nothing. Production (Azure Container Apps) runs only an image `release.yml` promoted to `acrbentraprod.azurecr.io/bentra-mcp`.

## Cutting a release

1. Bump the version in `pyproject.toml`, `server.VERSION` and `client.USER_AGENT` (the server reports `server.VERSION` in `/healthz` and `serverInfo`; prepare refuses a mismatch) and add a `## [X.Y.Z]` section to `CHANGELOG.md` (it becomes the release notes). Merge to `main`.
2. Run it:

   ```bash
   gh workflow run release.yml -R bentraLLC/bentra-mcp --ref main -f version=0.6.0
   ```

The image is built **once**; every later job works on that digest, and nothing reaches ACR unless every check before it passed.

| Job | Runner | What it does | Blocks the release when |
|---|---|---|---|
| prepare | self-hosted | version is SemVer (the input only reaches the shell as an environment variable), run is on `main` at main's head, tag and release `v<version>` unused, version matches `pyproject.toml` and `server.VERSION`; records the SDK version, protocol versions and tool count for the summary | any check fails |
| ci | GitHub-hosted | the whole `ci.yml`, in parallel with prepare | any CI check fails |
| build | self-hosted | buildx `linux/amd64` + `linux/arm64` to GHCR as `candidate-<7>` only, with SBOM (`sbom: true`) and SLSA provenance (`provenance: mode=max`); `check_image_index.sh` confirms both platforms and attestations | a platform or attestation is missing |
| scan | self-hosted, per platform | Docker Scout on `registry://ghcr.io/bentrallc/mcp@<digest>` | see "Vulnerability policy" |
| test | `ubuntu-24.04` (amd64, what Azure runs), self-hosted (arm64) | the container suite against the candidate (below) | any test fails |
| promote | self-hosted, the only job with Azure access | `X.Y.Z` free in both registries; copy to `ACR:candidate-<7>`; ACR digest must equal the tested digest; platforms/SBOM/provenance re-checked in ACR; cosign signs the digest in ACR and GHCR and verifies both; then tags `X.Y.Z` | any check fails |
| release | self-hosted | Helm chart stamped with the version, pushed to `oci://ghcr.io/bentrallc/charts`; `gh release create v<version>` with the CHANGELOG section, digests and verify command | |
| summary | self-hosted, always | version, commit, SDK and protocol versions, transports, tools, digest, each stage, container results per area and platform, ACR digest | |

Build args are recorded in the provenance, so they never carry a secret (`APT_REFRESH`, `BENTRA_RELEASE` only).

The copy (`docker buildx imagetools create`) pushes the same index bytes: same digest, SBOM and provenance travel with it (checked when this was written against two registries, and by promote on every release). Cosign signatures are separate artifacts that don't travel, so each registry gets its own signature of the same digest.

## What is tested

### Every tool (`tests/test_tool_contract.py`, in CI)

Tools are discovered from the server itself (`tools/list` through the SDK's in-process client), so a new tool is covered without editing a list. For each of them (156 at the time of writing), through the MCP protocol layer:
- definition: name, description, annotations, a valid JSON Schema 2020-12 input schema, `org` optional;
- **succeeds** with arguments generated from its schema (`tests/tool_args.py`); a tool whose handler needs a combination the schema can't express gets an entry in `OVERRIDES`, and the suite fails until it has one;
- a missing required argument or a wrong type is rejected **before any call to Bentra**;
- Bentra answering 403/404/500, HTML or an unexpected shape gives a clean error: no token, traceback, file path or exception name;
- a path-like value (`../../settings`, `a/b`, `%2e%2e`, `?x=`, `#`) in any string argument never reaches a different API endpoint;
- hosted mode: nothing runs without a sign-in; every API call uses the signed-in user's delegated token for the org asked for, and the AuthKit token is only sent to the token exchange; an org Bentra refuses gets no API call; an `org` that names a path is refused.

Whether a user may act in an org or workspace is decided by Bentra (its API's cross-org tests); the MCP server's job, and what is tested, is never to cross the wires.

Run one tool: `uv run pytest tests/test_tool_contract.py -k create_workflow`.

### The built image (`tests/container`, in the release)

Pytest starts the candidate (by its platform's own manifest digest) with `--read-only --cap-drop ALL --security-opt no-new-privileges`, plus test doubles served from the test process: a **fake AuthKit** (JWKS with a test key, over TLS with a throwaway CA that the container trusts through `SSL_CERT_FILE`, delivered in a Docker volume) and a **fake Bentra** (token exchange + org API). Containers reach them as `authkit.test` / `bentra.test` via `host-gateway`. No real WorkOS, Bentra or credential is involved.

| Area | Checks |
|---|---|
| runtime | user 1000, only port 8000, entrypoint, HEALTHCHECK healthy, `/healthz` version, no capabilities, read-only `/app`, SIGTERM stops it promptly, a bad config exits 2 with a message; the shared container's log has no error and none of the tokens or secrets the tests used |
| protocol (HTTP) | `initialize` negotiates every handshake version the installed SDK supports (`mcp_types.version`), unknown versions get a supported one, an unsupported version header is refused; the SDK client connects in `legacy`, `auto` and each modern version, lists exactly the tools this checkout registers and calls one; unknown tool, malformed arguments, parse error, non-JSON-RPC, batch, unknown method; 20 concurrent users; a slow Bentra times out as a tool error (`BENTRA_TIMEOUT_SECONDS`); a client giving up leaves the server serving; GET stream and DELETE get 405 (stateless) |
| protocol (stdio) | `docker run -i` with the SDK stdio client: handshake, tools, a call with the personal token, an invalid call |
| authentication | valid token; missing, malformed, expired, not-yet-valid, other issuer, other AuthKit environment, other audience, missing `sub`/`exp`/`aud`/`iss`, another key, unknown `kid`, `alg: none`, HS256 keyed with the public key → 401 with `WWW-Authenticate` pointing at the metadata; Protected Resource Metadata; unknown `Host` refused even when signed in; AuthKit down on a cold start fails closed |
| tenant wiring | an org Bentra refuses gets no API call; a path-like `org` is refused; two users interleaved each carry their own delegated token; the AuthKit token goes only to the exchange (with the service token), never to the API |

Run it locally against any image digest (Docker needed; `docker login ghcr.io` for GHCR):

```bash
MCP_IMAGE=ghcr.io/bentrallc/mcp@sha256:<digest> MCP_PLATFORM=linux/arm64 \
  uv run pytest -m container tests/container
```

Or against a local build: run `docker run -d -p 127.0.0.1:5000:5000 registry:2`, build with `docker buildx build --platform linux/arm64,linux/amd64 --sbom=true --provenance=mode=max -t localhost:5000/mcp:dev --push .`, and use that digest. Docker Desktop also runs `linux/amd64` under emulation (the release runs it natively).

**A failed container test:** the `container-tests-<arch>` artifact has `junit.xml` and `logs/` (each container's log). The failing assertion names the check.

## Vulnerability policy

Docker Scout, per platform (`scan` job):

| Finding | Effect |
|---|---|
| CRITICAL (fixed or not) | **blocks** |
| HIGH with a fixed version | **blocks** |
| HIGH without a fix, MEDIUM, LOW | reported (`scout-<arch>` artifact, `all.sarif.json`) |
| CISA Known Exploited Vulnerabilities | listed in `kev.sarif.json`; blocks if CRITICAL or fixable HIGH |

The gates use `exit-code`, and the job fails if Scout wrote no report: a login failure or scanner error stops the release. CI also runs `uv audit` on every pull request (a fixable advisory in a locked package fails it).

**Exceptions** are OpenVEX statements in `.github/vex/` (template and rules in its README), added by pull request: one CVE in one exact package version, product `pkg:docker/bentrallc/mcp?repository_url=ghcr.io`, `status: not_affected` with a justification and evidence, author an `@bentralabs.com` address (no other author is accepted). No ignore files or broad filters.

## Inspecting and verifying an image

```bash
D=sha256:<digest>   # from the release notes or the run summary
docker buildx imagetools inspect ghcr.io/bentrallc/mcp@$D                                   # platforms
docker buildx imagetools inspect ghcr.io/bentrallc/mcp@$D --format '{{json .SBOM}}'         # SPDX SBOM
docker buildx imagetools inspect ghcr.io/bentrallc/mcp@$D --format '{{json .Provenance}}'   # SLSA provenance
docker scout cves registry://ghcr.io/bentrallc/mcp@$D --platform linux/amd64                # vulnerabilities now
az acr manifest list-metadata -r acrbentraprod -n bentra-mcp --orderby time_desc -o table
cosign verify acrbentraprod.azurecr.io/bentra-mcp@$D \
  --certificate-identity https://github.com/bentraLLC/bentra-mcp/.github/workflows/release.yml@refs/heads/main \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com
```

Deploy by digest, after `cosign verify`.

## Configuration

Repository **variables**: `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`, `ACR_NAME` (`acrbentraprod`), `DOCKERHUB_USERNAME`. **Secret**: `DOCKERHUB_TOKEN` (Docker Hub personal access token, read-only; only the release's `scan` job reads it; pull requests never see it).

Azure: the `id-bentra-github-release` managed identity (terraform-azurerm-bentra `bootstrap/github_release.tf`) has a federated credential for this repository's `main` (`repo:bentraLLC@278870916/bentra-mcp@1403354421:ref:refs/heads/main`, issuer `https://token.actions.githubusercontent.com`, audience `api://AzureADTokenExchange`) and AcrPush on `acrbentraprod`, which also covers the cosign signature push. A pull request, another branch or a tag gets a different subject and no token.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| prepare: version mismatch | Bump `pyproject.toml`, `server.VERSION` (and `client.USER_AGENT`), merge, run again |
| prepare: tag or release exists / main moved | Pick the next version / run again on main's new head |
| ci: tool contract `OVERRIDES` | A new tool needs arguments the schema can't express: add them to `tests/tool_args.py` |
| ci: `uv audit` | `uv lock -P <package>==<fixed>` (two-week cooldown) |
| ci: gitleaks | Rotate the secret first; then decide on history |
| scan: gate failed | `scout-<arch>` artifact; rebuild (`APT_REFRESH`), `uv lock -P`, or bump the base image; exceptions only per the policy |
| scan: no report / unauthorized | `DOCKERHUB_*` missing or expired, or Scout is down; re-run when back |
| test: setup fails, container never healthy | `container-tests-<arch>/logs/<name>.log`. On a self-hosted runner, check that containers reach the runner process through `host-gateway` |
| test: an assertion | See "A failed container test" |
| promote: `azure/login` | Variables unset, or the OIDC subject doesn't match (`gh api repos/bentraLLC/bentra-mcp/actions/oidc/customization/sub`) |
| promote: ACR has another digest | Not expected; the release stops. Don't promote by hand |
| promote: cosign failed | Sigstore outage; re-run failed jobs (safe until `X.Y.Z` is tagged) |
| release: failed | Image is in both registries, signed and tagged: re-run the release job |
