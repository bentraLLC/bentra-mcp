"""Where the Bentra API token for a call comes from.

- StaticCredentials (stdio): the personal API token from the environment, valid for one org,
  and/or the account API token, valid for one account.
- ExchangedCredentials (http): the signed-in user's AuthKit access token is exchanged with
  Bentra for a short-lived token per org, or per account when the user allowed account
  administration while connecting. The access token itself is never sent to the API.
"""

import time
from datetime import datetime
from http.cookiejar import CookieJar, DefaultCookiePolicy
from typing import Any, Protocol

import httpx2
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.mcpserver.exceptions import ToolError

from .config import Config

REFRESH_MARGIN_SECONDS = 60
ORGS_CACHE_SECONDS = 60
MAX_CACHE_ENTRIES = 10_000
NO_ACCESS = (
    "Bentra refused access: you may not belong to that organization, or this agent session "
    "was revoked in Settings > API Access. Sign in again or pick another organization."
)


NO_ACCOUNT_ACCESS = (
    "Bentra refused access to that account. Managing an account needs three things: you are "
    'an account admin, the plan includes the account console, and you ticked "Let it '
    'administer the account" when connecting this agent. Connect again to change that.'
)


UNAVAILABLE = (
    "Bentra can't verify your sign-in right now (its identity provider is unreachable). "
    "Try again in a minute."
)


def cookieless_jar() -> CookieJar:
    """The server's HTTP clients are shared by every signed-in user, so they must never keep
    cookies: one user's response cookie would be sent on the next user's request."""
    return CookieJar(policy=DefaultCookiePolicy(allowed_domains=[]))


class Credentials(Protocol):
    async def token_for(self, org: str) -> str: ...

    async def organizations(self) -> list[dict[str, str]]: ...

    def default_org(self) -> str | None: ...

    def caller(self) -> str: ...

    def forget(self, org: str) -> None: ...

    async def account_token_for(self, account: str) -> str: ...

    async def accounts(self) -> list[dict[str, str]]: ...

    def default_account(self) -> str | None: ...

    def forget_account(self, account: str) -> None: ...

    def no_account_message(self) -> str: ...


class StaticCredentials:
    def __init__(self, config: Config):
        self._org = config.org
        self._token = config.token
        self._account = config.account
        self._account_token = config.account_token

    def no_account_message(self) -> str:
        return (
            "This server has no account API token. Set BENTRA_ACCOUNT and "
            "BENTRA_ACCOUNT_TOKEN (create the token in the account console, API tokens)."
        )

    async def account_token_for(self, account: str) -> str:
        if not self._account:
            raise ToolError(self.no_account_message())
        if account != self._account:
            raise ToolError(
                f"This server's account token only works for the '{self._account}' account."
            )
        return self._account_token

    async def accounts(self) -> list[dict[str, str]]:
        return [{"id": self._account, "name": self._account}] if self._account else []

    def default_account(self) -> str | None:
        return self._account

    def forget_account(self, account: str) -> None:
        """A static token can't be refreshed; nothing to drop."""

    async def token_for(self, org: str) -> str:
        if not self._org:
            raise ToolError(
                "This server has no organization API token. Set BENTRA_ORG and "
                "BENTRA_API_TOKEN to use organization tools."
            )
        if org != self._org:
            raise ToolError(
                f"This server's API token only works for the '{self._org}' organization."
            )
        return self._token

    async def organizations(self) -> list[dict[str, str]]:
        return [{"slug": self._org, "name": self._org}] if self._org else []

    def default_org(self) -> str | None:
        return self._org

    def caller(self) -> str:
        return "local"

    def forget(self, org: str) -> None:
        """A static token can't be refreshed; nothing to drop."""


class ExchangedCredentials:
    def __init__(self, config: Config, transport: httpx2.AsyncBaseTransport | None = None):
        self._http = httpx2.AsyncClient(
            base_url=config.exchange_base,
            headers={"Authorization": f"Bearer {config.service_token}"},
            cookies=cookieless_jar(),
            timeout=config.timeout_seconds,
            transport=transport,
        )
        self._url = config.url
        # Keyed by the token subject: Bentra's McpGrant id, one per approved connection.
        self._tokens: dict[tuple[str, str], tuple[str, float]] = {}
        self._orgs: dict[str, tuple[list[dict[str, str]], float]] = {}
        self._account_tokens: dict[tuple[str, str], tuple[str, float]] = {}
        self._accounts: dict[str, tuple[list[dict[str, str]], float]] = {}

    @staticmethod
    def _access():
        access = get_access_token()
        if access is None:
            raise ToolError("Not signed in. Reconnect the Bentra MCP server to sign in.")
        return access, access.subject or ""

    async def _exchange(
        self, path: str, body: dict[str, Any], refused: str = NO_ACCESS
    ) -> dict[str, Any]:
        try:
            response = await self._http.post(path, json=body)
        except httpx2.RequestError as exc:
            raise ToolError(f"Could not reach Bentra at {self._url}.") from exc
        if response.status_code == 403:
            raise ToolError(refused)
        if response.status_code == 429:
            raise ToolError("Too many sign-in checks against Bentra; wait a minute.")
        if response.status_code == 503:
            raise ToolError(UNAVAILABLE)
        if response.status_code >= 400:
            raise ToolError(f"Bentra sign-in exchange failed (HTTP {response.status_code}).")
        try:
            body = response.json()
        except ValueError as exc:
            raise ToolError("Bentra sent an unexpected sign-in exchange response.") from exc
        if not isinstance(body, dict):
            raise ToolError("Bentra sent an unexpected sign-in exchange response.")
        return body

    async def token_for(self, org: str) -> str:
        access, sub = self._access()
        key = (sub, org)
        cached = self._tokens.get(key)
        now = time.time()
        if cached and cached[1] - REFRESH_MARGIN_SECONDS > now:
            return cached[0]
        body = await self._exchange("token/", {"subject_token": access.token, "organization": org})
        if not isinstance(body.get("token"), str):
            raise ToolError("Bentra sent an unexpected sign-in exchange response.")
        expires = _epoch(body.get("expires_at")) or now + REFRESH_MARGIN_SECONDS * 2
        _store(self._tokens, key, (body["token"], expires), now)
        return body["token"]

    def forget(self, org: str) -> None:
        """Bentra refused the cached token (revoked, its user removed): drop it, so the next
        call exchanges again instead of replaying it (each replay was a failed sign-in
        against the server's shared address, audit H9)."""
        try:
            _access, sub = self._access()
        except ToolError:
            return
        self._tokens.pop((sub, org), None)

    async def organizations(self) -> list[dict[str, str]]:
        access, sub = self._access()
        cached = self._orgs.get(sub)
        now = time.time()
        if cached and cached[1] > now:
            return cached[0]
        body = await self._exchange("organizations/", {"subject_token": access.token})
        orgs = [
            {"slug": o["slug"], "name": o["name"], "plan": o.get("plan")}
            for o in body.get("organizations", [])
        ]
        _store(self._orgs, sub, (orgs, now + ORGS_CACHE_SECONDS), now)
        return orgs

    def default_org(self) -> str | None:
        return None

    async def account_token_for(self, account: str) -> str:
        access, sub = self._access()
        key = (sub, account)
        cached = self._account_tokens.get(key)
        now = time.time()
        if cached and cached[1] - REFRESH_MARGIN_SECONDS > now:
            return cached[0]
        body = await self._exchange(
            "account-token/",
            {"subject_token": access.token, "account": account},
            refused=NO_ACCOUNT_ACCESS,
        )
        if not isinstance(body.get("token"), str):
            raise ToolError("Bentra sent an unexpected sign-in exchange response.")
        expires = _epoch(body.get("expires_at")) or now + REFRESH_MARGIN_SECONDS * 2
        _store(self._account_tokens, key, (body["token"], expires), now)
        return body["token"]

    def forget_account(self, account: str) -> None:
        try:
            _access, sub = self._access()
        except ToolError:
            return
        self._account_tokens.pop((sub, account), None)

    async def accounts(self) -> list[dict[str, str]]:
        """Accounts this sign-in may administer (empty unless the user allowed it)."""
        access, sub = self._access()
        cached = self._accounts.get(sub)
        now = time.time()
        if cached and cached[1] > now:
            return cached[0]
        body = await self._exchange("accounts/", {"subject_token": access.token})
        accounts = [
            {"id": a["id"], "name": a["name"], "plan": a.get("plan")}
            for a in body.get("accounts", [])
        ]
        _store(self._accounts, sub, (accounts, now + ORGS_CACHE_SECONDS), now)
        return accounts

    def default_account(self) -> str | None:
        return None

    def no_account_message(self) -> str:
        return (
            "This sign-in can't administer any Bentra account. You need to be an account "
            'admin and to have ticked "Let it administer the account" when connecting.'
        )

    def caller(self) -> str:
        return self._access()[1]


def _store(cache: dict, key: Any, entry: tuple[Any, float], now: float) -> None:
    """Insert an (value, expires_at) entry, keeping the cache bounded: expired entries are
    dropped first, then the oldest ones."""
    cache.pop(key, None)
    cache[key] = entry
    if len(cache) <= MAX_CACHE_ENTRIES:
        return
    for stale in [k for k, (_, expires) in cache.items() if expires <= now]:
        del cache[stale]
    while len(cache) > MAX_CACHE_ENTRIES:
        del cache[next(iter(cache))]


def _epoch(value: Any) -> float | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value).timestamp()
    except ValueError:
        return None
