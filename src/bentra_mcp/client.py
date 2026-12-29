"""Thin async client for Bentra's token API. Resolves which organization a call targets, picks
that org's token from the credentials, and turns HTTP failures into ToolErrors that tell the
model (and the user) what went wrong. Tokens never appear in any message."""

import math
import re
from importlib.metadata import version
from typing import Any

import httpx2
from mcp.server.mcpserver.exceptions import ToolError

from .auth import RateLimiter
from .config import ACCOUNT_ID, ORG_SLUG, Config
from .credentials import Credentials, cookieless_jar

USER_AGENT = f"bentra-mcp/{version('bentra-mcp')}"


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


def _stacks_in_use(response: httpx2.Response) -> str:
    """Every stack an `identity_provider_in_use` refusal lists. Its message names only a few,
    and the user has to agree to all of them before a call that detaches them."""
    if _code(response) != "identity_provider_in_use":
        return ""
    body = response.json()
    stacks = body.get("stacks") or []
    names = ", ".join(f"{s['name']} (workspace {s['workspace']}, {s['id']})" for s in stacks)
    total = body.get("stack_count") or len(stacks)
    more = f", and {total - len(stacks)} more not listed" if total > len(stacks) else ""
    return f" Stacks ({total}): {names}{more}." if stacks else ""


def _code(response: httpx2.Response) -> str | None:
    """The error's `code` in Bentra's error envelope, if it has one."""
    try:
        body = response.json()
    except ValueError:
        return None
    code = body.get("code") if isinstance(body, dict) else None
    return code if isinstance(code, str) else None


def _retry_seconds(value: object) -> int | None:
    """A wait from Bentra (the Retry-After header or the body's `retry_after`) as whole
    seconds, or None when it is missing or not a positive number."""
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        return None
    try:
        seconds = float(value)
    except ValueError:
        return None
    return math.ceil(seconds) if 0 < seconds < math.inf else None


def _rate_limited(response: httpx2.Response) -> ToolError:
    try:
        body = response.json()
    except ValueError:
        body = None
    body = body if isinstance(body, dict) else {}
    message = body.get("error")
    reached = (
        f"Bentra's rate limit was reached: {message.strip()}"
        if isinstance(message, str) and message.strip()
        else "Bentra's rate limit was reached."
    )
    seconds = _retry_seconds(response.headers.get("Retry-After")) or _retry_seconds(
        body.get("retry_after")
    )
    if seconds is None:
        wait = "a moment"
    else:
        wait = f"{seconds} second{'' if seconds == 1 else 's'}"
    return ToolError(f"{reached} Wait {wait} before retrying, not sooner.")


_UNSAFE_PATH = re.compile(r"[?#%\\]|//")


def check_path(url: str) -> None:
    """Tool paths are built from arguments (a workspace slug, an id): one that adds a
    segment, a query or an encoding would reach another endpoint than the tool's own, e.g.
    workspaces/../workflows/<id>/ from delete_workspace (audit M40)."""
    segments = url.split("/")
    if _UNSAFE_PATH.search(url) or any(s in (".", "..") for s in segments):
        raise ToolError(f"Refusing an unsafe API path: {url!r}")


def error_for(response: httpx2.Response) -> ToolError:
    status = response.status_code
    detail = _detail(response)
    if status == 401:
        return ToolError(
            "Bentra rejected the API token (invalid, expired, revoked, or for another org). "
            "Create a new token in Bentra under Settings > API Access, or sign in again."
        )
    if status == 402:
        # A plan gate or a lapsed license: Bentra's message names the feature and the plan.
        return ToolError(f"Not available on this plan: {detail}")
    if status == 403 and _code(response) == "role_above_own":
        # The caller's own role is the limit: a different token or scope wouldn't help.
        return ToolError(f"Forbidden (role_above_own): {detail}")
    if status == 403:
        return ToolError(
            f"Forbidden: {detail} The API token may be missing a required scope, or your "
            "account lacks permission for this action. Deleting needs a delete scope: a hosted "
            'sign-in only gets those when "Also allow deleting" was ticked when connecting.'
        )
    if status == 404:
        return ToolError(f"Not found, or you don't have access to it: {detail}")
    if status == 409:
        return ToolError(f"Conflict: {detail}{_stacks_in_use(response)}")
    if status in (400, 422):
        return ToolError(f"Bentra rejected the request: {detail}")
    if status == 429:
        return _rate_limited(response)
    if status == 502:
        return ToolError(f"A service Bentra depends on failed: {detail}")
    return ToolError(f"Bentra returned an unexpected error (HTTP {status}). Try again later.")


class BentraClient:
    def __init__(
        self,
        config: Config,
        credentials: Credentials,
        transport: httpx2.AsyncBaseTransport | None = None,
        limiter: RateLimiter | None = None,
    ):
        self._config = config
        self.credentials = credentials
        self._limiter = limiter
        self._http = httpx2.AsyncClient(
            base_url=config.url,
            headers={"Accept": "application/json", "User-Agent": USER_AGENT},
            cookies=cookieless_jar(),
            timeout=config.timeout_seconds,
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def resolve_org(self, org: str | None) -> str:
        """The org to act in: as given, else the default (stdio) or the user's only org."""
        if org:
            org = org.strip().lower()
            if not ORG_SLUG.match(org):
                raise ToolError(
                    f"org must be an organization ID from list_organizations, got {org!r}."
                )
            return org
        default = self.credentials.default_org()
        if default:
            return default
        orgs = await self.credentials.organizations()
        if len(orgs) == 1:
            return orgs[0]["slug"]
        if not orgs:
            raise ToolError("You don't belong to any Bentra organization in this account.")
        choices = ", ".join(f"{o['slug']} ({o['name']})" for o in orgs)  # names can repeat
        raise ToolError(f"You belong to several organizations; pass `org` as one of: {choices}.")

    async def resolve_account(self, account: str | None) -> str:
        """The account to administer: as given, else the default (stdio) or the only one."""
        if account:
            account = account.strip().lower()
            if not ACCOUNT_ID.match(account):
                raise ToolError(
                    f"account must be an account ID from list_accounts, got {account!r}."
                )
            return account
        default = self.credentials.default_account()
        if default:
            return default
        accounts = await self.credentials.accounts()
        if len(accounts) == 1:
            return accounts[0]["id"]
        if not accounts:
            raise ToolError(self.credentials.no_account_message())
        choices = ", ".join(f"{a['id']} ({a['name']})" for a in accounts)
        raise ToolError(f"You administer several accounts; pass `account` as one of: {choices}.")

    async def _send(self, method: str, url: str, token: str, **kwargs: Any) -> httpx2.Response:
        try:
            return await self._http.request(
                method, url, headers={"Authorization": f"Bearer {token}"}, **kwargs
            )
        except httpx2.TimeoutException as exc:
            raise ToolError(f"Bentra at {self._config.url} did not respond in time.") from exc
        except httpx2.RequestError as exc:
            raise ToolError(f"Could not reach Bentra at {self._config.url}.") from exc

    async def request(
        self,
        method: str,
        org: str | None,
        url: str,
        /,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
        files: dict[str, tuple[str, bytes, str]] | None = None,
        data: dict[str, str] | None = None,
    ) -> Any:
        if self._limiter is not None:
            self._limiter.check(self.credentials.caller())
        check_path(url)
        slug = await self.resolve_org(org)
        token = await self.credentials.token_for(slug)
        clean_params = {k: v for k, v in (params or {}).items() if v is not None}
        response = await self._send(
            method,
            self._config.api_base(slug) + url,
            token,
            params=clean_params,
            json=json,
            files=files,
            data=data,
        )
        if response.status_code == 401:
            self.credentials.forget(slug)
        if response.status_code >= 400:
            raise error_for(response)
        if not response.content:
            return {"success": True}
        return response.json()

    async def account_request(
        self,
        method: str,
        account: str | None,
        url: str,
        /,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
    ) -> Any:
        """A call to the account API (/api/v1/accounts/<account>/…) with an account token.
        An organization token is never sent there, and an account token never anywhere else."""
        if self._limiter is not None:
            self._limiter.check(self.credentials.caller())
        check_path(url)
        account_id = await self.resolve_account(account)
        token = await self.credentials.account_token_for(account_id)
        clean_params = {k: v for k, v in (params or {}).items() if v is not None}
        response = await self._send(
            method,
            self._config.account_api_base(account_id) + url,
            token,
            params=clean_params,
            json=json,
        )
        if response.status_code == 401:
            self.credentials.forget_account(account_id)
            raise ToolError(
                "Bentra rejected the account token (invalid, expired or revoked). Create a "
                "new one in the account console under API tokens, or sign in again."
            )
        if response.status_code >= 400:
            raise error_for(response)
        if not response.content:
            return {"success": True}
        return response.json()

    async def get(self, org: str | None, url: str, /, **params: Any) -> Any:
        return await self.request("GET", org, url, params=params)

    async def post(self, org: str | None, url: str, body: dict[str, Any] | None = None) -> Any:
        return await self.request("POST", org, url, json=body or {})

    async def put(self, org: str | None, url: str, body: dict[str, Any]) -> Any:
        return await self.request("PUT", org, url, json=body)

    async def upload(
        self,
        org: str | None,
        url: str,
        field: str,
        file: tuple[str, bytes, str],
        *,
        method: str = "PUT",
        data: dict[str, str] | None = None,
    ) -> Any:
        """Send one file (plus any plain `data` fields) as multipart/form-data."""
        return await self.request(method, org, url, files={field: file}, data=data)

    async def patch(self, org: str | None, url: str, body: dict[str, Any]) -> Any:
        return await self.request("PATCH", org, url, json=body)

    async def delete(
        self, org: str | None, url: str, /, body: dict[str, Any] | None = None, **params: Any
    ) -> Any:
        return await self.request("DELETE", org, url, params=params, json=body)
