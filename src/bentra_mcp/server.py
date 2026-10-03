"""The Bentra MCP server: registers toolsets, the form schema resource, and guided prompts, over
stdio (personal API token) or streamable HTTP (hosted, WorkOS AuthKit sign-in)."""

import json
import sys
from typing import Any
from urllib.parse import urlsplit

from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from mcp_types import ToolAnnotations
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp

from .auth import AuthKitTokenVerifier, RateLimiter
from .client import BentraClient
from .config import Config, ConfigError, load_config
from .credentials import ExchangedCredentials, StaticCredentials
from .tools import ToolSpec, files, read, requests, runs, variables, workflows

VERSION = "0.2.0"
TOOLSET_BUILDERS = {
    "workflows": workflows.build,
    "files": files.build,
    "variables": variables.build,
    "requests": requests.build,
    "runs": runs.build,
}

INSTRUCTIONS = """\
Bentra runs infrastructure workflows. Everything you do here runs as the signed-in user, with
exactly their permissions.

- Every tool takes an optional `org` (organization slug). If the user belongs to several
  organizations, call list_organizations and ask which one to use.
- A workflow is `request` (people submit a form, optionally approved before it runs) or `job`
  (run manually, by API, or on a schedule).
- Workflows created here store their files in Bentra. Steps live in
  `.bento/workflow/workflow.yml`:
      name: "..."
      steps:
        - name: "Step name"
          run: |
            #!/bin/bash
            set -e
            echo "$BUCKET_NAME"
  Each step's `run` is executed with bash. Python dependencies go in `requirements.txt`.
- Request workflows also have `.bento/form/form.yml`. Read the `bentra://schemas/form` resource
  before writing it: it is the exact JSON schema Bentra validates against. Each form field's
  `id` reaches the steps as an UPPER_CASE environment variable (lists comma-joined, booleans
  `true`/`false`), and all answers are in `bento_inputs.json`.
- File edits change a draft. Call publish_version to make them the version that runs.
- Workflow and collection variables also become environment variables. Secret values are
  write-only; never ask the user to paste a secret into chat if they can set it in Bentra.
- Before creating or changing anything, confirm the plan with the user.
"""

CREATE_REQUEST_WORKFLOW = """\
Help me set up a Bentra request workflow: a form people fill in that runs automation.

What I want: {goal}

Work through it in this order, checking with me before each change:
1. If I belong to several organizations (list_organizations), ask which one to use.
2. Ask what the form must collect (field, type, required, allowed values), who should approve
   submissions (if anyone), and what the steps must do, until nothing is ambiguous.
3. Read the bentra://schemas/form resource. Draft form.yml and workflow.yml and show them to me.
4. After I agree: create_workflow (type `request`), update_file for `.bento/form/form.yml` and
   `.bento/workflow/workflow.yml`, add any variables, then publish_version.
5. Apply approval and intake settings with update_workflow_settings.
6. Summarize what was created and how to submit the form.
"""


def tool_annotations(spec: ToolSpec) -> ToolAnnotations:
    return ToolAnnotations(
        readOnlyHint=spec.read_only,
        destructiveHint=spec.destructive if not spec.read_only else False,
        idempotentHint=spec.idempotent,
        openWorldHint=False,
    )


def build_client(config: Config) -> BentraClient:
    if config.transport == "http":
        return BentraClient(
            config,
            ExchangedCredentials(config),
            limiter=RateLimiter(config.rate_per_minute, config.rate_burst),
        )
    return BentraClient(config, StaticCredentials(config))


def build_server(config: Config, client: BentraClient | None = None) -> MCPServer:
    client = client or build_client(config)
    auth_kwargs = {}
    if config.transport == "http":
        auth_kwargs = {
            "token_verifier": AuthKitTokenVerifier(config),
            "auth": AuthSettings(
                issuer_url=f"https://{config.authkit_domain}",
                resource_server_url=config.resource_url,
                validate_token_resource=True,
            ),
        }
    server = MCPServer(
        name="bentra",
        title="Bentra",
        instructions=INSTRUCTIONS,
        version=VERSION,
        **auth_kwargs,
    )

    async def list_organizations() -> dict[str, Any]:
        """Bentra organizations you can act in. Pass one's `slug` as `org` to other tools."""
        return {"organizations": await client.credentials.organizations()}

    server.add_tool(list_organizations, annotations=tool_annotations(read(list_organizations)))

    for toolset in config.toolsets:
        for spec in TOOLSET_BUILDERS[toolset](client):
            if config.read_only and not spec.read_only:
                continue
            server.add_tool(spec.fn, annotations=tool_annotations(spec))

    @server.resource(
        "bentra://schemas/form",
        name="form-schema",
        title="Bentra form.yml JSON schema",
        description="JSON Schema (draft 2020-12) that .bento/form/form.yml must satisfy.",
        mime_type="application/schema+json",
    )
    async def form_schema() -> str:
        # The schema is the same in every org; read it through any org the user can access.
        org = client.credentials.default_org()
        if org is None:
            orgs = await client.credentials.organizations()
            org = orgs[0]["slug"] if orgs else None
        return json.dumps(await client.get(org, "schemas/form/"), indent=2)

    if not config.read_only and {"workflows", "files"} <= set(config.toolsets):

        @server.prompt(
            name="create_request_workflow",
            title="Create a request workflow",
            description="Gather requirements, then build a form-driven workflow step by step.",
        )
        def create_request_workflow(goal: str) -> str:
            return CREATE_REQUEST_WORKFLOW.format(goal=goal)

    @server.custom_route("/healthz", methods=["GET"], include_in_schema=False)
    async def healthz(request: Request) -> JSONResponse:
        return JSONResponse({"status": "ok", "version": VERSION})

    return server


def transport_security(config: Config) -> TransportSecuritySettings:
    """Only answer for the public host name(s) (DNS-rebinding protection)."""
    hosts = list(config.allowed_hosts) or [urlsplit(config.resource_url).netloc]
    return TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=hosts)


def http_app(config: Config, server: MCPServer | None = None) -> ASGIApp:
    server = server or build_server(config)
    return server.streamable_http_app(
        streamable_http_path=urlsplit(config.resource_url).path or "/mcp",
        stateless_http=True,
        json_response=True,
        transport_security=transport_security(config),
        host=config.host,
    )


def main() -> None:
    try:
        config = load_config()
    except ConfigError as exc:
        print(f"bentra-mcp: {exc}", file=sys.stderr)  # noqa: T201
        sys.exit(2)
    if config.transport == "stdio":
        build_server(config).run("stdio")
        return
    import uvicorn

    uvicorn.run(
        http_app(config),
        host=config.host,
        port=config.port,
        proxy_headers=True,
        forwarded_allow_ips="*",
        log_level="info",
    )
