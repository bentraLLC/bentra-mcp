import httpx2
import pytest
from mcp.server.mcpserver.exceptions import ToolError

from .conftest import TOKEN

pytestmark = pytest.mark.anyio


async def test_sends_token_and_builds_org_scoped_url(client, bentra):
    await client.get(None, "workflows/", page=2, version=None)
    request = bentra.last
    assert request.headers["authorization"] == f"Bearer {TOKEN}"
    assert request.url.path == "/orgs/acme/api/v1/workflows/"
    assert dict(request.url.params) == {"page": "2"}


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (401, {"detail": "Authentication failed."}, "rejected the API token"),
        (403, {"error": "Permission denied."}, "missing a required scope"),
        (404, {"detail": "Not found."}, "don't have access"),
        (409, {"error": "Collection is already attached"}, "Conflict: Collection is already"),
        (400, {"errors": {"name": "required"}}, "rejected the request"),
        (500, {"error": "boom"}, r"unexpected error \(HTTP 500\)"),
    ],
)
async def test_maps_http_errors(client, bentra, status, body, expected):
    bentra.status, bentra.body = status, body
    with pytest.raises(ToolError, match=expected) as excinfo:
        await client.get(None, "workflows/")
    assert TOKEN not in str(excinfo.value)


async def test_a_role_above_the_callers_own_is_not_blamed_on_the_token(client, bentra):
    bentra.status = 403
    bentra.body = {"error": "Only the project's admins can.", "code": "role_above_own"}
    with pytest.raises(ToolError) as excinfo:
        await client.get(None, "projects/")
    assert str(excinfo.value) == "Forbidden (role_above_own): Only the project's admins can."


@pytest.mark.parametrize("body", [["nope"], "nope", {"error": "nope", "code": "forbidden"}])
async def test_other_refusals_keep_the_scope_hint(client, bentra, body):
    bentra.status, bentra.body = 403, body
    with pytest.raises(ToolError, match="missing a required scope"):
        await client.get(None, "projects/")


THROTTLED = {
    "error": "Rate limit exceeded: 5,000 requests per hour for this token. "
    "Try again in 12 minutes.",
    "code": "throttled",
    "scope": "token",
    "limit": 5000,
    "retry_after": 720,
}


async def test_rate_limited_uses_the_retry_after_header(client, bentra):
    bentra.status, bentra.body, bentra.headers = 429, THROTTLED, {"Retry-After": "90"}
    with pytest.raises(ToolError) as excinfo:
        await client.get(None, "workflows/")
    assert str(excinfo.value) == (
        "Bentra's rate limit was reached: Rate limit exceeded: 5,000 requests per hour for "
        "this token. Try again in 12 minutes. Wait 90 seconds before retrying, not sooner."
    )


@pytest.mark.parametrize("headers", [{}, {"Retry-After": "soon"}, {"Retry-After": ""}])
async def test_rate_limited_falls_back_to_the_body_retry_after(client, bentra, headers):
    bentra.status, bentra.body, bentra.headers = 429, THROTTLED, headers
    with pytest.raises(ToolError, match="12 minutes. Wait 720 seconds before retrying, not sooner"):
        await client.get(None, "workflows/")


@pytest.mark.parametrize(
    "body",
    [{}, {"retry_after": None}, {"retry_after": "later"}, {"retry_after": 0}, ["throttled"]],
)
async def test_rate_limited_without_a_retry_time(client, bentra, body):
    bentra.status, bentra.body = 429, body
    with pytest.raises(ToolError) as excinfo:
        await client.get(None, "workflows/")
    assert str(excinfo.value) == (
        "Bentra's rate limit was reached. Wait a moment before retrying, not sooner."
    )
    assert TOKEN not in str(excinfo.value)


async def test_rate_limited_account_call(client, bentra):
    bentra.status, bentra.body, bentra.headers = 429, THROTTLED, {"Retry-After": "1"}
    client.credentials.default_account = lambda: "acct_1"

    async def account_token_for(account_id):
        return TOKEN

    client.credentials.account_token_for = account_token_for
    with pytest.raises(ToolError, match="Wait 1 second before retrying, not sooner"):
        await client.account_request("GET", None, "organizations/")


async def test_unreachable_bentra(client, bentra):
    bentra.error = httpx2.ConnectError("refused")
    with pytest.raises(ToolError, match="Could not reach Bentra at https://bentra.test"):
        await client.get(None, "workflows/")


async def test_timeout(client, bentra):
    bentra.error = httpx2.ReadTimeout("slow")
    with pytest.raises(ToolError, match="did not respond in time"):
        await client.get(None, "workflows/")


async def test_token_only_works_for_its_org(client, bentra):
    with pytest.raises(ToolError, match="only works for the 'acme' organization"):
        await client.get("globex", "workflows/")
    assert bentra.calls == []


async def test_rejects_malformed_org(client, bentra):
    with pytest.raises(ToolError, match="organization ID"):
        await client.get("../admin", "workflows/")
    assert bentra.calls == []


@pytest.mark.parametrize(
    "path",
    [
        "workspaces/../workflows/1/",
        "workspaces/x/./",
        "workspaces/x?confirm=Acme",
        "workspaces/x#y",
        "workspaces/%2e%2e/",
        "workspaces//x/",
        "workspaces\\\\x/",
    ],
)
async def test_unsafe_paths_never_reach_bentra(client, bentra, path):
    """Audit M40: an argument can't add segments, a query or an encoding to a tool's path."""
    with pytest.raises(ToolError, match="unsafe API path"):
        await client.get(None, path)
    assert bentra.calls == []


async def test_a_refused_token_is_forgotten(client, bentra):
    forgotten = []
    client.credentials.forget = forgotten.append
    bentra.status, bentra.body = 401, {"detail": "Authentication failed."}
    with pytest.raises(ToolError):
        await client.get(None, "workflows/")
    assert forgotten == ["acme"]


async def test_delete_sends_its_body(client, bentra):
    await client.delete(None, "organization/", body={"confirm": "Acme"})
    assert bentra.last.method == "DELETE"
    assert bentra.last_json() == {"confirm": "Acme"}
    assert dict(bentra.last.url.params) == {}
