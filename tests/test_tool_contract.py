"""Every registered tool, discovered from the server itself: a new tool is covered without
editing this file. Calls go through the MCP protocol layer (mcp.Client, in-process), so what is
checked is what an AI client sees: tools/list definitions and tools/call results.

Bentra is faked (httpx MockTransport): no network, nothing real is changed. Org and workspace
permissions are Bentra's to decide (its API tests cover them); what this checks is the MCP
server's side: arguments are validated before any call, every call goes to the org asked for
with that org's own token, nothing runs without a sign-in, and errors never leak internals."""

import json
import re
from contextlib import nullcontext
from dataclasses import replace

import anyio
import httpx2
import pytest
from jsonschema import Draft202012Validator
from mcp import Client

from bentra_mcp.client import BentraClient
from bentra_mcp.config import TOOLSETS, Config
from bentra_mcp.credentials import ExchangedCredentials, StaticCredentials
from bentra_mcp.server import build_server

from .hosted import HTTP_CONFIG as _HTTP_CONFIG
from .hosted import FakeHostedBentra, signed_in
from .tool_args import required_arguments, success_arguments, wrong_type

HTTP_CONFIG = replace(_HTTP_CONFIG, toolsets=tuple(t for t in TOOLSETS if t != "account"))

pytestmark = pytest.mark.anyio

TOKEN = "tok_contract_secret_value"
AUTHKIT_TOKEN = "authkit-access-token-secret"
# The account toolset acts on an account, not an organization, with its own token: its
# contract is checked in test_account_tools.py.
ORG_TOOLSETS = tuple(t for t in TOOLSETS if t != "account")
STDIO = Config(
    url="https://bentra.test", transport="stdio", org="acme", token=TOKEN, toolsets=ORG_TOOLSETS
)
API = "/orgs/acme/api/v1/"
NAME = re.compile(r"^[a-z][a-z0-9_]{2,63}$")
# Only list_organizations works across orgs; every other tool acts in one org.
ORG_FREE_TOOLS = {"list_organizations"}
LEAKS = re.compile(r"Traceback|site-packages|\.py\b|Error\(|KeyError|TypeError|AttributeError")


def _tools(config: Config) -> list:
    async def listed():
        async with Client(build_server(config)) as client:
            return (await client.list_tools()).tools

    return anyio.run(listed)


TOOLS = _tools(STDIO)
TOOLS_BY_NAME = {t.name: t for t in TOOLS}
NAMES = sorted(TOOLS_BY_NAME)


def _ok():
    return httpx2.Response(200, json={"results": [], "count": 0})


class _Route:
    """The fake Bentra behind a server built once for the module: each test points it at its
    own handler."""

    handler = None

    def __call__(self, request):
        return self.handler(request)


STDIO_ROUTE = _Route()
STDIO_SERVER = build_server(
    STDIO,
    BentraClient(STDIO, StaticCredentials(STDIO), transport=httpx2.MockTransport(STDIO_ROUTE)),
)


class Session:
    """An MCP client session for a test; a fake Bentra answers with `response` and records the
    API calls of each tools/call."""

    def __init__(self):
        self.response = _ok
        self.calls: list[httpx2.Request] = []
        STDIO_ROUTE.handler = self._handle
        self._client = Client(STDIO_SERVER)

    def _handle(self, request: httpx2.Request) -> httpx2.Response:
        self.calls.append(request)
        return self.response()

    async def __aenter__(self):
        self._mcp = await self._client.__aenter__()
        return self

    async def __aexit__(self, *exc):
        await self._client.__aexit__(*exc)

    async def call(self, name, arguments, response=_ok):
        self.response, self.calls = response, []
        result = await self._mcp.call_tool(name, arguments)
        return result, self.calls


def _text(result) -> str:
    return " ".join(getattr(block, "text", "") for block in result.content)


def test_the_server_registers_tools():
    assert len(TOOLS) > 100, "tool discovery found too few tools"
    assert len(NAMES) == len(TOOLS), "duplicate tool names"


@pytest.mark.parametrize("name", NAMES)
def test_definition(name):
    tool = TOOLS_BY_NAME[name]
    schema = tool.input_schema
    assert NAME.match(name)
    assert tool.description and len(tool.description.strip()) >= 20
    assert tool.annotations is not None
    Draft202012Validator.check_schema(schema)
    assert schema.get("type") == "object"
    properties = schema.get("properties", {})
    assert set(schema.get("required", [])) <= set(properties)
    if name in ORG_FREE_TOOLS:
        assert "org" not in properties
    else:
        assert "org" in properties and "org" not in schema.get("required", [])


@pytest.mark.parametrize("name", NAMES)
async def test_succeeds_with_valid_arguments(name):
    arguments = success_arguments(name, TOOLS_BY_NAME[name].input_schema)
    async with Session() as session:
        result, calls = await session.call(name, arguments)
    assert not result.is_error, f"{name}({arguments}) failed: {_text(result)}"
    for call in calls:
        assert call.url.path.startswith(API)
        assert call.headers["authorization"] == f"Bearer {TOKEN}"


@pytest.mark.parametrize(
    "name", [n for n in NAMES if TOOLS_BY_NAME[n].input_schema.get("required")]
)
async def test_missing_required_argument_is_rejected_before_any_call(name):
    schema = TOOLS_BY_NAME[name].input_schema
    arguments = success_arguments(name, schema)
    async with Session() as session:
        for missing in schema["required"]:
            partial = {k: v for k, v in arguments.items() if k != missing}
            result, calls = await session.call(name, partial)
            assert result.is_error, f"{name} accepted a call without {missing}"
            assert calls == []


@pytest.mark.parametrize("name", NAMES)
async def test_wrong_argument_types_are_rejected_before_any_call(name):
    schema = TOOLS_BY_NAME[name].input_schema
    arguments = success_arguments(name, schema)
    async with Session() as session:
        for argument, spec in schema.get("properties", {}).items():
            bad = {**arguments, argument: wrong_type(spec, schema)}
            result, calls = await session.call(name, bad)
            assert result.is_error, f"{name} accepted a wrong type for {argument}"
            assert calls == []


ERROR_RESPONSES = {
    "403": lambda: httpx2.Response(403, json={"error": "nope"}),
    "404": lambda: httpx2.Response(404, json={"detail": "missing"}),
    "500": lambda: httpx2.Response(500, text="<html>Server Error</html>"),
    "not json": lambda: httpx2.Response(200, text="<html>proxy page</html>"),
    "wrong shape": lambda: httpx2.Response(200, json=["unexpected", "list"]),
}


@pytest.mark.parametrize("name", NAMES)
async def test_bentra_failures_give_clean_errors(name):
    arguments = success_arguments(name, TOOLS_BY_NAME[name].input_schema)
    async with Session() as session:
        for label, response in ERROR_RESPONSES.items():
            result, calls = await session.call(name, arguments, response)
            text = _text(result)
            assert TOKEN not in text
            assert not LEAKS.search(text), f"{name} on {label} leaked: {text}"
            if calls and label in ("403", "404", "500"):
                assert result.is_error, f"{name} hid an HTTP {label}"


def _arguments_with_payload(schema, arguments, payload):
    """Each string argument that isn't a fixed choice set to `payload`. Arguments that end up in
    a URL path are pattern- or UUID-checked (schema or handler), and client.check_path refuses
    a path that would still escape: both layers are exercised here."""
    for argument, spec in schema.get("properties", {}).items():
        resolved = spec.get("anyOf", [spec])
        if any(s.get("type") == "string" and not {"enum", "const"} & set(s) for s in resolved):
            yield argument, {**arguments, argument: payload}


@pytest.mark.parametrize("name", NAMES)
async def test_arguments_cannot_change_the_endpoint(name):
    schema = TOOLS_BY_NAME[name].input_schema
    arguments = success_arguments(name, schema)
    async with Session() as session:
        _, baseline = await session.call(name, arguments)
        expected = {(c.method, c.url.path) for c in baseline}
        for payload in ("../../settings", "a/b", "%2e%2e", "x?page_size=1000", "x#frag", "..\\x"):
            for argument, attempt in _arguments_with_payload(schema, arguments, payload):
                result, calls = await session.call(name, attempt)
                if result.is_error:
                    continue
                got = {(c.method, c.url.path) for c in calls}
                assert got == expected, f"{name}: {argument}={payload!r} reached {got - expected}"
                for call in calls:
                    assert ".." not in call.url.path.split("/")


# Hosted mode: the signed-in user's AuthKit token is exchanged per org; Bentra refuses orgs the
# user isn't in (here: globex).
HOSTED_ROUTE = _Route()
HOSTED_TRANSPORT = httpx2.MockTransport(HOSTED_ROUTE)
HOSTED_CLIENT = BentraClient(
    HTTP_CONFIG,
    ExchangedCredentials(HTTP_CONFIG, transport=HOSTED_TRANSPORT),
    transport=HOSTED_TRANSPORT,
)
HOSTED_SERVER = build_server(HTTP_CONFIG, HOSTED_CLIENT)


async def _hosted_calls(name, attempts, *, signed=True):
    """tools/call for each argument set in `attempts`, signed in (or not), on one server; a
    fresh fake Bentra per call."""
    fakes = [FakeHostedBentra(orgs=[{"slug": "acme", "name": "Acme"}], refused_orgs={"globex"})]
    HOSTED_ROUTE.handler = lambda request: fakes[-1].handler(request)
    # Fresh credentials: no delegated token cached from another test.
    HOSTED_CLIENT.credentials = ExchangedCredentials(HTTP_CONFIG, transport=HOSTED_TRANSPORT)
    results = []
    context = signed_in(token=AUTHKIT_TOKEN) if signed else nullcontext()
    with context:
        async with Client(HOSTED_SERVER) as mcp:
            for arguments in attempts:
                fakes.append(FakeHostedBentra(orgs=fakes[0].orgs, refused_orgs={"globex"}))
                results.append((await mcp.call_tool(name, arguments), fakes[-1]))
    return results


async def _hosted_call(name, arguments, *, signed=True):
    return (await _hosted_calls(name, [arguments], signed=signed))[0]


@pytest.mark.parametrize("name", NAMES)
async def test_nothing_runs_without_a_sign_in(name):
    arguments = success_arguments(name, TOOLS_BY_NAME[name].input_schema)
    result, fake = await _hosted_call(name, arguments, signed=False)
    assert result.is_error
    assert fake.api_calls == [] and fake.exchanges == []


@pytest.mark.parametrize("name", NAMES)
async def test_calls_use_the_users_own_token_for_that_org(name):
    arguments = success_arguments(name, TOOLS_BY_NAME[name].input_schema)
    if name not in ORG_FREE_TOOLS:
        arguments = {**arguments, "org": "acme"}
    result, fake = await _hosted_call(name, arguments)
    assert not result.is_error, _text(result)
    for _path, body in fake.exchanges:
        assert body["subject_token"] == AUTHKIT_TOKEN  # only ever sent to the exchange
    for call in fake.api_calls:
        assert call.url.path.startswith(API)
        assert call.headers["authorization"].startswith("Bearer delegated-acme-")
        assert AUTHKIT_TOKEN not in json.dumps(dict(call.headers)) + call.content.decode(
            errors="replace"
        )


@pytest.mark.parametrize("name", sorted(set(NAMES) - ORG_FREE_TOOLS))
async def test_another_org_is_refused_before_any_api_call(name):
    arguments = {**success_arguments(name, TOOLS_BY_NAME[name].input_schema), "org": "globex"}
    result, fake = await _hosted_call(name, arguments)
    assert result.is_error
    assert fake.api_calls == []
    assert all(body.get("organization") in (None, "globex") for _, body in fake.exchanges)


@pytest.mark.parametrize("name", sorted(set(NAMES) - ORG_FREE_TOOLS))
async def test_org_argument_cannot_name_a_path(name):
    base = success_arguments(name, TOOLS_BY_NAME[name].input_schema)
    orgs = ("../globex", "acme/../globex", "ACME/x", "acme?x=1")
    results = await _hosted_calls(name, [{**base, "org": org} for org in orgs])
    for org, (result, fake) in zip(orgs, results, strict=True):
        assert result.is_error, f"{name} accepted org={org!r}"
        assert fake.api_calls == [] and fake.exchanges == []


def test_read_only_mode_registers_only_read_only_tools():
    read_only = _tools(Config(**{**STDIO.__dict__, "read_only": True}))
    assert read_only and len(read_only) < len(TOOLS)
    assert all(t.annotations.read_only_hint for t in read_only)


def test_required_arguments_cover_every_tool():
    for name in NAMES:
        required_arguments(TOOLS_BY_NAME[name].input_schema)  # raises on an unknown pattern
