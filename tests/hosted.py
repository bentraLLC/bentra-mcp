"""Helpers for hosted (http) mode tests: locally signed AuthKit tokens and a fake Bentra that
serves both the token exchange and the org-scoped API."""

import json
import time
from contextlib import contextmanager
from dataclasses import dataclass, field

import httpx2
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from mcp.server.auth.provider import AccessToken

from bentra_mcp.config import Config

AUTHKIT = "auth.bentra.test"
RESOURCE = "https://mcp.bentra.test/mcp"
SERVICE_TOKEN = "svc-secret"
PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)

HTTP_CONFIG = Config(
    url="https://bentra.test",
    transport="http",
    service_token=SERVICE_TOKEN,
    authkit_domain=AUTHKIT,
    resource_url=RESOURCE,
    allowed_hosts=("mcp.bentra.test",),
)


# Bentra's MCP Login URI sends AuthKit an McpGrant id as the user id; it comes back as `sub`.
GRANT_ID = "4e96e993-aaaf-4073-92ab-e26761b5f72b"


def sign(private_key=PRIVATE_KEY, headers=None, algorithm="RS256", **overrides) -> str:
    now = int(time.time())
    claims = {
        "iss": f"https://{AUTHKIT}",
        "aud": RESOURCE,
        "sub": GRANT_ID,
        "sid": "app_consent_01",
        "client_id": "client_claude",
        "iat": now,
        "exp": now + 300,
        **overrides,
    }
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, private_key, algorithm, headers=headers)


class _Key:
    key = PRIVATE_KEY.public_key()


class FakeJwks:
    def get_signing_key_from_jwt(self, token):
        return _Key()


@contextmanager
def signed_in(subject=GRANT_ID, token="authkit-access-token"):
    access = AccessToken(token=token, client_id="client_claude", scopes=[], subject=subject)
    reset = auth_context_var.set(AuthenticatedUser(access))
    try:
        yield access
    finally:
        auth_context_var.reset(reset)


@dataclass
class FakeHostedBentra:
    orgs: list = field(default_factory=lambda: [{"slug": "acme", "name": "Acme"}])
    accounts: list = field(default_factory=list)  # what the grant may administer
    exchange_status: int = 200
    api_status: int = 200
    refused_orgs: set = field(default_factory=set)  # exchange answers 403 for these
    exchanges: list = field(default_factory=list)
    api_calls: list = field(default_factory=list)

    def handler(self, request: httpx2.Request) -> httpx2.Response:
        path = request.url.path
        if path.startswith("/api/v1/mcp/"):
            assert request.headers["authorization"] == f"Bearer {SERVICE_TOKEN}"
            body = json.loads(request.content)
            self.exchanges.append((path, body))
            if self.exchange_status != 200:
                return httpx2.Response(self.exchange_status, json={"error": "no"})
            if path.endswith("organizations/"):
                return httpx2.Response(200, json={"organizations": self.orgs})
            if path.endswith("/accounts/"):
                return httpx2.Response(200, json={"accounts": self.accounts})
            if path.endswith("account-token/"):
                if body["account"] not in {a["id"] for a in self.accounts}:
                    return httpx2.Response(403, json={"error": "not an admin"})
                return httpx2.Response(
                    200,
                    json={
                        "token": f"bat_delegated-{body['account']}-{len(self.exchanges)}",
                        "expires_at": "2099-01-01T00:00:00+00:00",
                    },
                )
            org = body["organization"]
            if org in self.refused_orgs:
                return httpx2.Response(403, json={"error": "not a member"})
            n = len(self.exchanges)
            return httpx2.Response(
                200,
                json={"token": f"delegated-{org}-{n}", "expires_at": "2099-01-01T00:00:00+00:00"},
            )
        self.api_calls.append(request)
        return httpx2.Response(self.api_status, json={"results": [], "path": path})
