"""OAuth resource-server pieces for the hosted server: AuthKit token verification and a
per-user rate limit."""

import asyncio
import time
from functools import cached_property

import jwt
from mcp.server.auth.provider import AccessToken
from mcp.server.mcpserver.exceptions import ToolError

from .config import Config

LEEWAY_SECONDS = 30
JWKS_CACHE_SECONDS = 300


class AuthKitTokenVerifier:
    """Accepts RS256 access tokens AuthKit issued for this server (aud = MCP_RESOURCE_URL)."""

    def __init__(self, config: Config):
        self._issuer = f"https://{config.authkit_domain}"
        self._audience = config.resource_url

    @cached_property
    def _jwks(self) -> jwt.PyJWKClient:
        return jwt.PyJWKClient(
            f"{self._issuer}/oauth2/jwks", cache_keys=True, lifespan=JWKS_CACHE_SECONDS
        )

    def _decode(self, token: str) -> dict:
        key = self._jwks.get_signing_key_from_jwt(token).key
        return jwt.decode(
            token,
            key,
            algorithms=["RS256"],
            audience=self._audience,
            issuer=self._issuer,
            leeway=LEEWAY_SECONDS,
            options={"require": ["iss", "aud", "sub", "exp", "org_id"]},
        )

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            # PyJWKClient fetches keys over the network synchronously.
            payload = await asyncio.to_thread(self._decode, token)
        except (jwt.PyJWTError, ValueError):
            return None
        scope = payload.get("scope", "")
        return AccessToken(
            token=token,
            client_id=str(payload.get("client_id", "")),
            scopes=scope.split() if isinstance(scope, str) else [],
            expires_at=int(payload["exp"]),
            resource=self._audience,
            subject=str(payload["sub"]),
            claims={"org_id": payload.get("org_id"), "sid": payload.get("sid", "")},
        )


class RateLimiter:
    """Token bucket per caller. In-process: each replica limits independently."""

    def __init__(self, per_minute: int, burst: int):
        self._rate = per_minute / 60.0
        self._capacity = float(burst)
        self._buckets: dict[str, tuple[float, float]] = {}

    def check(self, key: str) -> None:
        now = time.monotonic()
        tokens, updated = self._buckets.get(key, (self._capacity, now))
        tokens = min(self._capacity, tokens + (now - updated) * self._rate)
        if tokens < 1:
            raise ToolError("Too many requests to Bentra; wait a moment and try again.")
        self._buckets[key] = (tokens - 1, now)
