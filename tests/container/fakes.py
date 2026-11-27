"""Test doubles the MCP container talks to, served from the pytest process: a fake WorkOS
AuthKit (only its JWKS, over TLS with a throwaway CA) and a fake Bentra (the MCP token exchange
and the org API). Nothing here reaches a real service."""

import datetime
import json
import ssl
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import jwt
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from ..hosted import PRIVATE_KEY, SERVICE_TOKEN

KID = "release-test-key"
AUTHKIT_HOST = "authkit.test"
BENTRA_HOST = "bentra.test"


def _cert(subject: str, issuer_key, issuer_name, public_key, *, ca: bool, sans=()):
    now = datetime.datetime.now(datetime.UTC)
    builder = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, subject)]))
        .issuer_name(issuer_name)
        .public_key(public_key)
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(hours=2))
        .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
    )
    if sans:
        builder = builder.add_extension(
            x509.SubjectAlternativeName([x509.DNSName(s) for s in sans]), critical=False
        )
    return builder.sign(issuer_key, hashes.SHA256())


def make_tls(directory: Path) -> tuple[Path, Path, Path]:
    """A CA and a server certificate for AUTHKIT_HOST. Returns (ca.pem, cert.pem, key.pem)."""
    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "bentra-mcp release test CA")])
    ca = _cert("bentra-mcp release test CA", ca_key, ca_name, ca_key.public_key(), ca=True)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    cert = _cert(AUTHKIT_HOST, ca_key, ca_name, key.public_key(), ca=False, sans=[AUTHKIT_HOST])
    paths = directory / "ca.pem", directory / "cert.pem", directory / "key.pem"
    paths[0].write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    paths[1].write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    paths[2].write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return paths


def jwks(public_key) -> dict:
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(public_key))
    return {"keys": [{**jwk, "kid": KID, "use": "sig", "alg": "RS256"}]}


class _Server:
    def __init__(self, handler_class, tls: tuple[Path, Path] | None = None):
        self.httpd = ThreadingHTTPServer(("0.0.0.0", 0), handler_class)  # noqa: S104
        self.httpd.owner = self
        if tls:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(*tls)
            self.httpd.socket = context.wrap_socket(self.httpd.socket, server_side=True)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # keep pytest output clean
        pass

    def _json(self, status: int, body) -> None:
        payload = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


@dataclass
class FakeAuthKit:
    """Serves /oauth2/jwks. `available = False` answers 503 (an AuthKit outage)."""

    tls: tuple[Path, Path]
    keys: dict = field(default_factory=lambda: jwks(PRIVATE_KEY.public_key()))
    available: bool = True
    requests: int = 0

    def __post_init__(self):
        fake = self

        class Handler(_Handler):
            def do_GET(self):
                fake.requests += 1
                if self.path != "/oauth2/jwks" or not fake.available:
                    return self._json(503 if not fake.available else 404, {"error": "no"})
                return self._json(200, fake.keys)

        self.server = _Server(Handler, tls=self.tls)
        self.port = self.server.port

    @property
    def domain(self) -> str:
        return f"{AUTHKIT_HOST}:{self.port}"

    def close(self):
        self.server.close()


@dataclass
class Call:
    method: str
    path: str
    headers: dict
    body: dict | None


@dataclass
class FakeBentra:
    """The MCP token exchange (service token required) and the org API. Members of `orgs` get
    a delegated token per (subject, org); any other org is refused with 403, as Bentra does
    for a user who isn't a member."""

    orgs: list = field(default_factory=lambda: [{"slug": "acme", "name": "Acme", "plan": "team"}])
    delay_seconds: float = 0.0
    calls: list[Call] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def __post_init__(self):
        fake = self

        class Handler(_Handler):
            def _record(self) -> Call:
                length = int(self.headers.get("content-length") or 0)
                raw = self.rfile.read(length) if length else b""
                body = json.loads(raw) if raw else None
                call = Call(self.command, self.path, dict(self.headers), body)
                with fake.lock:
                    fake.calls.append(call)
                return call

            def do_POST(self):
                call = self._record()
                if not call.path.startswith("/api/v1/mcp/"):
                    return self._api(call)
                if call.headers.get("Authorization") != f"Bearer {SERVICE_TOKEN}":
                    return self._json(401, {"error": "bad service token"})
                if call.path == "/api/v1/mcp/organizations/":
                    return self._json(200, {"organizations": fake.orgs})
                org = (call.body or {}).get("organization")
                if org not in {o["slug"] for o in fake.orgs}:
                    return self._json(403, {"error": "not a member"})
                subject = jwt.decode(
                    call.body["subject_token"], options={"verify_signature": False}
                )
                token = f"delegated-{subject['sub']}-{org}"
                return self._json(200, {"token": token, "expires_at": "2099-01-01T00:00:00+00:00"})

            def do_GET(self):
                self._api(self._record())

            def _api(self, call: Call):
                if fake.delay_seconds:
                    time.sleep(fake.delay_seconds)
                if not call.path.startswith("/orgs/"):
                    return self._json(404, {"detail": "not found"})
                return self._json(200, {"results": [], "count": 0, "path": call.path})

        self.server = _Server(Handler)
        self.port = self.server.port

    @property
    def url(self) -> str:
        return f"http://{BENTRA_HOST}:{self.port}"

    def api_calls(self) -> list[Call]:
        return [c for c in self.calls if c.path.startswith("/orgs/")]

    def reset(self):
        with self.lock:
            self.calls.clear()
        self.delay_seconds = 0.0

    def close(self):
        self.server.close()
