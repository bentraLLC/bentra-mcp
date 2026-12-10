# CI, image publishing, releases and deploys

How bentra-mcp is tested, built, released and deployed. Workflows are in `.github/workflows/`.

| Event | Workflow | Runs | Publishes |
|---|---|---|---|
| Pull request | `ci.yml`, `pr-title.yml` | test (ruff, unit + tool contract suite), security (dependency audit, gitleaks), chart (Helm lint, kubeconform), DCO; the title is a Conventional Commit | nothing |
| Push to `main` (merged pull request) | `release.yml` (calls `ci.yml`, then `deploy.yml`) | prepare (semantic-release) + ci → build → scan + test → promote → release → deploy | when the commits call for a version: one signed digest in GHCR and ACR as `<version>`, the Helm chart, git tag `v<version>`, GitHub Release, then production (`bentra-prod-mcp`) |
| Manual, from `main` | `deploy.yml` | deploy (or roll back to) a released version | production |

Nobody picks a version and nobody deploys by hand. A tag pushed by hand publishes nothing, and the `v*` tag ruleset refuses it anyway. Production (Azure Container Apps) runs only an image that `release.yml` promoted to `acrbentraprod.azurecr.io/bentra-mcp` and signed.

## Releasing

1. **Title the pull request** as a Conventional Commit (`pr-title` checks it). It is squash-merged, and the title becomes the commit on `main` that decides the version:

   | Commits since the last tag include | Next version |
   |---|---|
   | `type!:` or a `BREAKING CHANGE:` footer | major |
   | `feat:` | minor |
   | `fix:` or `perf:` | patch |
   | only `docs:`, `test:`, `ci:`, `build:`, `chore:`, `refactor:`, `style:` | none: nothing is released or deployed |

2. **Merge.** The Release run starts on its own. Check it once in a while: `gh run list -R bentraLLC/bentra-mcp -w release.yml -L 1`. Its summary shows the version, digest, each stage and the deploy result.

3. **If it failed**, read the run summary:
   - **Before the tag** (prepare through promote): nothing was tagged or deployed. Fix in a new pull request titled `fix:`, `ci:` or `build:` and merge it. The next run computes from the same last tag and cuts the **same version**. A transient failure: **Re-run failed jobs**.
   - **deploy `rolled_back`:** production is back on the previous image. Fix in a pull request; the next version deploys.
   - **deploy `rollback_failed`:** production needs a person; see "Deploy and roll back".

semantic-release (`.releaserc.json`, `.github/scripts/next_release.mjs`, versions pinned in `release.yml`) **only computes**: it runs as a dry run, and no plugin commits or pushes. The tag is created last, by the `release` job. The version is not in the source:
- `pyproject.toml` and the chart stay at `0.0.0`.
- Each job that builds or tests the release stamps the version into its checkout (`.github/scripts/stamp_version.sh`: `uv version`, the chart's `version`/`appVersion`/image tag).
- The server reports the installed package's version (`importlib.metadata`) in `/healthz`, `serverInfo` and the User-Agent.
- The GitHub Release notes (semantic-release's, grouped by type) are the changelog.

The image is built **once**; every later job works on that digest, and nothing reaches ACR unless every check before it passed.

| Job | Runner | What it does | Blocks the release when |
|---|---|---|---|
| prepare | `ubuntu-24.04` | runs on `main`; semantic-release computes the version and notes; tag and release `v<version>` unused; records the SDK version, protocol versions and tool count for the summary | any check fails. No release-worthy commits: every later job but ci is skipped |
| ci | GitHub-hosted | the whole `ci.yml`, in parallel with prepare | any CI check fails |
| build | `ubuntu-24.04` | stamps the version; buildx `linux/amd64` + `linux/arm64` to GHCR as `candidate-<7>` only, with SBOM (`sbom: true`) and SLSA provenance (`provenance: mode=max`); `check_image_index.sh` confirms both platforms and attestations | a platform or attestation is missing |
| scan | `ubuntu-24.04`, per platform | Docker Scout on `registry://ghcr.io/bentrallc/mcp@<digest>` | see "Vulnerability policy" |
| test | `ubuntu-24.04` (amd64, what Azure runs), `ubuntu-24.04-arm` (arm64) | the container suite against the candidate (below) | any test fails |
| promote | `ubuntu-24.04`, the only job with Azure access | `X.Y.Z` free in both registries; copy to `ACR:candidate-<7>`; ACR digest must equal the tested digest; platforms/SBOM/provenance re-checked in ACR; cosign signs the digest in ACR and GHCR and verifies both; then tags `X.Y.Z` | any check fails |
| release | `ubuntu-24.04` | Helm chart stamped with the version, pushed to `oci://ghcr.io/bentrallc/charts`; `gh release create v<version>` (creates the tag) with the semantic-release notes, digests and verify command | |
| deploy | `ubuntu-24.04` | `deploy.yml` with the version and digest (below) | not a release blocker: its result is in the summary |
| summary | `ubuntu-24.04`, always | version, previous version, commit, SDK and protocol versions, transports, tools, digest, each stage, container results per area and platform, ACR digest | |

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

## Deploy and roll back (`deploy.yml`)

`release.yml` calls it after the GitHub Release. Run it by hand to deploy a released version again or roll back to an older one:

```bash
gh workflow run deploy.yml -R bentraLLC/bentra-mcp --ref main -f version=X.Y.Z
gh workflow run deploy.yml -R bentraLLC/bentra-mcp --ref main -f version=X.Y.Z -f drill_rollback=true   # rollback drill
```

It runs on GitHub-hosted `ubuntu-24.04`, one deploy at a time. The steps are in `.github/scripts/aca_rollout.sh`, the same script as Bentra's:

1. **Check.** A GitHub Release `vX.Y.Z` exists. The digest is what `X.Y.Z` points at in GHCR, or the one release.yml passed. `cosign verify` checks the GHCR digest against `release.yml@refs/heads/main`.
2. **Baseline.** The script records the image `bentra-prod-mcp` runs now. That is the rollback target.
3. **Update.** `az containerapp update --image acrbentraprod.azurecr.io/bentra-mcp@<digest>` (single revision mode; the readiness probe is `/healthz`). The new revision must be `Provisioned`, `Healthy`, `Running` and the latest ready revision within 10 min.
4. **Health gate.** `GET https://mcp.bentralabs.com/healthz` must report `status: ok` and `version: X.Y.Z`, 6 times in a row 20 s apart within 10 min. Then the replicas must be ready with 0 restarts.
5. **Rollback** on any failure: the app goes back to the baseline image, which must become healthy and answer `/healthz` with a version other than `X.Y.Z`.
   - Container logs are **not** printed: this repository's Actions logs are public. Read them with `az containerapp logs show -n bentra-prod-mcp -g rg-bentra-prod --type console`.

Results: `deployed`, `rolled_back`, `rollback_failed`, `drill_rolled_back`. The drill deploys, rolls back on purpose and passes only if the baseline comes back healthy.

**By hand** (if the workflow can't run): `az containerapp update -n bentra-prod-mcp -g rg-bentra-prod --image acrbentraprod.azurecr.io/bentra-mcp@<previous digest>`, after `cosign verify`.

## Configuration

Repository **variables**:
- from terraform-azurerm-bentra `bootstrap/` `terraform output github_release_variables`: `AZURE_CLIENT_ID`, `AZURE_DEPLOY_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`, `ACR_NAME` (`acrbentraprod`);
- `AZURE_RESOURCE_GROUP` (`rg-bentra-prod`) and `MCP_BASE_URL` (`https://mcp.bentralabs.com`, the health gate);
- `DOCKERHUB_USERNAME`. **Secret**: `DOCKERHUB_TOKEN` (Docker Hub personal access token, read-only; only the release's `scan` job reads it; pull requests never see it).

Azure: the `id-bentra-github-release` managed identity (terraform-azurerm-bentra `bootstrap/github_release.tf`) has a federated credential for this repository's `main` (`repo:bentraLLC@278870916/bentra-mcp@1403354421:ref:refs/heads/main`, issuer `https://token.actions.githubusercontent.com`, audience `api://AzureADTokenExchange`) and AcrPush on `acrbentraprod`, which also covers the cosign signature push. A pull request, another branch or a tag gets a different subject and no token. `deploy.yml` signs in as `id-bentra-github-deploy` (`bootstrap/github_deploy.tf`), which has the same subject. Its only role is the custom "Bentra Container App Deployer" on the apps and the Container Apps environment. It has no registry role, and the release identity has no Container Apps role.

**Rulesets** (public repository, so available on GitHub Free):
- `main` (`.github/rulesets/main.json`): changes only through a squash-merged pull request; required checks `test`, `security`, `chart`, `dco` and `pr-title`; no force push or deletion; linear history. Repository admins can bypass only through a pull request (to merge with a failing check in an emergency), never by pushing.
- `v*` tags (`.github/rulesets/tags.json`): creation, update and deletion are blocked for everyone but the GitHub Actions app, so only `release.yml` tags.

Merge settings: squash only, with the pull request title as the commit message. Recreate them with the commands in "Rulesets setup" below.

### Rulesets setup

```bash
gh api -X PATCH repos/bentraLLC/bentra-mcp -F allow_squash_merge=true -F allow_merge_commit=false \
  -F allow_rebase_merge=false -f squash_merge_commit_title=PR_TITLE \
  -f squash_merge_commit_message=PR_BODY -F delete_branch_on_merge=true
gh api -X POST repos/bentraLLC/bentra-mcp/rulesets --input .github/rulesets/main.json
gh api -X POST repos/bentraLLC/bentra-mcp/rulesets --input .github/rulesets/tags.json
```

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| prepare: no release, but one was expected | The titles since the last tag are all non-releasing types; the next `feat:`/`fix:` releases them all |
| prepare: no release, "main moved" in the log | Another merge landed during the run; its queued run releases both |
| prepare: tag or release exists | Someone created it outside the workflow; delete it if nothing was published from it |
| pr-title: not a Conventional Commit | Edit the pull request title |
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
| release: failed | Image is in both registries, signed and tagged: re-run failed jobs (release, then deploy) |
| deploy: `azure/login` / AuthorizationFailed | `AZURE_DEPLOY_CLIENT_ID` unset, or the deployer role assignment missing (`terraform apply` in terraform-azurerm-bentra `deploy/`) |
| deploy: health gate never sees the version | Cloudflare may challenge GitHub's runners (user agent `bentra-deploy`), or the new revision isn't taking traffic: `az containerapp revision list -n bentra-prod-mcp -g rg-bentra-prod -o table` |
| deploy: `rolled_back` | Production is on the previous image. Read the failed revision's logs with `az` (not printed here: public logs); fix in a pull request |
| deploy: `rollback_failed` | Roll back by hand ("Deploy and roll back") |
