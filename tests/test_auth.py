"""AuthKit token verification against a real JWKS endpoint (a local HTTP server), so the
PyJWKClient fetch, kid lookup and caching are exercised rather than stubbed."""

import base64
import hashlib
import hmac
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from bentra_mcp import auth
from bentra_mcp.auth import AuthKitTokenVerifier

from .hosted import GRANT_ID, HTTP_CONFIG, PRIVATE_KEY, sign

pytestmark = pytest.mark.anyio

OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _jwk(private_key, kid: str) -> dict:
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private_key.public_key()))
    return {**jwk, "kid": kid, "use": "sig", "alg": "RS256"}


class _Jwks:
    """A JWKS endpoint whose keys and availability the test controls."""

    def __init__(self):
        self.keys = [_jwk(PRIVATE_KEY, "k1")]
        self.up = True
        self.fetches = 0
        jwks = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                jwks.fetches += 1
                if not jwks.up:
                    self.send_response(503)
                    self.end_headers()
                    return
                body = json.dumps({"keys": jwks.keys}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/oauth2/jwks"


@pytest.fixture
def jwks():
    server = _Jwks()
    yield server
    server.server.shutdown()


@pytest.fixture
def verifier(jwks):
    v = AuthKitTokenVerifier(HTTP_CONFIG)
    v._jwks_url = jwks.url
    return v


def _signed(private_key=PRIVATE_KEY, kid="k1", **claims) -> str:
    token = sign(private_key=private_key, **claims)
    header = jwt.get_unverified_header(token)
    payload = jwt.decode(token, options={"verify_signature": False})
    return jwt.encode(payload, private_key, "RS256", headers={**header, "kid": kid})


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _forged(alg: str, key: bytes = b"") -> str:
    header = _b64(json.dumps({"alg": alg, "typ": "JWT", "kid": "k1"}).encode())
    payload = jwt.decode(sign(), options={"verify_signature": False})
    body = _b64(json.dumps(payload).encode())
    signing_input = f"{header}.{body}".encode()
    signature = _b64(hmac.new(key, signing_input, hashlib.sha256).digest()) if key else ""
    return f"{header}.{body}.{signature}"


async def test_a_valid_token_verifies(verifier):
    access = await verifier.verify_token(_signed())
    assert access is not None and access.subject == GRANT_ID


async def test_a_token_signed_with_another_key_is_refused(verifier):
    assert await verifier.verify_token(_signed(private_key=OTHER_KEY)) is None


async def test_unsigned_and_hmac_tokens_are_refused(verifier):
    public_pem = PRIVATE_KEY.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    assert await verifier.verify_token(_forged("none")) is None
    assert await verifier.verify_token(_forged("HS256", public_pem)) is None


async def test_an_unknown_kid_is_refused(verifier):
    assert await verifier.verify_token(_signed(kid="nope")) is None


@pytest.mark.parametrize("claim", ["exp", "aud", "iss", "sub"])
async def test_a_missing_required_claim_is_refused(verifier, claim):
    assert await verifier.verify_token(_signed(**{claim: None})) is None


async def test_a_token_not_yet_valid_is_refused(verifier):
    future = int(time.time()) + 600
    assert await verifier.verify_token(_signed(nbf=future)) is None
    assert await verifier.verify_token(_signed(iat=future)) is None


async def test_jwks_unreachable_fails_closed(verifier, jwks):
    jwks.up = False
    assert await verifier.verify_token(_signed()) is None


async def test_a_key_removed_from_the_jwks_stops_verifying(verifier, jwks, monkeypatch):
    monkeypatch.setattr(auth, "JWKS_CACHE_SECONDS", 0.2)
    assert await verifier.verify_token(_signed()) is not None
    jwks.keys = [_jwk(OTHER_KEY, "k2")]
    time.sleep(0.3)
    assert await verifier.verify_token(_signed()) is None
    assert await verifier.verify_token(_signed(private_key=OTHER_KEY, kid="k2")) is not None


async def test_the_jwks_fetch_has_a_short_timeout(verifier):
    assert verifier._jwks.timeout == auth.JWKS_TIMEOUT_SECONDS <= 10
