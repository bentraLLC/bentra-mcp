"""The account toolset: each tool calls the account API (/api/v1/accounts/<id>/…) with the
account token, never an organization token, and never the organization API."""

import json
from dataclasses import replace

import httpx2
import pytest
from mcp.server.mcpserver.exceptions import ToolError

from bentra_mcp.client import BentraClient
from bentra_mcp.config import Config, ConfigError, load_config
from bentra_mcp.credentials import ExchangedCredentials, StaticCredentials
from bentra_mcp.server import build_server

from .conftest import TOKEN
from .hosted import HTTP_CONFIG, FakeHostedBentra, signed_in

pytestmark = pytest.mark.anyio

ACCOUNT = "ucgd35u6yrgc"
ACCOUNT_TOKEN = "bat_account_secret_value"
API = f"/api/v1/accounts/{ACCOUNT}/"
ADMIN = "11111111-1111-1111-1111-111111111111"
ACCOUNT_TOOLS = {
    "list_accounts",
    "get_account",
    "list_account_admins",
    "grant_account_admin",
    "revoke_account_admin",
    "list_account_audit_events",
}

CASES = [
    # tool, arguments, method, path, query, json body
    ("get_account", {}, "GET", "", {}, None),
    ("list_account_admins", {}, "GET", "admins/", {}, None),
    (
        "grant_account_admin",
        {"email": "ana@acme.test"},
        "POST",
        "admins/",
        {},
        {"email": "ana@acme.test"},
    ),
    ("revoke_account_admin", {"admin_id": ADMIN}, "DELETE", f"admins/{ADMIN}/", {}, None),
    (
        "list_account_audit_events",
        {"action": "account.admin_granted"},
        "GET",
        "audit/",
        {"action": "account.admin_granted", "page_size": "50"},
        None,
    ),
]


@pytest.fixture
def account_config():
    return Config(
        url="https://bentra.test",
        transport="stdio",
        org="acme",
        token=TOKEN,
        account=ACCOUNT,
        account_token=ACCOUNT_TOKEN,
    )


@pytest.fixture
def account_server(account_config, bentra):
    client = BentraClient(
        account_config,
        StaticCredentials(account_config),
        transport=httpx2.MockTransport(bentra.handler),
    )
    return build_server(account_config, client)


@pytest.mark.parametrize(("tool", "arguments", "method", "path", "query", "body"), CASES)
async def test_tool_calls_the_account_api(
    account_server, bentra, tool, arguments, method, path, query, body
):
    result = await account_server.call_tool(tool, arguments)
    assert not result.is_error, result
    request = bentra.last
    assert (request.method, request.url.path) == (method, API + path)
    assert dict(request.url.params) == query
    assert json.loads(request.content or b"null") == body
    assert request.headers["authorization"] == f"Bearer {ACCOUNT_TOKEN}"
    assert TOKEN not in str(request.headers)


async def test_every_account_tool_is_registered_and_takes_an_optional_account(account_server):
    tools = {t.name: t for t in await account_server.list_tools()}
    assert ACCOUNT_TOOLS <= set(tools)
    for name in ACCOUNT_TOOLS - {"list_accounts"}:
        schema = tools[name].input_schema
        assert "account" in schema["properties"], name
        assert "account" not in schema.get("required", []), name
        assert "org" not in schema["properties"], name
    assert tools["revoke_account_admin"].annotations.destructive_hint is True
    assert tools["get_account"].annotations.read_only_hint is True


async def test_organization_tools_still_use_the_organization_token(account_server, bentra):
    await account_server.call_tool("get_organization", {})
    assert bentra.last.url.path == "/orgs/acme/api/v1/organization/"
    assert bentra.last.headers["authorization"] == f"Bearer {TOKEN}"


async def test_list_accounts_names_the_configured_account(account_server, bentra):
    result = await account_server.call_tool("list_accounts", {})
    assert ACCOUNT in str(result.content)
    assert bentra.calls == []


async def test_another_account_is_refused_before_any_call(account_server, bentra):
    with pytest.raises(ToolError, match="only works for"):
        await account_server.call_tool("get_account", {"account": "someotheracct"})
    with pytest.raises(ToolError, match="account ID"):
        await account_server.call_tool("get_account", {"account": "../orgs/acme"})
    assert bentra.calls == []


async def test_without_an_account_token_the_tools_explain_what_to_set(server, bentra):
    with pytest.raises(ToolError, match="BENTRA_ACCOUNT"):
        await server.call_tool("get_account", {})
    assert bentra.calls == []


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (
            402,
            {
                "error": "The account console is available on the Enterprise plan.",
                "code": "plan_required",
            },
            "Enterprise plan",
        ),
        (
            403,
            {"error": "Only an account admin can do that.", "code": "forbidden"},
            "account admin",
        ),
        (404, {"error": "Account not found.", "code": "not_found"}, "Not found"),
        (
            409,
            {"error": "An account needs at least one admin.", "code": "last_admin"},
            "at least one admin",
        ),
        (401, {"error": "Authentication failed."}, "account token"),
    ],
)
async def test_refusals_are_explained_without_the_token(
    account_server, bentra, status, body, expected
):
    bentra.status, bentra.body = status, body
    with pytest.raises(ToolError) as refused:
        await account_server.call_tool("revoke_account_admin", {"admin_id": ADMIN})
    assert expected in str(refused.value)
    assert ACCOUNT_TOKEN not in str(refused.value)


async def test_read_only_mode_drops_the_changing_tools(account_config, bentra):
    config = replace(account_config, read_only=True, toolsets=("account",))
    client = BentraClient(
        config, StaticCredentials(config), transport=httpx2.MockTransport(bentra.handler)
    )
    names = {t.name for t in await build_server(config, client).list_tools()}
    assert "get_account" in names
    assert not names & {"grant_account_admin", "revoke_account_admin"}


def test_config_takes_an_account_alone_or_with_an_organization():
    base = {"BENTRA_URL": "https://bentra.test"}
    both = load_config(
        {
            **base,
            "BENTRA_ORG": "acme",
            "BENTRA_API_TOKEN": "t",
            "BENTRA_ACCOUNT": ACCOUNT,
            "BENTRA_ACCOUNT_TOKEN": ACCOUNT_TOKEN,
        }
    )
    assert (both.org, both.account) == ("acme", ACCOUNT)
    alone = load_config({**base, "BENTRA_ACCOUNT": ACCOUNT, "BENTRA_ACCOUNT_TOKEN": "t"})
    assert (alone.org, alone.account) == (None, ACCOUNT)
    assert ACCOUNT_TOKEN not in repr(both)
    with pytest.raises(ConfigError, match="BENTRA_ACCOUNT_TOKEN"):
        load_config({**base, "BENTRA_ACCOUNT": ACCOUNT})
    with pytest.raises(ConfigError, match="BENTRA_ACCOUNT"):
        load_config({**base, "BENTRA_ACCOUNT": "Not An Id", "BENTRA_ACCOUNT_TOKEN": "t"})
    with pytest.raises(ConfigError, match="BENTRA_ORG"):
        load_config(base)


async def test_an_account_only_server_refuses_organization_tools(bentra):
    config = Config(
        url="https://bentra.test", transport="stdio", account=ACCOUNT, account_token=ACCOUNT_TOKEN
    )
    client = BentraClient(
        config, StaticCredentials(config), transport=httpx2.MockTransport(bentra.handler)
    )
    server = build_server(config, client)
    with pytest.raises(ToolError):
        await server.call_tool("get_organization", {})
    assert bentra.calls == []


# --- hosted: the account token comes from the exchange, only for allowed accounts ----------


def hosted(fake: FakeHostedBentra):
    transport = httpx2.MockTransport(fake.handler)
    client = BentraClient(
        HTTP_CONFIG, ExchangedCredentials(HTTP_CONFIG, transport=transport), transport=transport
    )
    return build_server(HTTP_CONFIG, client)


async def test_hosted_exchanges_for_an_account_token():
    fake = FakeHostedBentra(accounts=[{"id": ACCOUNT, "name": "Acme", "plan": "enterprise"}])
    server = hosted(fake)
    with signed_in(token="authkit-secret"):
        result = await server.call_tool("list_account_admins", {})
        assert not result.is_error
        await server.call_tool("get_account", {})
    paths = [path for path, _ in fake.exchanges]
    assert paths.count("/api/v1/mcp/account-token/") == 1, "the token is cached per account"
    assert all(call.url.path.startswith(API) for call in fake.api_calls)
    for call in fake.api_calls:
        assert call.headers["authorization"].startswith("Bearer bat_delegated-")
        assert "authkit-secret" not in str(call.headers)


async def test_hosted_without_the_consent_tick_reaches_no_account():
    fake = FakeHostedBentra()
    server = hosted(fake)
    with signed_in():
        listed = await server.call_tool("list_accounts", {})
        assert "[]" in str(listed.content) or "accounts" in str(listed.content)
        with pytest.raises(ToolError, match="administer"):
            await server.call_tool("get_account", {})
        with pytest.raises(ToolError, match="account admin"):
            await server.call_tool("get_account", {"account": ACCOUNT})
    assert fake.api_calls == []


async def test_hosted_needs_a_sign_in():
    server = hosted(FakeHostedBentra(accounts=[{"id": ACCOUNT, "name": "Acme"}]))
    with pytest.raises(ToolError, match="Not signed in"):
        await server.call_tool("get_account", {})
