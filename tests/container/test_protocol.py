"""MCP over the container's real streamable HTTP transport: version negotiation for every
version the installed SDK supports, tools/list and tools/call, JSON-RPC errors, concurrency,
timeouts and connection handling."""

import json
import time
from concurrent.futures import ThreadPoolExecutor

import anyio
import httpx2
import pytest
from mcp_types.version import (
    HANDSHAKE_PROTOCOL_VERSIONS,
    MODERN_PROTOCOL_VERSIONS,
    SUPPORTED_PROTOCOL_VERSIONS,
)

from bentra_mcp.server import VERSION, build_server

from ..hosted import HTTP_CONFIG
from .conftest import RESOURCE
from .helpers import call, post, rpc, sdk_client, token

pytestmark = [pytest.mark.container, pytest.mark.anyio]


@pytest.fixture
def bearer(authkit):
    return token(authkit, RESOURCE)


def _initialize(version: str) -> dict:
    return rpc(
        "initialize",
        {
            "protocolVersion": version,
            "capabilities": {},
            "clientInfo": {"name": "bentra-release-test", "version": "1"},
        },
    )


async def _registered() -> set[str]:
    return {t.name for t in await build_server(HTTP_CONFIG).list_tools()}


# What the image must serve: the tools this checkout registers in hosted mode.
EXPECTED_TOOLS = anyio.run(_registered)


def test_the_sdk_supports_versions_this_suite_covers():
    assert set(SUPPORTED_PROTOCOL_VERSIONS) <= set(HANDSHAKE_PROTOCOL_VERSIONS) | set(
        MODERN_PROTOCOL_VERSIONS
    )
    assert HANDSHAKE_PROTOCOL_VERSIONS and MODERN_PROTOCOL_VERSIONS


@pytest.mark.parametrize("version", HANDSHAKE_PROTOCOL_VERSIONS)
def test_initialize_negotiates_each_handshake_version(http, bearer, version):
    response = post(http, _initialize(version), bearer, version=None)
    assert response.status_code == 200, response.text
    result = response.json()["result"]
    assert result["protocolVersion"] == version
    assert result["serverInfo"]["name"] == "bentra"
    assert result["serverInfo"]["version"] == VERSION
    assert "tools" in result["capabilities"]
    assert "mcp-session-id" not in response.headers  # stateless: no session to hijack


def test_initialize_with_an_unknown_version_gets_a_supported_one(http, bearer):
    response = post(http, _initialize("1999-01-01"), bearer, version=None)
    assert response.status_code == 200, response.text
    assert response.json()["result"]["protocolVersion"] in HANDSHAKE_PROTOCOL_VERSIONS


def test_an_unsupported_protocol_version_header_is_refused(http, bearer):
    response = post(http, rpc("tools/list"), bearer, version="1999-01-01")
    assert response.status_code == 400
    assert "error" in response.json()


@pytest.mark.parametrize("mode", ["legacy", "auto", *MODERN_PROTOCOL_VERSIONS])
async def test_the_sdk_client_lists_and_calls_tools(server, bearer, bentra, mode):
    async with sdk_client(server.url, bearer, mode) as client:
        assert client.protocol_version in SUPPORTED_PROTOCOL_VERSIONS
        if mode != "auto":
            expected = HANDSHAKE_PROTOCOL_VERSIONS[-1] if mode == "legacy" else mode
            assert client.protocol_version == expected
        tools = (await client.list_tools()).tools
        assert {t.name for t in tools} == EXPECTED_TOOLS
        result = await client.call_tool("list_organizations", {})
    assert not result.is_error
    assert result.structured_content["organizations"][0]["slug"] == "acme"


def test_tools_list_matches_the_server_registration(http, bearer):
    response = post(http, rpc("tools/list"), bearer)
    tools = response.json()["result"]["tools"]
    assert {t["name"] for t in tools} == EXPECTED_TOOLS
    for tool in tools:
        assert tool["description"] and tool["inputSchema"]["type"] == "object"


def test_a_read_only_tool_call_reaches_bentra(http, bearer, bentra):
    result = call(http, bearer, "list_workflows", {"org": "acme"})["result"]
    assert result["isError"] is False, result
    assert [c.path.split("?")[0] for c in bentra.api_calls()] == ["/orgs/acme/api/v1/workflows/"]


def test_an_unknown_tool_is_an_error(http, bearer):
    body = call(http, bearer, "no_such_tool")
    assert body.get("error") or body["result"]["isError"]


def test_malformed_arguments_are_rejected_before_bentra(http, bearer, bentra):
    result = call(http, bearer, "get_workflow", {"workflow_id": {"not": "a uuid"}})["result"]
    assert result["isError"] is True
    assert bentra.api_calls() == []


@pytest.mark.parametrize(
    ("body", "status", "code"),
    [
        (b"{not json", 400, -32700),
        (b'{"id": 1, "method": "tools/list"}', 400, None),  # no "jsonrpc"
        (b'[{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}]', 400, None),  # batch
        (json.dumps(rpc("no/such/method")).encode(), 200, -32601),
    ],
    ids=["parse-error", "not-json-rpc", "batch", "unknown-method"],
)
def test_invalid_json_rpc(http, bearer, body, status, code):
    response = post(http, body, bearer)
    assert response.status_code == status
    error = response.json()["error"]
    if code is not None:
        assert error["code"] == code
    assert "Traceback" not in response.text


def test_concurrent_calls_from_different_users_stay_separate(server, authkit, bentra):
    subjects = [f"grant-{n:02d}" for n in range(20)]

    def one(subject):
        with httpx2.Client(base_url=server.url, timeout=30) as http:
            return call(
                http, token(authkit, RESOURCE, sub=subject), "list_workflows", {"org": "acme"}
            )

    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(one, subjects))
    assert all(r["result"]["isError"] is False for r in results)
    seen = {c.headers.get("Authorization") for c in bentra.api_calls()}
    assert seen == {f"Bearer delegated-{s}-acme" for s in subjects}


def test_a_slow_bentra_times_out_as_a_tool_error(http, bearer, bentra):
    bentra.delay_seconds = 6  # the container runs with BENTRA_TIMEOUT_SECONDS=3
    start = time.monotonic()
    result = call(http, bearer, "list_workflows", {"org": "acme"})["result"]
    assert result["isError"] is True
    assert "did not respond in time" in result["content"][0]["text"]
    assert time.monotonic() - start < 6


def test_a_client_that_gives_up_leaves_the_server_serving(server, bearer, bentra):
    bentra.delay_seconds = 2
    with (
        httpx2.Client(base_url=server.url, timeout=0.5) as impatient,
        pytest.raises(httpx2.TimeoutException),
    ):
        call(impatient, bearer, "list_workflows", {"org": "acme"})
    bentra.delay_seconds = 0
    with httpx2.Client(base_url=server.url, timeout=30) as http:
        assert call(http, bearer, "list_organizations")["result"]["isError"] is False
    assert server.state()["Status"] == "running"


def test_get_stream_and_delete_are_refused(http, bearer):
    with _no_hang():
        response = http.get(
            "/mcp",
            headers={"accept": "text/event-stream", "authorization": f"Bearer {bearer}"},
            timeout=5,
        )
    assert response.status_code == 405
    assert http.delete("/mcp", headers={"authorization": f"Bearer {bearer}"}).status_code == 405


class _no_hang:
    def __enter__(self):
        return self

    def __exit__(self, kind, value, traceback):
        if kind is not None and issubclass(kind, httpx2.TimeoutException):
            raise AssertionError("GET /mcp held the connection open (no response in 5 s)")
        return False
