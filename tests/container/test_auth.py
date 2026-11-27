"""WorkOS AuthKit sign-in, checked against the running container: only RS256 tokens AuthKit
signed for this resource are accepted; everything else gets 401 and a WWW-Authenticate that
points at the Protected Resource Metadata. The fake AuthKit serves the JWKS (tests/hosted.py's
key) over TLS; nothing reaches WorkOS."""

import base64
import hashlib
import hmac
import json
import time

import httpx2
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from ..hosted import PRIVATE_KEY
from .conftest import RESOURCE, http_env, start
from .helpers import MINTED, post, rpc, token

pytestmark = pytest.mark.container
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
LIST = rpc("tools/list")


def _refused(response):
    assert response.status_code == 401, response.text[:200]
    challenge = response.headers["www-authenticate"]
    assert challenge.startswith("Bearer ")
    metadata = "https://mcp.bentra.test/.well-known/oauth-protected-resource/mcp"
    assert f'resource_metadata="{metadata}"' in challenge


def test_a_valid_token_is_accepted(http, authkit):
    assert post(http, LIST, token(authkit, RESOURCE)).status_code == 200


def test_no_bearer_token(http):
    _refused(post(http, LIST, None))


@pytest.mark.parametrize(
    "header", ["Bearer", "Bearer not-a-jwt", "Bearer a.b.c", "Basic dXNlcjpwYXNz"]
)
def test_malformed_authorization(http, header):
    response = http.post(
        "/mcp",
        json=LIST,
        headers={
            "authorization": header,
            "accept": "application/json, text/event-stream",
            "mcp-protocol-version": "2025-11-25",
        },
    )
    _refused(response)


def _now():
    return int(time.time())


@pytest.mark.parametrize(
    "claims",
    [
        {"exp": _now() - 120},  # expired (past the 30 s leeway)
        {"nbf": _now() + 600},  # not valid yet
        {"iss": "https://evil.authkit.example"},
        {"iss": "https://auth.bentra.test"},  # another AuthKit environment
        {"aud": "https://other-mcp.example/mcp"},
        {"aud": "https://mcp.bentra.test/other"},
        {"sub": None},
        {"exp": None},
        {"aud": None},
        {"iss": None},
    ],
    ids=[
        "expired",
        "not-yet-valid",
        "other-issuer",
        "other-authkit",
        "other-audience",
        "other-path",
        "no-sub",
        "no-exp",
        "no-aud",
        "no-iss",
    ],
)
def test_tokens_with_bad_claims_are_refused(http, authkit, claims):
    _refused(post(http, LIST, token(authkit, RESOURCE, **claims)))


def test_a_token_signed_with_another_key_is_refused(http, authkit):
    claims = {
        "iss": f"https://{authkit.domain}",
        "aud": RESOURCE,
        "sub": "grant-x",
        "exp": _now() + 300,
    }
    forged = jwt.encode(claims, OTHER_KEY, "RS256", headers={"kid": "release-test-key"})
    MINTED.add(forged)
    _refused(post(http, LIST, forged))


def test_an_unknown_kid_is_refused(http, authkit):
    _refused(post(http, LIST, token(authkit, RESOURCE, headers={"kid": "rotated-away"})))


def test_alg_none_is_refused(http, authkit):
    claims = {
        "iss": f"https://{authkit.domain}",
        "aud": RESOURCE,
        "sub": "grant-x",
        "exp": _now() + 300,
    }
    unsigned = jwt.encode(claims, None, "none", headers={"kid": "release-test-key"})
    _refused(post(http, LIST, unsigned))


def test_hs256_with_the_public_key_as_secret_is_refused(http, authkit):
    """The classic algorithm-confusion forgery: HMAC keyed with the RSA public key."""
    public_pem = PRIVATE_KEY.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    claims = {
        "iss": f"https://{authkit.domain}",
        "aud": RESOURCE,
        "sub": "grant-x",
        "exp": _now() + 300,
    }

    def b64(data: bytes) -> str:
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode()

    head = b64(json.dumps({"alg": "HS256", "typ": "JWT", "kid": "release-test-key"}).encode())
    body = b64(json.dumps(claims).encode())
    signature = hmac.new(public_pem, f"{head}.{body}".encode(), hashlib.sha256).digest()
    forged = f"{head}.{body}.{b64(signature)}"
    _refused(post(http, LIST, forged))


def test_protected_resource_metadata(http, authkit):
    response = http.get("/.well-known/oauth-protected-resource/mcp")
    assert response.status_code == 200
    meta = response.json()
    assert meta["resource"] == RESOURCE
    assert [s.rstrip("/") for s in meta["authorization_servers"]] == [f"https://{authkit.domain}"]


def test_an_unknown_host_is_refused_even_when_signed_in(server, authkit):
    """DNS-rebinding protection: only the configured host names are served."""
    with httpx2.Client(base_url=server.url, headers={"host": "evil.example"}) as http:
        response = post(http, LIST, token(authkit, RESOURCE))
    assert response.status_code in (400, 421), response.text


def test_authkit_down_fails_closed(platform_ref, platform, ca_volume, authkit, bentra, logs_dir):
    """A fresh container (nothing cached) while AuthKit's JWKS is unavailable: a correctly
    signed token is still refused."""
    authkit.available = False
    container = start(
        platform_ref, platform, ca_volume, http_env(authkit, bentra), logs_dir, "jwks-down"
    )
    try:
        with httpx2.Client(base_url=container.url, timeout=30) as http:
            _refused(post(http, LIST, token(authkit, RESOURCE)))
            authkit.available = True
            assert post(http, LIST, token(authkit, RESOURCE)).status_code == 200
    finally:
        (logs_dir / "jwks-down.log").write_text(container.logs())
        container.stop(timeout=5)
        from .conftest import docker

        docker("rm", "-f", container.name, check=False)
