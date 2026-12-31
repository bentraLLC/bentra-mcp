"""Stack and state backend tools call the right endpoints, mark destructive calls, never return
a secret variable's value, and offer no way to download or roll back state."""

from dataclasses import replace

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from bentra_mcp.server import build_server

pytestmark = pytest.mark.anyio

API = "/orgs/acme/api/v1/"
STACK = "5c0e6a8e-1b2c-4d3e-8f90-a1b2c3d4e5f6"
PLAN = "7a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d"
VAR = "8b2c3d4e-5f6a-4b7c-9d8e-0f1a2b3c4d5e"
COL = "9c3d4e5f-6a7b-4c8d-ae9f-1a2b3c4d5e6f"
POOL = "ad4e5f6a-7b8c-4d9e-bfa0-2b3c4d5e6f70"
BACKEND = "be5f6a7b-8c9d-4eaf-80b1-3c4d5e6f7081"
TENANT = "c0ffee00-0000-4000-8000-000000000001"
CLIENT = "c0ffee00-0000-4000-8000-000000000002"
CONNECTOR = "d0c0ffee-0000-4000-8000-000000000003"
GROUP = "e1c0ffee-0000-4000-8000-000000000004"
GRANT = "f2c0ffee-0000-4000-8000-000000000005"
PAGE = {"page": "1", "page_size": "25"}
PAGE_100 = {"page": "1", "page_size": "100"}

CASES = [
    # tool, arguments, method, path, query, json body
    ("list_stacks", {}, "GET", "stacks/", PAGE, None),
    (
        "list_stacks",
        {
            "status": "applied",
            "workspace": "platform",
            "query": "net",
            "page": 2,
            "page_size": 10,
        },
        "GET",
        "stacks/",
        {
            "status": "applied",
            "workspace": "platform",
            "q": "net",
            "page": "2",
            "page_size": "10",
        },
        None,
    ),
    ("get_stack", {"stack_id": STACK}, "GET", f"stacks/{STACK}/", {}, None),
    (
        "create_stack",
        {
            "workspace": "platform",
            "name": "network-dev",
            "connector_id": CONNECTOR,
            "repository": "https://git.example.test/acme/infra",
            "ref": "main",
            "engine": "opentofu",
            "engine_version": "1.8.5",
        },
        "POST",
        "stacks/",
        {},
        {
            "workspace": "platform",
            "name": "network-dev",
            "engine": "opentofu",
            "engine_version": "1.8.5",
            "source": {
                "connector_id": CONNECTOR,
                "repository": "https://git.example.test/acme/infra",
                "ref": "main",
                "ref_type": "branch",
                "directory": "",
            },
            "description": "",
            "tags": [],
            "variables": [],
            "collections": [],
            "auto_apply": False,
        },
    ),
    (
        "create_stack",
        {
            "workspace": "platform",
            "name": "network-prod",
            "connector_id": CONNECTOR,
            "repository": "https://git.example.test/acme/infra",
            "ref": "v1.2.0",
            "ref_type": "tag",
            "directory": "envs/network",
            "engine": "terraform",
            "engine_version": "1.5.7",
            "description": "Prod network",
            "tags": ["env:prod"],
            "variables": [{"key": "region", "value": "westeurope"}],
            "state_backend": "prod-state",
            "state_key": "network/prod.tfstate",
            "collections": [COL],
            "runner_pool_id": POOL,
            "auto_apply": True,
        },
        "POST",
        "stacks/",
        {},
        {
            "workspace": "platform",
            "name": "network-prod",
            "engine": "terraform",
            "engine_version": "1.5.7",
            "source": {
                "connector_id": CONNECTOR,
                "repository": "https://git.example.test/acme/infra",
                "ref": "v1.2.0",
                "ref_type": "tag",
                "directory": "envs/network",
            },
            "description": "Prod network",
            "tags": ["env:prod"],
            "variables": [
                {
                    "key": "region",
                    "value": "westeurope",
                    "category": "terraform",
                    "is_secret": False,
                    "hcl": False,
                }
            ],
            "collections": [COL],
            "auto_apply": True,
            "state_backend": "prod-state",
            "state_key": "network/prod.tfstate",
            "runner_pool": POOL,
        },
    ),
    (
        "create_stack",
        {
            "workspace": "platform",
            "name": "network-dev",
            "engine": "opentofu",
            "engine_version": "1.8.5",
            "connection_type": "cli",
            "cli_match_mode": "tags",
            "tags": ["env:dev"],
        },
        "POST",
        "stacks/",
        {},
        {
            "workspace": "platform",
            "name": "network-dev",
            "engine": "opentofu",
            "engine_version": "1.8.5",
            "connection_type": "cli",
            "cli_match_mode": "tags",
            "description": "",
            "tags": ["env:dev"],
            "variables": [],
            "collections": [],
            "auto_apply": False,
        },
    ),
    (
        "update_stack",
        {
            "stack_id": STACK,
            "engine_version": "1.9.0",
            "connection_type": "vcs",
            "source": {
                "connector_id": CONNECTOR,
                "repository": "https://git.example.test/acme/infra",
                "ref": "main",
                "directory": "envs/dev",
            },
        },
        "PATCH",
        f"stacks/{STACK}/",
        {},
        {
            "engine_version": "1.9.0",
            "connection_type": "vcs",
            "source": {
                "connector_id": CONNECTOR,
                "repository": "https://git.example.test/acme/infra",
                "ref": "main",
                "ref_type": "branch",
                "directory": "envs/dev",
            },
        },
    ),
    (
        "update_stack",
        {"stack_id": STACK, "connection_type": "cli", "cli_match_mode": "name"},
        "PATCH",
        f"stacks/{STACK}/",
        {},
        {"connection_type": "cli", "cli_match_mode": "name"},
    ),
    (
        "update_stack",
        {"stack_id": STACK, "tags": [], "runner_pool_id": POOL, "auto_apply": True},
        "PATCH",
        f"stacks/{STACK}/",
        {},
        {"tags": [], "runner_pool": POOL, "auto_apply": True},
    ),
    (
        "update_stack",
        {"stack_id": STACK, "use_default_runner_pool": True, "auto_apply": False},
        "PATCH",
        f"stacks/{STACK}/",
        {},
        {"runner_pool": None, "auto_apply": False},
    ),
    (
        "list_stack_permissions",
        {"stack_id": STACK},
        "GET",
        f"stacks/{STACK}/permissions/",
        PAGE_100,
        None,
    ),
    (
        "list_stack_permissions",
        {"stack_id": STACK, "page": 2, "page_size": 20},
        "GET",
        f"stacks/{STACK}/permissions/",
        {"page": "2", "page_size": "20"},
        None,
    ),
    (
        "set_stack_permission",
        {"stack_id": STACK, "role": "editor", "user_id": "42"},
        "POST",
        f"stacks/{STACK}/permissions/",
        {},
        {"role": "editor", "principal": {"type": "user", "id": "42"}},
    ),
    (
        "set_stack_permission",
        {"stack_id": STACK, "role": "admin", "group_id": GROUP},
        "POST",
        f"stacks/{STACK}/permissions/",
        {},
        {"role": "admin", "principal": {"type": "group", "id": GROUP}},
    ),
    (
        "remove_stack_permission",
        {"stack_id": STACK, "grant_id": GRANT},
        "DELETE",
        f"stacks/{STACK}/permissions/{GRANT}/",
        {},
        None,
    ),
    ("archive_stack", {"stack_id": STACK}, "POST", f"stacks/{STACK}/archive/", {}, {}),
    (
        "run_stack_operation",
        {"stack_id": STACK, "operation": "destroy"},
        "POST",
        f"stacks/{STACK}/operations/",
        {},
        {"operation": "destroy"},
    ),
    ("list_stack_runs", {"stack_id": STACK}, "GET", f"stacks/{STACK}/runs/", PAGE, None),
    (
        "list_stack_plans",
        {"stack_id": STACK, "status": "pending"},
        "GET",
        f"stacks/{STACK}/plans/",
        {**PAGE, "status": "pending"},
        None,
    ),
    (
        "get_stack_plan",
        {"stack_id": STACK, "plan_id": PLAN},
        "GET",
        f"stacks/{STACK}/plans/{PLAN}/",
        {},
        None,
    ),
    (
        "list_stack_plan_changes",
        {"stack_id": STACK, "plan_id": PLAN, "page": 2},
        "GET",
        f"stacks/{STACK}/plans/{PLAN}/changes/",
        {"page": "2", "page_size": "100"},
        None,
    ),
    (
        "list_stack_resources",
        {"stack_id": STACK, "query": "azurerm_"},
        "GET",
        f"stacks/{STACK}/resources/",
        {**PAGE_100, "q": "azurerm_"},
        None,
    ),
    (
        "list_stack_resources",
        {"stack_id": STACK, "type": "net_vpc", "sort": "-provider", "page": 2, "page_size": 20},
        "GET",
        f"stacks/{STACK}/resources/",
        {"type": "net_vpc", "sort": "-provider", "page": "2", "page_size": "20"},
        None,
    ),
    ("list_stack_outputs", {"stack_id": STACK}, "GET", f"stacks/{STACK}/outputs/", PAGE_100, None),
    (
        "list_stack_outputs",
        {"stack_id": STACK, "query": "url"},
        "GET",
        f"stacks/{STACK}/outputs/",
        {**PAGE_100, "q": "url"},
        None,
    ),
    (
        "list_stack_state_versions",
        {"stack_id": STACK},
        "GET",
        f"stacks/{STACK}/state/versions/",
        PAGE,
        None,
    ),
    (
        "list_stack_variables",
        {"stack_id": STACK},
        "GET",
        f"stacks/{STACK}/variables/",
        PAGE_100,
        None,
    ),
    (
        "set_stack_variable",
        {"stack_id": STACK, "key": "TF_LOG", "value": "INFO", "category": "env"},
        "POST",
        f"stacks/{STACK}/variables/",
        {},
        {"key": "TF_LOG", "value": "INFO", "category": "env", "is_secret": False, "hcl": False},
    ),
    (
        "update_stack_variable",
        {"stack_id": STACK, "variable_id": VAR, "value": "{ size = 2 }", "hcl": True},
        "PATCH",
        f"stacks/{STACK}/variables/{VAR}/",
        {},
        {"value": "{ size = 2 }", "hcl": True},
    ),
    (
        "delete_stack_variable",
        {"stack_id": STACK, "variable_id": VAR},
        "DELETE",
        f"stacks/{STACK}/variables/{VAR}/",
        {},
        None,
    ),
    (
        "list_stack_collections",
        {"stack_id": STACK},
        "GET",
        f"stacks/{STACK}/collections/",
        {"page_size": "100"},
        None,
    ),
    (
        "attach_stack_collection",
        {"stack_id": STACK, "collection_id": COL},
        "POST",
        f"stacks/{STACK}/collections/",
        {},
        {"collection_id": COL},
    ),
    (
        "detach_stack_collection",
        {"stack_id": STACK, "collection_id": COL},
        "DELETE",
        f"stacks/{STACK}/collections/{COL}/",
        {},
        None,
    ),
    (
        "list_stack_identities",
        {"stack_id": STACK},
        "GET",
        f"stacks/{STACK}/identities/",
        {"page_size": "100"},
        None,
    ),
    ("list_state_backends", {}, "GET", "state-backends/", PAGE_100, None),
    (
        "list_state_backends",
        {"query": "prod", "backend_type": "s3"},
        "GET",
        "state-backends/",
        {**PAGE_100, "q": "prod", "type": "s3"},
        None,
    ),
    (
        "list_state_backends",
        {"usable_in": "platform", "workspace": "platform"},
        "GET",
        "state-backends/",
        {**PAGE_100, "usable_in": "platform", "workspace": "platform"},
        None,
    ),
    (
        "get_stack_state_location",
        {"stack_id": STACK},
        "GET",
        f"stacks/{STACK}/state/backend/",
        {},
        None,
    ),
    (
        "get_stack_state_location",
        {"stack_id": STACK, "target": "prod-state", "state_key": "a/b"},
        "GET",
        f"stacks/{STACK}/state/backend/",
        {"state_backend": "prod-state", "state_key": "a/b"},
        None,
    ),
    (
        "move_stack_state",
        {"stack_id": STACK, "target": "prod-state", "state_key": "a/b"},
        "PUT",
        f"stacks/{STACK}/state/backend/",
        {},
        {"state_backend": "prod-state", "state_key": "a/b"},
    ),
    (
        "move_stack_state",
        {"stack_id": STACK, "target": "bentra"},
        "PUT",
        f"stacks/{STACK}/state/backend/",
        {},
        {"state_backend": None},
    ),
    (
        "create_state_backend",
        {
            "name": "ours",
            "backend_type": "gcs",
            "config": {"bucket": "tf-state"},
            "workspace": "platform",
        },
        "POST",
        "state-backends/",
        {},
        {
            "name": "ours",
            "type": "gcs",
            "config": {"bucket": "tf-state"},
            "workspace": "platform",
        },
    ),
    ("get_state_backend", {"backend_id": BACKEND}, "GET", f"state-backends/{BACKEND}/", {}, None),
    (
        "create_state_backend",
        {
            "name": "prod-state",
            "backend_type": "s3",
            "config": {"bucket": "tf-state", "region": "eu-west-1", "use_lockfile": True},
        },
        "POST",
        "state-backends/",
        {},
        {
            "name": "prod-state",
            "type": "s3",
            "config": {"bucket": "tf-state", "region": "eu-west-1", "use_lockfile": True},
        },
    ),
    (
        "update_state_backend",
        {"backend_id": BACKEND, "config": {"bucket": "tf-state", "region": "eu-west-1"}},
        "PATCH",
        f"state-backends/{BACKEND}/",
        {},
        {"config": {"bucket": "tf-state", "region": "eu-west-1"}},
    ),
    (
        "delete_state_backend",
        {"backend_id": BACKEND},
        "DELETE",
        f"state-backends/{BACKEND}/",
        {},
        None,
    ),
]


@pytest.mark.parametrize(("tool", "arguments", "method", "path", "query", "body"), CASES)
async def test_tool_calls_endpoint(server, bentra, tool, arguments, method, path, query, body):
    bentra.body = {"id": STACK}
    result = await server.call_tool(tool, arguments)
    assert not result.is_error, result
    request = bentra.last
    assert request.method == method
    assert request.url.path == API + path
    assert dict(request.url.params) == query
    if body is not None:
        assert bentra.last_json() == body


async def test_list_stacks_repeats_the_tag_filter(server, bentra):
    bentra.body = {"results": []}
    await server.call_tool("list_stacks", {"tags": ["env:prod", "team:net"]})
    assert bentra.last.url.params.get_list("tag") == ["env:prod", "team:net"]


async def test_secret_values_never_appear_in_tool_output(server, bentra):
    secret = "s3cr3t-value-from-a-misbehaving-server"
    row = {"id": VAR, "key": "ARM_CLIENT_SECRET", "is_secret": True, "value": secret}
    plain = {"id": VAR, "key": "region", "is_secret": False, "value": "westeurope"}
    bentra.body = {"count": 2, "results": [row, plain]}
    result = await server.call_tool("list_stack_variables", {"stack_id": STACK})
    assert secret not in result.content[0].text
    assert "westeurope" in result.content[0].text
    bentra.body = row
    for tool, arguments in (
        ("set_stack_variable", {"key": "K", "value": secret, "is_secret": True}),
        ("update_stack_variable", {"variable_id": VAR, "value": secret}),
    ):
        result = await server.call_tool(tool, {"stack_id": STACK, **arguments})
        assert secret not in result.content[0].text


async def test_sensitive_output_values_never_appear_in_tool_output(server, bentra):
    secret = "s3cr3t-output-from-a-misbehaving-server"
    bentra.body = {
        "count": 2,
        "results": [
            {"name": "db_password", "type": "string", "sensitive": True, "value": secret},
            {"name": "region", "type": "string", "sensitive": False, "value": "westeurope"},
        ],
    }
    result = await server.call_tool("list_stack_outputs", {"stack_id": STACK})
    text = result.content[0].text
    assert secret not in text
    assert "db_password" in text and "westeurope" in text


async def test_changes_need_something_to_change(server, bentra):
    for tool, arguments in (
        ("update_stack", {"stack_id": STACK}),
        ("update_stack_variable", {"stack_id": STACK, "variable_id": VAR}),
        ("update_state_backend", {"backend_id": BACKEND}),
    ):
        with pytest.raises(ToolError, match="at least one"):
            await server.call_tool(tool, arguments)
    assert bentra.calls == []


async def test_bad_ids_never_reach_the_url(server, bentra):
    for tool, arguments in (
        ("get_stack", {"stack_id": "../state-backends"}),
        ("get_stack_plan", {"stack_id": STACK, "plan_id": "../../state/rollback"}),
        ("list_stack_plan_changes", {"stack_id": STACK, "plan_id": "../../state/rollback"}),
        ("delete_state_backend", {"backend_id": "x"}),
        (
            "create_stack",
            {
                "workspace": "w",
                "name": "n",
                "connector_id": "nope",
                "repository": "https://git.example.test/a/b",
                "ref": "main",
                "engine": "opentofu",
                "engine_version": "1.8.5",
            },
        ),
        ("remove_stack_permission", {"stack_id": STACK, "grant_id": "../../x"}),
    ):
        with pytest.raises(ToolError, match="must be a UUID"):
            await server.call_tool(tool, arguments)
    assert bentra.calls == []


async def test_stacks_toolset(config, client):
    server = build_server(replace(config, toolsets=("stacks",)), client)
    tools = {t.name: t for t in await server.list_tools()}
    assert len(tools) == 50  # 31 stack, 8 project and 10 identity tools, and list_organizations
    for name in (
        "archive_stack",
        "run_stack_operation",
        "delete_stack_variable",
        "detach_stack_collection",
        "delete_state_backend",
        "move_stack_state",
        "delete_identity_provider",
        "set_identity_provider_availability",
        "clear_stack_identity_provider",
        "remove_stack_permission",
    ):
        assert tools[name].annotations.destructive_hint is True, name
    for name in ("create_stack", "set_stack_variable", "attach_stack_collection"):
        assert tools[name].annotations.destructive_hint is False, name
    # State holds secrets in plaintext: an agent can never download or roll it back.
    assert not any("download" in name or "rollback" in name for name in tools)
    assert not any("approve" in name for name in tools)  # plans are approved with approve_run
    assert "approve_run" in tools["run_stack_operation"].description
    # A long plan isn't whole in its detail: the agent is told, and where the rest is.
    assert "change_count" in tools["get_stack_plan"].description
    assert "list_stack_plan_changes" in tools["get_stack_plan"].description
    assert "never pass" in tools["create_state_backend"].description.lower()
    assert "nothing is" in tools["move_stack_state"].description.lower()
    assert "confirmation" in tools["move_stack_state"].description
    assert "paste a secret" in str(tools["set_stack_variable"].input_schema)
    read_only = build_server(replace(config, toolsets=("stacks",), read_only=True), client)
    read_tools = {t.name for t in await read_only.list_tools()}
    assert {"list_stacks", "get_stack_plan", "list_state_backends"} <= read_tools
    assert "run_stack_operation" not in read_tools


async def test_infrastructure_guide(server):
    contents = list(await server.read_resource("bentra://guides/infrastructure"))
    text = contents[0].content
    for expected in (
        "approve_run",
        "run_stack_operation",
        "attach_stack_collection",
        "grant_project_role",
    ):
        assert expected in text
    assert "bentra://guides/infrastructure" in server.instructions


async def test_set_stack_permission_needs_exactly_one_principal(server, bentra):
    for arguments in ({}, {"user_id": "1", "group_id": GROUP}):
        with pytest.raises(ToolError, match="exactly one"):
            await server.call_tool(
                "set_stack_permission", {"stack_id": STACK, "role": "editor", **arguments}
            )
    assert bentra.calls == []


async def test_texts_say_what_an_agents_token_cannot_approve(server):
    """Bentra answers 403 `scope_required` to these from an agent's default token."""
    tools = {t.name: t for t in await server.list_tools()}
    for name in ("approve_run", "update_stack"):
        assert "scope_required" in tools[name].description, name
        assert "in Bentra" in tools[name].description, name
    assert "destroy" in tools["approve_run"].description
    assert "approved by a person" in tools["run_stack_operation"].description
    for name in ("create_stack", "update_stack"):
        auto_apply = tools[name].input_schema["properties"]["auto_apply"]
        assert "refused" in auto_apply["description"], name
    guide = list(await server.read_resource("bentra://guides/infrastructure"))[0].content
    assert "**Approve a plan that destroys or replaces any resource**" in guide
    assert "**Turn auto-apply on**" in guide


NEW_STACK = {
    "workspace": "platform",
    "name": "network-dev",
    "engine": "opentofu",
    "engine_version": "1.8.5",
}


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({}, "connector_id, repository and ref"),
        ({"connector_id": CONNECTOR, "ref": "main"}, "connector_id, repository and ref"),
        ({"cli_match_mode": "tags"}, "connection_type=cli"),
        ({"connection_type": "cli", "ref": "main"}, "no repository"),
        ({"connection_type": "cli", "directory": "envs"}, "no repository"),
    ],
)
async def test_a_stack_has_a_repository_or_the_cli(server, bentra, arguments, message):
    with pytest.raises(ToolError, match=message):
        await server.call_tool("create_stack", {**NEW_STACK, **arguments})
    assert bentra.calls == []


async def test_a_new_source_is_whole_and_has_no_unknown_fields(server, bentra):
    source = {"connector_id": CONNECTOR, "repository": "https://git.example.test/a/b"}
    for bad in (source, {**source, "ref": "main", "branch": "main"}):
        with pytest.raises(ToolError):
            await server.call_tool("update_stack", {"stack_id": STACK, "source": bad})
    assert bentra.calls == []


async def test_an_unknown_field_of_a_starting_variable_is_refused(server, bentra):
    source = {
        "connector_id": CONNECTOR,
        "repository": "https://git.example.test/a/b",
        "ref": "main",
    }
    variable = {"key": "db_password", "value": "x", "secret": True}  # the field is is_secret
    with pytest.raises(ToolError, match="secret"):
        await server.call_tool("create_stack", {**NEW_STACK, **source, "variables": [variable]})
    assert bentra.calls == []
