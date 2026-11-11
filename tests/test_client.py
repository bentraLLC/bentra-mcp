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
