"""The Bentra MCP server: registers toolsets, the form schema resource, and guided prompts."""

import json
import sys

from mcp.server.mcpserver import MCPServer
from mcp_types import ToolAnnotations

from .client import BentraClient
from .config import Config, ConfigError, load_config
from .tools import ToolSpec, files, requests, runs, variables, workflows

TOOLSET_BUILDERS = {
    "workflows": workflows.build,
    "files": files.build,
    "variables": variables.build,
    "requests": requests.build,
    "runs": runs.build,
}

INSTRUCTIONS = """\
Bentra runs infrastructure workflows. Everything you do here runs as the user who owns the API
token, with exactly their permissions.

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
1. Ask what the form must collect (field, type, required, allowed values), who should approve
   submissions (if anyone), and what the steps must do, until nothing is ambiguous.
2. Read the bentra://schemas/form resource. Draft form.yml and workflow.yml and show them to me.
3. After I agree: create_workflow (type `request`), update_file for `.bento/form/form.yml` and
   `.bento/workflow/workflow.yml`, add any variables, then publish_version.
4. Apply approval and intake settings with update_workflow_settings.
5. Summarize what was created and how to submit the form.
"""


def tool_annotations(spec: ToolSpec) -> ToolAnnotations:
    return ToolAnnotations(
        readOnlyHint=spec.read_only,
        destructiveHint=spec.destructive if not spec.read_only else False,
        idempotentHint=spec.idempotent,
        openWorldHint=False,
    )


def build_server(config: Config, client: BentraClient | None = None) -> MCPServer:
    client = client or BentraClient(config)
    server = MCPServer(name="bentra", title="Bentra", instructions=INSTRUCTIONS, version="0.1.0")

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
        return json.dumps(await client.get("schemas/form/"), indent=2)

    if not config.read_only and {"workflows", "files"} <= set(config.toolsets):

        @server.prompt(
            name="create_request_workflow",
            title="Create a request workflow",
            description="Gather requirements, then build a form-driven workflow step by step.",
        )
        def create_request_workflow(goal: str) -> str:
            return CREATE_REQUEST_WORKFLOW.format(goal=goal)

    return server


def main() -> None:
    try:
        config = load_config()
    except ConfigError as exc:
        print(f"bentra-mcp: {exc}", file=sys.stderr)  # noqa: T201
        sys.exit(2)
    build_server(config).run("stdio")
