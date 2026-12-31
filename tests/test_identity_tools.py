"""Cloud identity provider tools call the right endpoints, keep bad input away from Bentra, and
hand its refusals to the agent. Bentra enforces who may do what."""

import pytest
from mcp.server.mcpserver.exceptions import ToolError

pytestmark = pytest.mark.anyio

API = "/orgs/acme/api/v1/"
PROVIDER = "5c0e6a8e-1b2c-4d3e-8f90-a1b2c3d4e5f6"
STACK = "7a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d"
PROJECT = "0b8f7d3c-1a2b-4c5d-8e9f-a0b1c2d3e4f5"
PAGE = {"page": "1", "page_size": "100"}
ROLE = {"role_arn": "arn:aws:iam::123456789012:role/deploy"}
SUBJECTS = "identity-providers/subjects/"
OPTIONS = f"stacks/{STACK}/identity-providers/"
TOOLS = {
    "list_identity_providers",
    "get_identity_provider",
    "create_identity_provider",
    "update_identity_provider",
    "delete_identity_provider",
    "set_identity_provider_availability",
    "get_trust_subjects",
    "list_stack_identity_options",
    "select_stack_identity_provider",
    "clear_stack_identity_provider",
}

CASES = [
    ("list_identity_providers", {}, "GET", "identity-providers/", PAGE, None),
    (
        "list_identity_providers",
        {"workspace": "platform", "cloud": "aws", "query": "deploy"},
        "GET",
        "identity-providers/",
        {"workspace": "platform", "cloud": "aws", "q": "deploy", **PAGE},
        None,
    ),
    (
        "create_identity_provider",
        {"name": "Deploy", "cloud": "aws", "config": ROLE},
        "POST",
        "identity-providers/",
        {},
        {"name": "Deploy", "cloud": "aws", "mode": "bentra", "phase": "both", "config": ROLE},
    ),
    (
        "create_identity_provider",
        {
            "name": "Token",
            "cloud": "oidc",
            "config": {"env": "VAULT_JWT"},
            "audience": "vault",
            "phase": "plan",
            "workspace": "platform",
            "limited": True,
            "project_ids": [PROJECT],
            "stack_ids": [STACK],
        },
        "POST",
        "identity-providers/",
        {},
        {
            "name": "Token",
            "cloud": "oidc",
            "mode": "bentra",
            "phase": "plan",
            "config": {"env": "VAULT_JWT"},
            "audience": "vault",
            "workspace": "platform",
            "availability": {
                "limited": True,
                "workspaces": [],
                "projects": [PROJECT],
                "stacks": [STACK],
            },
        },
    ),
    (
        "update_identity_provider",
        {"provider_id": PROVIDER, "phase": "apply", "audience": ""},
        "PATCH",
        f"identity-providers/{PROVIDER}/",
        {},
        {"phase": "apply", "audience": ""},
    ),
    (
        "delete_identity_provider",
        {"provider_id": PROVIDER},
        "DELETE",
        f"identity-providers/{PROVIDER}/",
        {},
        None,
    ),
    (
        "delete_identity_provider",
        {"provider_id": PROVIDER, "detach": True},
        "DELETE",
        f"identity-providers/{PROVIDER}/",
        {"detach": "true"},
        None,
    ),
    (
        "set_identity_provider_availability",
        {"provider_id": PROVIDER, "limited": True, "workspaces": ["data"], "detach": True},
        "PUT",
        f"identity-providers/{PROVIDER}/availability/",
        {},
        {"limited": True, "workspaces": ["data"], "projects": [], "stacks": [], "detach": True},
    ),
    (
        "set_identity_provider_availability",
        {"provider_id": PROVIDER, "limited": False},
        "PUT",
        f"identity-providers/{PROVIDER}/availability/",
        {},
        {"limited": False},
    ),
    (
        "get_trust_subjects",
        {"scope": "organization"},
        "GET",
        SUBJECTS,
        {"scope": "organization", "phase": "both"},
        None,
    ),
    (
        "get_trust_subjects",
        {"scope": "workspace", "id": "platform", "phase": "plan"},
        "GET",
        SUBJECTS,
        {"scope": "workspace", "id": "platform", "phase": "plan"},
        None,
    ),
    (
        "get_trust_subjects",
        {"scope": "project", "id": "none", "workspace": "platform"},
        "GET",
        SUBJECTS,
        {"scope": "project", "id": "none", "workspace": "platform", "phase": "both"},
        None,
    ),
    (
        "get_trust_subjects",
        {"scope": "stack", "id": STACK, "phase": "apply"},
        "GET",
        SUBJECTS,
        {"scope": "stack", "id": STACK, "phase": "apply"},
        None,
    ),
    (
        "list_stack_identity_options",
        {"stack_id": STACK, "cloud": "gcp", "phase": "apply", "query": "x"},
        "GET",
        OPTIONS,
        {"cloud": "gcp", "phase": "apply", "q": "x", **PAGE},
        None,
    ),
    (
        "select_stack_identity_provider",
        {"stack_id": STACK, "cloud": "azure", "provider_id": PROVIDER},
        "PUT",
        f"{OPTIONS}azure/",
        {},
        {"provider": PROVIDER},
    ),
    (
        "clear_stack_identity_provider",
        {"stack_id": STACK, "cloud": "gcp"},
        "DELETE",
        f"{OPTIONS}gcp/",
        {},
        None,
    ),
    (
        "clear_stack_identity_provider",
        {"stack_id": STACK, "cloud": "aws", "phase": "plan"},
        "DELETE",
        f"{OPTIONS}aws/",
        {"phase": "plan"},
        None,
    ),
]


@pytest.mark.parametrize(("tool", "arguments", "method", "path", "query", "body"), CASES)
async def test_tool_calls_endpoint(server, bentra, tool, arguments, method, path, query, body):
    await server.call_tool(tool, arguments)
    assert (bentra.last.method, bentra.last.url.path) == (method, API + path)
    assert dict(bentra.last.url.params) == query
    if body is not None:
        assert bentra.last_json() == body


async def test_a_provider_comes_with_its_availability_only_for_who_manages_it(server, bentra):
    path = f"{API}identity-providers/{PROVIDER}/"
    bentra.body = {"id": PROVIDER, "can_manage": False}
    await server.call_tool("get_identity_provider", {"provider_id": PROVIDER})
    assert [call.url.path for call in bentra.calls] == [path]
    bentra.calls.clear()
    bentra.body = {"id": PROVIDER, "can_manage": True, "limited": True}
    result = await server.call_tool("get_identity_provider", {"provider_id": PROVIDER})
    assert [call.url.path for call in bentra.calls] == [path, path + "availability/"]
    assert "availability" in str(result.content)


async def test_the_names_come_back_with_the_subject(server, bentra):
    bentra.body = {
        "subject": f"org:1:workspace:2:project:none:stack:{STACK}",
        "names": {"stack": {"id": STACK, "name": "network-dev"}},
    }
    result = await server.call_tool("get_trust_subjects", {"scope": "stack", "id": STACK})
    assert "network-dev" in str(result.content)


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("update_identity_provider", {"provider_id": PROVIDER, "phase": "plan"}),
        ("delete_identity_provider", {"provider_id": PROVIDER}),
        ("set_identity_provider_availability", {"provider_id": PROVIDER, "limited": True}),
    ],
)
async def test_a_provider_in_use_names_its_stacks(server, bentra, tool, arguments):
    bentra.status = 409
    bentra.body = {
        "error": "Stacks sign in with this identity provider: network-dev. Clear it there first.",
        "code": "identity_provider_in_use",
        "stacks": [
            {"id": STACK, "name": f"stack-{number}", "workspace": "default"} for number in range(50)
        ],
        "stack_count": 60,
    }
    with pytest.raises(ToolError) as refused:
        await server.call_tool(tool, arguments)
    message = str(refused.value)
    assert "Stacks (60)" in message and "10 more not listed" in message
    assert f"stack-49 (workspace default, {STACK})" in message


@pytest.mark.parametrize("tool", ["create_identity_provider", "select_stack_identity_provider"])
async def test_a_refusal_reaches_the_agent(server, bentra, tool):
    bentra.status = 403
    bentra.body = {"error": "You can't manage identity providers here.", "code": "forbidden"}
    arguments = {
        "create_identity_provider": {"name": "x", "cloud": "aws", "config": ROLE},
        "select_stack_identity_provider": {
            "stack_id": STACK,
            "cloud": "aws",
            "provider_id": PROVIDER,
        },
    }[tool]
    with pytest.raises(ToolError, match="You can't manage identity providers here"):
        await server.call_tool(tool, arguments)


@pytest.mark.parametrize(
    ("tool", "arguments", "message"),
    [
        ("update_identity_provider", {"provider_id": PROVIDER}, "at least one"),
        ("delete_identity_provider", {"provider_id": "../stacks"}, "must be a UUID"),
        ("get_trust_subjects", {"scope": "stack"}, "Pass `id`"),
        ("get_trust_subjects", {"scope": "stack", "id": "network-dev"}, "must be a UUID"),
        ("get_trust_subjects", {"scope": "project", "id": "none"}, "Pass `workspace`"),
        (
            "set_identity_provider_availability",
            {"provider_id": PROVIDER, "limited": False, "workspaces": ["data"]},
            "limited=true",
        ),
        (
            "create_identity_provider",
            {"name": "x", "cloud": "aws", "config": ROLE, "stack_ids": [STACK]},
            "limited=true",
        ),
        ("clear_stack_identity_provider", {"stack_id": STACK, "cloud": "../state"}, "cloud"),
        (
            "clear_stack_identity_provider",
            {"stack_id": STACK, "cloud": "aws", "phase": "both"},
            "phase",
        ),
    ],
)
async def test_bad_input_never_reaches_bentra(server, bentra, tool, arguments, message):
    with pytest.raises(ToolError, match=message):
        await server.call_tool(tool, arguments)
    assert bentra.calls == []


async def test_the_old_tools_are_gone_and_the_new_ones_say_identifiers_only(server):
    tools = {tool.name: tool for tool in await server.list_tools()}
    assert TOOLS <= set(tools)
    assert not {"set_stack_identity", "remove_stack_identity"} & set(tools)
    create = tools["create_identity_provider"]
    assert "never a secret" in create.description
    for setting in ("tenant_id", "role_arn", "workload_identity_provider", "env"):
        assert setting in str(create.input_schema)


async def test_the_guide_explains_providers_phases_and_subjects(server):
    guide = list(await server.read_resource("bentra://guides/infrastructure"))[0].content
    for expected in (
        "create_identity_provider",
        "get_trust_subjects",
        "select_stack_identity_provider",
        ":project:<project id|none>:stack:<stack id>",
        ":apply",
    ):
        assert expected in guide
    assert "operation:<plan|apply>" not in guide
    assert "set_stack_identity" not in guide


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("add_workspace_member", {"workspace": "data", "users": ["bob"]}),
        ("change_workspace_member_role", {"workspace": "data", "workspace_member_id": STACK}),
        ("change_workspace_group_role", {"workspace": "data", "workspace_group_id": STACK}),
        ("grant_group_workspace_access", {"workspace": "data", "group_id": STACK}),
    ],
)
async def test_owner_is_still_taken_for_the_workspace_admin_role(server, bentra, tool, arguments):
    tools = {each.name: each for each in await server.list_tools()}
    schema = tools[tool].input_schema["properties"]["role"]
    assert schema["enum"] == ["admin", "member"]
    bentra.body = {"success": True, "member": {"id": STACK, "role": "admin"}}
    result = await server.call_tool(tool, {**arguments, "role": "owner"})
    assert bentra.last_json()["role"] == "admin"
    assert "owner" not in str(result.content)
