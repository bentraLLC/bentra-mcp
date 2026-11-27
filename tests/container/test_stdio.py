"""The image's stdio transport (a personal API token, one org), driven by the SDK's stdio client
through `docker run -i`."""

import os

import pytest
from mcp import Client, StdioServerParameters
from mcp_types.version import HANDSHAKE_PROTOCOL_VERSIONS

from .conftest import HARDENED
from .fakes import BENTRA_HOST

pytestmark = [pytest.mark.container, pytest.mark.anyio]
API_TOKEN = "stdio-personal-token-secret"


async def test_stdio_lists_tools_and_calls_one(platform_ref, platform, bentra):
    params = StdioServerParameters(
        command="docker",
        # The SDK starts the command with only an allowlist of variables (PATH, HOME, ...), so
        # the docker CLI would lose DOCKER_HOST and miss a daemon that isn't on the default
        # socket (the self-hosted runners' Docker-in-Docker sidecar). These configure the CLI
        # on the runner only; the container's own environment is the -e flags below.
        env={k: v for k, v in os.environ.items() if k.startswith("DOCKER_")},
        args=[
            "run",
            "-i",
            "--rm",
            "--platform",
            platform,
            *HARDENED,
            "--add-host",
            f"{BENTRA_HOST}:host-gateway",
            "-e",
            "BENTRA_TRANSPORT=stdio",
            "-e",
            f"BENTRA_URL={bentra.url}",
            "-e",
            "BENTRA_ORG=acme",
            "-e",
            f"BENTRA_API_TOKEN={API_TOKEN}",
            platform_ref,
        ],
    )
    async with Client(params, mode="legacy") as client:
        assert client.protocol_version == HANDSHAKE_PROTOCOL_VERSIONS[-1]
        tools = (await client.list_tools()).tools
        assert len(tools) > 100
        result = await client.call_tool("list_workflows", {})
        assert not result.is_error
        missing = await client.call_tool("get_workflow", {"workflow_id": "not-a-uuid"})
        assert missing.is_error
    (api_call,) = bentra.api_calls()
    assert api_call.path.startswith("/orgs/acme/api/v1/workflows/")
    assert api_call.headers["Authorization"] == f"Bearer {API_TOKEN}"
