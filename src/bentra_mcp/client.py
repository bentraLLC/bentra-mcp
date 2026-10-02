"""Thin async client for Bentra's token API. Turns HTTP failures into ToolErrors whose messages
tell the model (and the user) what went wrong. The token is never included in any message."""

from typing import Any

import httpx2
from mcp.server.mcpserver.exceptions import ToolError

from .config import Config

USER_AGENT = "bentra-mcp/0.1.0"


def _detail(response: httpx2.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return response.text[:300]
    if isinstance(body, dict):
        for key in ("error", "errors", "detail"):
            if body.get(key):
                return str(body[key])
    return str(body)[:300]


def error_for(response: httpx2.Response) -> ToolError:
    status = response.status_code
    detail = _detail(response)
    if status == 401:
        return ToolError(
            "Bentra rejected the API token (invalid, expired, revoked, or for another org). "
            "Create a new token in Bentra under Settings > API Access."
        )
    if status == 403:
        return ToolError(
            f"Forbidden: {detail} The API token may be missing a required scope, or your "
            "account lacks permission for this action."
        )
    if status == 404:
        return ToolError(f"Not found, or you don't have access to it: {detail}")
    if status == 409:
        return ToolError(f"Conflict: {detail}")
    if status in (400, 422):
        return ToolError(f"Bentra rejected the request: {detail}")
    return ToolError(f"Bentra returned an unexpected error (HTTP {status}). Try again later.")


class BentraClient:
    def __init__(self, config: Config, transport: httpx2.AsyncBaseTransport | None = None):
        self._config = config
        self._http = httpx2.AsyncClient(
            base_url=config.api_base,
            headers={
                "Authorization": f"Bearer {config.token}",
                "Accept": "application/json",
                "User-Agent": USER_AGENT,
            },
            timeout=config.timeout_seconds,
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def request(
        self,
        method: str,
        url: str,
        /,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
    ) -> Any:
        clean_params = {k: v for k, v in (params or {}).items() if v is not None}
        try:
            response = await self._http.request(method, url, params=clean_params, json=json)
        except httpx2.TimeoutException as exc:
            raise ToolError(f"Bentra at {self._config.url} did not respond in time.") from exc
        except httpx2.RequestError as exc:
            raise ToolError(f"Could not reach Bentra at {self._config.url}.") from exc
        if response.status_code >= 400:
            raise error_for(response)
        if not response.content:
            return {"success": True}
        return response.json()

    async def get(self, url: str, /, **params: Any) -> Any:
        return await self.request("GET", url, params=params)

    async def post(self, path: str, body: dict[str, Any] | None = None) -> Any:
        return await self.request("POST", path, json=body or {})

    async def put(self, path: str, body: dict[str, Any]) -> Any:
        return await self.request("PUT", path, json=body)

    async def patch(self, path: str, body: dict[str, Any]) -> Any:
        return await self.request("PATCH", path, json=body)

    async def delete(self, url: str, /, **params: Any) -> Any:
        return await self.request("DELETE", url, params=params)
