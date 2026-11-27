"""Hosted mode: token exchange, org resolution, and OAuth over streamable HTTP."""

import time
from unittest.mock import patch

import anyio
import httpx2
import pytest
from mcp.server.mcpserver.exceptions import ToolError

from bentra_mcp.auth import AuthKitTokenVerifier, RateLimiter
from bentra_mcp.client import BentraClient
from bentra_mcp.credentials import ExchangedCredentials
from bentra_mcp.server import build_server, http_app

from .hosted import GRANT_ID, HTTP_CONFIG, RESOURCE, FakeHostedBentra, FakeJwks, sign, signed_in

pytestmark = pytest.mark.anyio


@pytest.fixture
def fake():
    return FakeHostedBentra()


@pytest.fixture
def hosted_client(fake):
    transport = httpx2.MockTransport(fake.handler)
    return BentraClient(
        HTTP_CONFIG, ExchangedCredentials(HTTP_CONFIG, transport=transport), transport=transport
    )


async def test_exchanges_the_users_token_and_never_forwards_it(hosted_client, fake):
    with signed_in(token="authkit-access-token"):
        await hosted_client.get("acme", "workflows/")
    path, body = fake.exchanges[0]
    assert path == "/api/v1/mcp/token/"
    assert body == {"subject_token": "authkit-access-token", "organization": "acme"}
    call = fake.api_calls[0]
    assert call.url.path == "/orgs/acme/api/v1/workflows/"
    assert call.headers["authorization"] == "Bearer delegated-acme-1"


async def test_caches_delegated_tokens_per_user_session_and_org(hosted_client, fake):
    with signed_in():
        await hosted_client.get("acme", "workflows/")
        await hosted_client.get("acme", "runs/")
        await hosted_client.get("globex", "runs/")
    with signed_in(subject="user_02"):
        await hosted_client.get("acme", "runs/")
    tokens = [c.headers["authorization"] for c in fake.api_calls]
    assert tokens[0] == tokens[1]
    assert len({*tokens}) == 3
    assert len(fake.exchanges) == 3


async def test_single_org_is_the_default(hosted_client, fake):
    with signed_in():
        await hosted_client.get(None, "workflows/")
    assert fake.api_calls[0].url.path == "/orgs/acme/api/v1/workflows/"


async def test_several_orgs_require_a_choice(hosted_client, fake):
    fake.orgs = [{"slug": "acme", "name": "Acme"}, {"slug": "labs", "name": "Acme Labs"}]
    with signed_in(), pytest.raises(ToolError, match=r"acme \(Acme\), labs \(Acme Labs\)"):
        await hosted_client.get(None, "workflows/")
    assert fake.api_calls == []


async def test_refused_exchange_explains_why(hosted_client, fake):
    fake.exchange_status = 403
    with signed_in(), pytest.raises(ToolError, match="revoked"):
        await hosted_client.get("acme", "workflows/")


async def test_not_signed_in(hosted_client):
    with pytest.raises(ToolError, match="Not signed in"):
        await hosted_client.get("acme", "workflows/")


async def test_rate_limit_per_user(fake):
    transport = httpx2.MockTransport(fake.handler)
    client = BentraClient(
        HTTP_CONFIG,
        ExchangedCredentials(HTTP_CONFIG, transport=transport),
        transport=transport,
        limiter=RateLimiter(per_minute=60, burst=2),
    )
    with signed_in():
        await client.get("acme", "runs/")
        await client.get("acme", "runs/")
        with pytest.raises(ToolError, match="Too many requests"):
            await client.get("acme", "runs/")
    with signed_in(subject="user_02"):
        await client.get("acme", "runs/")


async def test_verifier_accepts_only_tokens_for_this_resource():
    verifier = AuthKitTokenVerifier(HTTP_CONFIG)
    with patch.object(AuthKitTokenVerifier, "_jwks", FakeJwks()):
        access = await verifier.verify_token(sign())
        assert access.subject == GRANT_ID
        assert access.resource == RESOURCE
        assert await verifier.verify_token(sign(aud="https://other.test/mcp")) is None
        assert await verifier.verify_token(sign(iss="https://evil.test")) is None
        assert await verifier.verify_token(sign(exp=1)) is None
        assert await verifier.verify_token(sign(sub=None)) is None
        # Standalone Connect tokens carry no org; the grant (sub) names the account.
        assert (await verifier.verify_token(sign(org_id=None))).subject == GRANT_ID
        assert await verifier.verify_token("garbage") is None


@pytest.fixture
def asgi(fake):
    transport = httpx2.MockTransport(fake.handler)
    client = BentraClient(
        HTTP_CONFIG, ExchangedCredentials(HTTP_CONFIG, transport=transport), transport=transport
    )
    app = http_app(HTTP_CONFIG, build_server(HTTP_CONFIG, client))
    return app


class _Session:
    """Runs the app's lifespan once and posts JSON-RPC requests to /mcp."""

    def __init__(self, app):
        self.app = app

    async def __aenter__(self):
        self._lifespan = self.app.router.lifespan_context(self.app)
        await self._lifespan.__aenter__()
        self.http = httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=self.app), base_url="https://mcp.bentra.test"
        )
        return self

    async def __aexit__(self, *exc):
        await self.http.aclose()
        await self._lifespan.__aexit__(*exc)

    async def post(self, body, token=None):
        headers = {
            "accept": "application/json, text/event-stream",
            "content-type": "application/json",
            "mcp-protocol-version": "2025-06-18",
        }
        if token:
            headers["authorization"] = f"Bearer {token}"
        return await self.http.post("/mcp", json=body, headers=headers)


async def _mcp(app, body, token=None):
    async with _Session(app) as session:
        return await session.post(body, token)


LIST_TOOLS = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}


async def test_http_requires_sign_in_and_points_to_metadata(asgi):
    response = await _mcp(asgi, LIST_TOOLS)
    assert response.status_code == 401
    challenge = response.headers["www-authenticate"]
    assert "resource_metadata=" in challenge
    assert "/.well-known/oauth-protected-resource/mcp" in challenge


async def test_protected_resource_metadata(asgi):
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=asgi), base_url="https://mcp.bentra.test"
    ) as http:
        response = await http.get("/.well-known/oauth-protected-resource/mcp")
    assert response.status_code == 200
    meta = response.json()
    assert meta["resource"] == RESOURCE
    assert meta["authorization_servers"] == ["https://auth.bentra.test/"] or meta[
        "authorization_servers"
    ] == ["https://auth.bentra.test"]


async def test_http_signed_in_user_can_call_tools(asgi, fake):
    with patch.object(AuthKitTokenVerifier, "_jwks", FakeJwks()):
        async with _Session(asgi) as session:
            listed = await session.post(LIST_TOOLS, token=sign())
            assert listed.status_code == 200, listed.text
            names = {t["name"] for t in listed.json()["result"]["tools"]}
            assert {"list_organizations", "create_workflow"} <= names

            call = {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "list_workflows", "arguments": {}},
            }
            called = await session.post(call, token=sign())
    assert called.status_code == 200, called.text
    assert called.json()["result"]["isError"] is False
    assert fake.api_calls[0].url.path == "/orgs/acme/api/v1/workflows/"


async def test_http_rejects_unknown_host(asgi):
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=asgi), base_url="https://evil.test"
    ) as http:
        response = await http.post("/mcp", json=LIST_TOOLS)
    assert response.status_code in (400, 401, 421)


async def test_healthz(asgi):
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=asgi), base_url="https://mcp.bentra.test"
    ) as http:
        response = await http.get("/healthz")
    assert response.json()["status"] == "ok"


def test_rate_limiter_forgets_idle_callers():
    limiter = RateLimiter(per_minute=60, burst=2)
    limiter.check("a")
    limiter.check("b")
    assert len(limiter) == 2
    with patch("bentra_mcp.auth.time.monotonic", return_value=time.monotonic() + 10):
        limiter._sweep(time.monotonic() + 10)
    assert len(limiter) == 0


def test_token_cache_is_bounded():
    from bentra_mcp import credentials

    cache = {}
    now = time.time()
    with patch.object(credentials, "MAX_CACHE_ENTRIES", 3):
        credentials._store(cache, "expired", ("x", now - 1), now)
        for key in ("a", "b", "c", "d"):
            credentials._store(cache, key, ("x", now + 100), now)
    assert list(cache) == ["b", "c", "d"]


@pytest.mark.parametrize(
    ("status", "message"),
    [(401, r"exchange failed \(HTTP 401\)"), (429, "wait a minute"), (503, "(?i)try again")],
)
async def test_exchange_errors_explain_what_to_do(hosted_client, fake, status, message):
    fake.exchange_status = status
    with signed_in(), pytest.raises(ToolError, match=message):
        await hosted_client.get("acme", "workflows/")
    assert fake.api_calls == []


async def test_bentra_unreachable_during_exchange():
    def down(request):
        raise httpx2.ConnectError("refused")

    credentials = ExchangedCredentials(HTTP_CONFIG, transport=httpx2.MockTransport(down))
    with signed_in(), pytest.raises(ToolError, match="Could not reach Bentra"):
        await credentials.token_for("acme")


@pytest.mark.parametrize("body", [b"not json", b'{"no_token": 1}'])
async def test_a_malformed_exchange_response_is_a_tool_error(body):
    transport = httpx2.MockTransport(lambda request: httpx2.Response(200, content=body))
    credentials = ExchangedCredentials(HTTP_CONFIG, transport=transport)
    with signed_in(), pytest.raises(ToolError, match="unexpected"):
        await credentials.token_for("acme")


async def test_a_revoked_delegated_token_is_dropped_and_then_refused(hosted_client, fake):
    with signed_in():
        await hosted_client.get("acme", "runs/")
        fake.api_status = 401  # Disconnect in Settings revokes the delegated token
        with pytest.raises(ToolError):
            await hosted_client.get("acme", "runs/")
        fake.exchange_status = 403  # ...and the exchange refuses the grant
        with pytest.raises(ToolError, match="revoked"):
            await hosted_client.get("acme", "runs/")
    assert [path for path, _ in fake.exchanges].count("/api/v1/mcp/token/") == 2


async def test_cookies_from_one_user_never_reach_another(fake):
    def handler(request):
        response = fake.handler(request)
        if request.url.path.startswith("/orgs/"):
            response.headers["set-cookie"] = "sessionid=user-a; Path=/"
        return response

    transport = httpx2.MockTransport(handler)
    client = BentraClient(
        HTTP_CONFIG, ExchangedCredentials(HTTP_CONFIG, transport=transport), transport=transport
    )
    with signed_in():
        await client.get("acme", "runs/")
    with signed_in(subject="user_02"):
        await client.get("acme", "runs/")
    assert all("cookie" not in call.headers for call in fake.api_calls)
    assert len(client._http.cookies) == 0
    assert len(client.credentials._http.cookies) == 0


async def test_concurrent_users_each_get_their_own_token(fake):
    transport = httpx2.MockTransport(fake.handler)
    client = BentraClient(
        HTTP_CONFIG, ExchangedCredentials(HTTP_CONFIG, transport=transport), transport=transport
    )

    async def call_as(subject: str) -> str:
        with signed_in(subject=subject, token=f"authkit-{subject}"):
            await anyio.sleep(0)
            await client.get("acme", f"runs/{subject}/")
            return subject

    async with anyio.create_task_group() as tg:
        for i in range(20):
            tg.start_soon(call_as, f"user_{i:02}")

    subject_by_token = {
        body["subject_token"]: n
        for n, (path, body) in enumerate(fake.exchanges, start=1)
        if path.endswith("token/")
    }
    for call in fake.api_calls:
        subject = call.url.path.split("/")[-2]
        token = call.headers["authorization"].removeprefix("Bearer ")
        n = subject_by_token[f"authkit-{subject}"]
        assert token == f"delegated-acme-{n}", (subject, token)
    assert len(subject_by_token) == 20


async def test_get_stream_is_refused_in_stateless_mode(asgi):
    # Stateless JSON mode never sends server-initiated messages; an open GET stream would only
    # hold a connection (one per request, unbounded). The spec allows 405 here.
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=asgi), base_url="https://mcp.bentra.test"
    ) as http:
        with anyio.fail_after(5):
            response = await http.get(
                "/mcp",
                headers={"accept": "text/event-stream", "authorization": f"Bearer {sign()}"},
            )
    assert response.status_code == 405
    assert response.headers["allow"] == "POST"
