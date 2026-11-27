"""The MCP server never crosses the wires between users and organizations. Whether a user may act
in an org or workspace is Bentra's decision (its API tests cover it); here: every API call carries
the delegated token Bentra issued for that user and that org, an org Bentra refuses gets no API
call at all, and the AuthKit token is only ever sent to the token exchange."""

import pytest

from ..hosted import SERVICE_TOKEN
from .conftest import RESOURCE
from .helpers import call, token

pytestmark = pytest.mark.container


def test_an_org_the_user_is_not_in_gets_no_api_call(http, authkit, bentra):
    result = call(
        http, token(authkit, RESOURCE, sub="grant-a"), "list_workflows", {"org": "globex"}
    )
    assert result["result"]["isError"] is True
    assert bentra.api_calls() == []


@pytest.mark.parametrize("org", ["../globex", "acme/../globex", "acme?x=1", "ACME/x"])
def test_the_org_argument_cannot_name_a_path(http, authkit, bentra, org):
    result = call(http, token(authkit, RESOURCE), "list_workflows", {"org": org})
    assert result["result"]["isError"] is True
    assert bentra.calls == []


def test_two_users_interleaved_each_use_their_own_token(http, authkit, bentra):
    alice, bob = (
        token(authkit, RESOURCE, sub="grant-alice"),
        token(authkit, RESOURCE, sub="grant-bob"),
    )
    for bearer in (alice, bob, alice, bob):
        assert call(http, bearer, "list_workflows", {"org": "acme"})["result"]["isError"] is False
    tokens = [c.headers["Authorization"] for c in bentra.api_calls()]
    assert tokens == [
        "Bearer delegated-grant-alice-acme",
        "Bearer delegated-grant-bob-acme",
        "Bearer delegated-grant-alice-acme",
        "Bearer delegated-grant-bob-acme",
    ]


def test_authkit_token_goes_only_to_the_exchange(http, authkit, bentra):
    bearer = token(authkit, RESOURCE, sub="grant-c")
    assert call(http, bearer, "list_workflows", {"org": "acme"})["result"]["isError"] is False
    for c in bentra.calls:
        sent = str(c.headers) + str(c.body)
        if c.path.startswith("/api/v1/mcp/"):
            assert c.headers["Authorization"] == f"Bearer {SERVICE_TOKEN}"
        else:
            assert bearer not in sent
            assert SERVICE_TOKEN not in sent
    assert bentra.api_calls(), "the tool made no API call"
