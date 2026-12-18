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
    "list_account_users",
    "get_account_user",
    "invite_account_user",
    "list_account_invitations",
    "revoke_account_invitation",
    "suspend_account_user",
    "reactivate_account_user",
    "remove_account_user",
    "assign_user_to_organization",
    "unassign_user_from_organization",
    "assign_user_to_workspace",
    "unassign_user_from_workspace",
    "list_organizations_of_account",
    "create_organization_in_account",
}
GROUP = "22222222-2222-2222-2222-222222222222"
GROUP_TOOLS = {
    "list_account_groups",
    "get_account_group",
    "create_account_group",
    "update_account_group",
    "delete_account_group",
    "list_account_group_members",
    "add_account_group_members",
    "remove_account_group_member",
    "assign_group_to_organization",
    "unassign_group_from_organization",
    "assign_group_to_workspace",
    "unassign_group_from_workspace",
}
ACCOUNT_TOOLS |= GROUP_TOOLS | {"list_account_previews", "set_account_preview"}
PRINCIPAL = "iaizdi2vcjdo"
PRINCIPAL_TOOLS = {
    "list_service_principals",
    "get_service_principal",
    "create_service_principal",
    "update_service_principal",
    "disable_service_principal",
    "enable_service_principal",
    "delete_service_principal",
    "assign_service_principal_to_organization",
    "unassign_service_principal_from_organization",
    "revoke_service_principal_token",
}
IDENTITY_TOOLS = {
    "get_account_identity",
    "add_account_domain",
    "verify_account_domain",
    "remove_account_domain",
    "get_account_setup_link",
    "set_organization_auto_join",
}
ACCOUNT_TOOLS |= PRINCIPAL_TOOLS | IDENTITY_TOOLS
DESTRUCTIVE = {
    "remove_account_domain",
    "disable_service_principal",
    "delete_service_principal",
    "unassign_service_principal_from_organization",
    "revoke_service_principal_token",
    "delete_account_group",
    "remove_account_group_member",
    "unassign_group_from_organization",
    "unassign_group_from_workspace",
    "revoke_account_admin",
    "revoke_account_invitation",
    "suspend_account_user",
    "remove_account_user",
    "unassign_user_from_organization",
    "unassign_user_from_workspace",
}
ORG = "k3j9x2m4pqrt"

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
    (
        "list_account_users",
        {"q": "ana", "status": "suspended"},
        "GET",
        "users/",
        {"q": "ana", "status": "suspended", "page": "1", "page_size": "25"},
        None,
    ),
    ("get_account_user", {"user_id": ADMIN}, "GET", f"users/{ADMIN}/", {}, None),
    (
        "invite_account_user",
        {"email": "new@acme.test"},
        "POST",
        "invitations/",
        {},
        {"email": "new@acme.test"},
    ),
    ("list_account_invitations", {}, "GET", "invitations/", {}, None),
    (
        "revoke_account_invitation",
        {"invitation_id": ADMIN},
        "DELETE",
        f"invitations/{ADMIN}/",
        {},
        None,
    ),
    ("suspend_account_user", {"user_id": ADMIN}, "POST", f"users/{ADMIN}/suspend/", {}, None),
    ("reactivate_account_user", {"user_id": ADMIN}, "POST", f"users/{ADMIN}/reactivate/", {}, None),
    ("remove_account_user", {"user_id": ADMIN}, "DELETE", f"users/{ADMIN}/", {}, None),
    (
        "assign_user_to_organization",
        {"user_id": ADMIN, "organization": ORG},
        "PUT",
        f"users/{ADMIN}/organizations/{ORG}/",
        {},
        {"role": "member"},
    ),
    (
        "unassign_user_from_organization",
        {"user_id": ADMIN, "organization": ORG},
        "DELETE",
        f"users/{ADMIN}/organizations/{ORG}/",
        {},
        None,
    ),
    (
        "assign_user_to_workspace",
        {"user_id": ADMIN, "organization": ORG, "workspace": "default", "role": "owner"},
        "PUT",
        f"users/{ADMIN}/organizations/{ORG}/workspaces/default/",
        {},
        {"role": "owner"},
    ),
    (
        "unassign_user_from_workspace",
        {"user_id": ADMIN, "organization": ORG, "workspace": "default"},
        "DELETE",
        f"users/{ADMIN}/organizations/{ORG}/workspaces/default/",
        {},
        None,
    ),
    ("list_organizations_of_account", {}, "GET", "organizations/", {}, None),
    (
        "create_organization_in_account",
        {"name": "Acme EU", "owner": "ana@acme.test"},
        "POST",
        "organizations/",
        {},
        {"name": "Acme EU", "owner": "ana@acme.test"},
    ),
    (
        "list_account_groups",
        {"q": "plat"},
        "GET",
        "groups/",
        {"q": "plat", "page": "1", "page_size": "25"},
        None,
    ),
    ("get_account_group", {"group_id": GROUP}, "GET", f"groups/{GROUP}/", {}, None),
    (
        "create_account_group",
        {"name": "Platform"},
        "POST",
        "groups/",
        {},
        {"name": "Platform", "description": ""},
    ),
    (
        "update_account_group",
        {"group_id": GROUP, "name": "Core"},
        "PATCH",
        f"groups/{GROUP}/",
        {},
        {"name": "Core"},
    ),
    ("delete_account_group", {"group_id": GROUP}, "DELETE", f"groups/{GROUP}/", {}, None),
    (
        "list_account_group_members",
        {"group_id": GROUP},
        "GET",
        f"groups/{GROUP}/members/",
        {"page": "1", "page_size": "25"},
        None,
    ),
    (
        "add_account_group_members",
        {"group_id": GROUP, "users": ["ana@acme.test"]},
        "POST",
        f"groups/{GROUP}/members/",
        {},
        {"users": ["ana@acme.test"]},
    ),
    (
        "remove_account_group_member",
        {"group_id": GROUP, "user": "ana@acme.test"},
        "POST",
        f"groups/{GROUP}/members/remove/",
        {},
        {"user": "ana@acme.test"},
    ),
    (
        "list_account_group_members",
        {"group_id": GROUP, "kind": "group"},
        "GET",
        f"groups/{GROUP}/members/",
        {"kind": "group", "page": "1", "page_size": "25"},
        None,
    ),
    (
        "add_account_group_members",
        {"group_id": GROUP, "groups": [GROUP], "service_principals": ["abc123def"]},
        "POST",
        f"groups/{GROUP}/members/",
        {},
        {"groups": [GROUP], "service_principals": ["abc123def"]},
    ),
    (
        "remove_account_group_member",
        {"group_id": GROUP, "group": GROUP},
        "POST",
        f"groups/{GROUP}/members/remove/",
        {},
        {"group": GROUP},
    ),
    (
        "assign_group_to_organization",
        {"group_id": GROUP, "organization": ORG, "role": "requester"},
        "PUT",
        f"groups/{GROUP}/organizations/{ORG}/",
        {},
        {"role": "requester"},
    ),
    (
        "unassign_group_from_organization",
        {"group_id": GROUP, "organization": ORG},
        "DELETE",
        f"groups/{GROUP}/organizations/{ORG}/",
        {},
        None,
    ),
    (
        "assign_group_to_workspace",
        {"group_id": GROUP, "organization": ORG, "workspace": "default"},
        "PUT",
        f"groups/{GROUP}/organizations/{ORG}/workspaces/default/",
        {},
        {"role": "member"},
    ),
    (
        "unassign_group_from_workspace",
        {"group_id": GROUP, "organization": ORG, "workspace": "default"},
        "DELETE",
        f"groups/{GROUP}/organizations/{ORG}/workspaces/default/",
        {},
        None,
    ),
    ("list_account_previews", {}, "GET", "previews/", {}, None),
    (
        "set_account_preview",
        {"key": "new-editor", "enabled": True},
        "PUT",
        "previews/new-editor/",
        {},
        {"enabled": True},
    ),
    (
        "list_service_principals",
        {},
        "GET",
        "service-principals/",
        {"page": "1", "page_size": "25"},
        None,
    ),
    (
        "get_service_principal",
        {"principal_id": PRINCIPAL},
        "GET",
        f"service-principals/{PRINCIPAL}/",
        {},
        None,
    ),
    (
        "create_service_principal",
        {"name": "Deployer"},
        "POST",
        "service-principals/",
        {},
        {"name": "Deployer", "description": ""},
    ),
    (
        "update_service_principal",
        {"principal_id": PRINCIPAL, "description": "CI"},
        "PATCH",
        f"service-principals/{PRINCIPAL}/",
        {},
        {"description": "CI"},
    ),
    (
        "disable_service_principal",
        {"principal_id": PRINCIPAL},
        "POST",
        f"service-principals/{PRINCIPAL}/disable/",
        {},
        None,
    ),
    (
        "enable_service_principal",
        {"principal_id": PRINCIPAL},
        "POST",
        f"service-principals/{PRINCIPAL}/enable/",
        {},
        None,
    ),
    (
        "delete_service_principal",
        {"principal_id": PRINCIPAL},
        "DELETE",
        f"service-principals/{PRINCIPAL}/",
        {},
        None,
    ),
    (
        "assign_service_principal_to_organization",
        {"principal_id": PRINCIPAL, "organization": ORG, "role": "admin"},
        "PUT",
        f"service-principals/{PRINCIPAL}/organizations/{ORG}/",
        {},
        {"role": "admin"},
    ),
    (
        "unassign_service_principal_from_organization",
        {"principal_id": PRINCIPAL, "organization": ORG},
        "DELETE",
        f"service-principals/{PRINCIPAL}/organizations/{ORG}/",
        {},
        None,
    ),
    (
        "revoke_service_principal_token",
        {"principal_id": PRINCIPAL, "token_id": GROUP},
        "DELETE",
        f"service-principals/{PRINCIPAL}/tokens/{GROUP}/",
        {},
        None,
    ),
    ("get_account_identity", {}, "GET", "identity/", {}, None),
    (
        "add_account_domain",
        {"domain": "acme.com"},
        "POST",
        "identity/domains/",
        {},
        {"domain": "acme.com"},
    ),
    (
        "verify_account_domain",
        {"domain_id": "org_domain_01H"},
        "POST",
        "identity/domains/org_domain_01H/verify/",
        {},
        None,
    ),
    (
        "remove_account_domain",
        {"domain_id": "org_domain_01H"},
        "DELETE",
        "identity/domains/org_domain_01H/",
        {},
        None,
    ),
    (
        "get_account_setup_link",
        {"intent": "dsync"},
        "POST",
        "identity/setup-link/",
        {},
        {"intent": "dsync"},
    ),
    (
        "set_organization_auto_join",
        {"organization": ORG, "jit_role": "member"},
        "PUT",
        f"identity/organizations/{ORG}/",
        {},
        {"jit_role": "member"},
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
    for name in ACCOUNT_TOOLS:
        assert tools[name].annotations.destructive_hint is (name in DESTRUCTIVE), name
        assert len(tools[name].description.strip()) >= 20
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


@pytest.mark.parametrize(
    "arguments",
    [
        {"user_id": "not-a-uuid", "organization": ORG},
        {"user_id": ADMIN, "organization": "../../orgs/acme"},
        {"user_id": ADMIN, "organization": f"{ORG}/workspaces/x"},
    ],
)
async def test_ids_that_would_reach_another_endpoint_are_refused(account_server, bentra, arguments):
    with pytest.raises(ToolError):
        await account_server.call_tool("assign_user_to_organization", arguments)
    assert bentra.calls == []


async def test_a_workspace_slug_cannot_add_path_segments(account_server, bentra):
    with pytest.raises(ToolError):
        await account_server.call_tool(
            "assign_user_to_workspace",
            {"user_id": ADMIN, "organization": ORG, "workspace": "a/../../b"},
        )
    assert bentra.calls == []


async def test_a_group_cannot_be_given_an_admin_role(account_server, bentra):
    with pytest.raises(ToolError):
        await account_server.call_tool(
            "assign_group_to_organization",
            {"group_id": GROUP, "organization": ORG, "role": "admin"},
        )
    assert bentra.calls == []


async def test_updating_a_group_needs_something_to_change(account_server, bentra):
    with pytest.raises(ToolError, match="name or a description"):
        await account_server.call_tool("update_account_group", {"group_id": GROUP})
    assert bentra.calls == []


async def test_no_tool_issues_a_service_principal_token(account_server):
    """A new token is shown once, to a person in the console or to a script calling the API
    on purpose. It never passes through an AI agent's context."""
    names = {t.name for t in await account_server.list_tools()}
    assert not {n for n in names if "issue" in n or "rotate" in n}


async def test_a_service_principal_cannot_be_made_an_owner(account_server, bentra):
    with pytest.raises(ToolError):
        await account_server.call_tool(
            "assign_service_principal_to_organization",
            {"principal_id": PRINCIPAL, "organization": ORG, "role": "owner"},
        )
    assert bentra.calls == []


async def test_a_domain_id_cannot_add_path_segments(account_server, bentra):
    with pytest.raises(ToolError):
        await account_server.call_tool("remove_account_domain", {"domain_id": "x/../../users"})
    assert bentra.calls == []


async def test_group_member_tools_need_something_to_act_on(account_server, bentra):
    with pytest.raises(ToolError, match="users, groups or service_principals"):
        await account_server.call_tool("add_account_group_members", {"group_id": GROUP})
    with pytest.raises(ToolError, match="exactly one"):
        await account_server.call_tool(
            "remove_account_group_member",
            {"group_id": GROUP, "user": "ana@acme.test", "group": GROUP},
        )
    assert bentra.calls == []
