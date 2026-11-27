"""Tokens and requests for the container tests. Every token minted here is remembered, so the
server's logs can be checked for any of them at the end."""

from contextlib import asynccontextmanager

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from ..hosted import sign
from .fakes import KID

MINTED: set[str] = set()
ACCEPT = {"accept": "application/json, text/event-stream", "content-type": "application/json"}
HANDSHAKE_VERSION = "2025-11-25"


def token(authkit, resource, *, headers=None, **claims) -> str:
    """A token as AuthKit would issue it for this server, with `claims` overriding."""
    claims = {"iss": f"https://{authkit.domain}", "aud": resource, **claims}
    minted = sign(headers={"kid": KID, **(headers or {})}, **claims)
    MINTED.add(minted)
    return minted


def rpc(method: str, params: dict | None = None, id: int = 1) -> dict:
    return {"jsonrpc": "2.0", "id": id, "method": method, "params": params or {}}


def post(http: httpx2.Client, body, bearer: str | None, version: str | None = HANDSHAKE_VERSION):
    headers = dict(ACCEPT)
    if bearer:
        headers["authorization"] = f"Bearer {bearer}"
    if version:
        headers["mcp-protocol-version"] = version
    if isinstance(body, bytes):
        return http.post("/mcp", headers=headers, content=body)
    return http.post("/mcp", headers=headers, json=body)


def call(http, bearer, name, arguments=None, id=1):
    response = post(
        http, rpc("tools/call", {"name": name, "arguments": arguments or {}}, id), bearer
    )
    assert response.status_code == 200, response.text
    return response.json()


@asynccontextmanager
async def sdk_client(url: str, bearer: str, mode: str):
    """The MCP Python SDK's own client over the container's streamable HTTP transport."""
    async with httpx2.AsyncClient(
        headers={"authorization": f"Bearer {bearer}"}, timeout=30
    ) as http:
        async with Client(
            streamable_http_client(f"{url}/mcp", http_client=http), mode=mode
        ) as client:
            yield client
