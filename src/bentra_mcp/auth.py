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
JWKS_TIMEOUT_SECONDS = 5


class AuthKitTokenVerifier:
    """Accepts RS256 access tokens AuthKit issued for this server (aud = MCP_RESOURCE_URL)."""

    def __init__(self, config: Config):
        self._issuer = f"https://{config.authkit_domain}"
        self._audience = config.resource_url
        self._jwks_url = f"{self._issuer}/oauth2/jwks"

    @cached_property
    def _jwks(self) -> jwt.PyJWKClient:
        # Only the key set is cached (for its lifespan), never keys by kid: PyJWT's per-kid
        # cache has no expiry, so a key AuthKit removed would stay trusted until a restart.
        return jwt.PyJWKClient(
            self._jwks_url,
            cache_keys=False,
            lifespan=JWKS_CACHE_SECONDS,
            timeout=JWKS_TIMEOUT_SECONDS,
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
            options={"require": ["iss", "aud", "sub", "exp"]},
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
            # Bentra's MCP Login URI sets this to the user's McpGrant id (one per connection).
            subject=str(payload["sub"]),
        )


class RateLimiter:
    """Token bucket per caller. In-process: each replica limits independently. Buckets idle long
    enough to have refilled are forgotten, so memory stays proportional to active callers."""

    SWEEP_EVERY = 1000

    def __init__(self, per_minute: int, burst: int):
        self._rate = per_minute / 60.0
        self._capacity = float(burst)
        self._refill_seconds = self._capacity / self._rate
        self._buckets: dict[str, tuple[float, float]] = {}
        self._checks = 0

    def __len__(self) -> int:
        return len(self._buckets)

    def _sweep(self, now: float) -> None:
        idle = [
            k for k, (_, updated) in self._buckets.items() if now - updated >= self._refill_seconds
        ]
        for key in idle:
            del self._buckets[key]

    def check(self, key: str) -> None:
        now = time.monotonic()
        self._checks += 1
        if self._checks % self.SWEEP_EVERY == 0:
            self._sweep(now)
        tokens, updated = self._buckets.get(key, (self._capacity, now))
        tokens = min(self._capacity, tokens + (now - updated) * self._rate)
        if tokens < 1:
            raise ToolError("Too many requests to Bentra; wait a moment and try again.")
        self._buckets[key] = (tokens - 1, now)
