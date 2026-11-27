"""Runs the built MCP image (never a rebuild) against test doubles. Select with `-m container`:

    MCP_IMAGE=ghcr.io/bentrallc/mcp@sha256:... MCP_PLATFORM=linux/amd64 \\
        uv run pytest -m container tests/container

MCP_IMAGE must be a digest reference. MCP_TEST_LOGS (optional) is where container logs go."""

import json
import os
import platform as host_platform
import re
import subprocess
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

import httpx2
import pytest

from ..hosted import SERVICE_TOKEN
from .fakes import AUTHKIT_HOST, BENTRA_HOST, FakeAuthKit, FakeBentra, make_tls
from .helpers import MINTED

RESOURCE = "https://mcp.bentra.test/mcp"
HARDENED = [
    "--read-only",
    "--tmpfs",
    "/tmp",
    "--cap-drop",
    "ALL",
    "--security-opt",
    "no-new-privileges",
]


def docker(*args: str, input: bytes | None = None, check=True) -> str:
    done = subprocess.run(
        ["docker", *args], input=input, capture_output=True, check=False, timeout=300
    )
    if check and done.returncode != 0:
        raise RuntimeError(f"docker {args[0]} failed: {done.stderr.decode(errors='replace')}")
    return done.stdout.decode().strip()


def _native_platform() -> str:
    machine = host_platform.machine().lower()
    return "linux/arm64" if machine in ("arm64", "aarch64") else "linux/amd64"


@pytest.fixture(scope="session")
def image() -> str:
    image = os.environ.get("MCP_IMAGE", "")
    if "@sha256:" not in image:
        pytest.fail("MCP_IMAGE must be set to the candidate image by digest (image@sha256:...)")
    return image


@pytest.fixture(scope="session")
def platform() -> str:
    return os.environ.get("MCP_PLATFORM") or _native_platform()


@pytest.fixture(scope="session")
def platform_ref(image, platform) -> str:
    """The platform's own manifest: an index digest can resolve to another platform's image
    in a local store."""
    index = json.loads(
        docker("buildx", "imagetools", "inspect", image, "--format", "{{json .Manifest}}")
    )
    arch = platform.split("/")[1]
    digests = [
        m["digest"]
        for m in index.get("manifests", [])
        if m.get("platform", {}).get("os") == "linux" and m["platform"].get("architecture") == arch
    ]
    if not digests:
        pytest.fail(f"{image} has no {platform} image")
    ref = f"{image.split('@')[0]}@{digests[0]}"
    docker("pull", "-q", ref)
    return ref


@pytest.fixture(scope="session")
def logs_dir(tmp_path_factory) -> Path:
    path = Path(os.environ.get("MCP_TEST_LOGS") or tmp_path_factory.mktemp("logs"))
    path.mkdir(parents=True, exist_ok=True)
    return path


@pytest.fixture(scope="session")
def tls(tmp_path_factory):
    return make_tls(tmp_path_factory.mktemp("tls"))


@pytest.fixture(scope="session")
def authkit(tls):
    fake = FakeAuthKit(tls=(tls[1], tls[2]))
    yield fake
    fake.close()


@pytest.fixture(scope="session")
def bentra():
    fake = FakeBentra()
    yield fake
    fake.close()


@pytest.fixture(autouse=True)
def _fresh_fakes(request):
    if "bentra" in request.fixturenames:
        request.getfixturevalue("bentra").reset()
    if "authkit" in request.fixturenames:
        request.getfixturevalue("authkit").available = True


@pytest.fixture(scope="session")
def ca_volume(platform_ref, tls):
    """The test CA in a volume: works with remote/DinD daemons, where a bind mount would name
    a path on the daemon's host instead of this runner's."""
    name = f"bentra-mcp-test-ca-{uuid.uuid4().hex[:8]}"
    docker("volume", "create", name)
    docker(
        "run",
        "-i",
        "--rm",
        "--user",
        "0",
        "--entrypoint",
        "sh",
        "-v",
        f"{name}:/certs",
        platform_ref,
        "-c",
        "cat > /certs/ca.pem && chmod 444 /certs/ca.pem",
        input=tls[0].read_bytes(),
    )
    yield name
    docker("volume", "rm", "-f", name, check=False)


@dataclass
class Container:
    name: str
    url: str
    logs_dir: Path

    def logs(self) -> str:
        done = subprocess.run(
            ["docker", "logs", self.name],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
        )
        return done.stdout.decode(errors="replace")

    def state(self) -> dict:
        return json.loads(docker("inspect", self.name, "--format", "{{json .State}}"))

    def stop(self, timeout=20) -> float:
        start = time.monotonic()
        docker("stop", "-t", str(timeout), self.name)
        return time.monotonic() - start


def http_env(authkit: FakeAuthKit, bentra: FakeBentra, **overrides: str) -> dict[str, str]:
    return {
        "BENTRA_TRANSPORT": "http",
        "BENTRA_URL": bentra.url,
        "BENTRA_MCP_SERVICE_TOKEN": SERVICE_TOKEN,
        "AUTHKIT_DOMAIN": authkit.domain,
        "MCP_RESOURCE_URL": RESOURCE,
        "MCP_ALLOWED_HOSTS": "127.0.0.1:*,localhost:*",
        "BENTRA_TIMEOUT_SECONDS": "3",
        "SSL_CERT_FILE": "/certs/ca.pem",
        **overrides,
    }


def run_args(platform: str, ca_volume: str, env: dict[str, str]) -> list[str]:
    args = [
        "--platform",
        platform,
        *HARDENED,
        "-v",
        f"{ca_volume}:/certs:ro",
        "--add-host",
        f"{AUTHKIT_HOST}:host-gateway",
        "--add-host",
        f"{BENTRA_HOST}:host-gateway",
    ]
    for key, value in env.items():
        args += ["-e", f"{key}={value}"]
    return args


def start(platform_ref, platform, ca_volume, env, logs_dir, label) -> Container:
    name = f"bentra-mcp-test-{label}-{uuid.uuid4().hex[:8]}"
    docker(
        "run",
        "-d",
        "--name",
        name,
        "-p",
        "127.0.0.1::8000",
        "--health-interval",
        "1s",
        *run_args(platform, ca_volume, env),
        platform_ref,
    )
    port = docker("port", name, "8000/tcp").splitlines()[0].rsplit(":", 1)[1]
    container = Container(name, f"http://127.0.0.1:{port}", logs_dir)
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        state = container.state()
        if state.get("Health", {}).get("Status") == "healthy":
            return container
        if state["Status"] == "exited":
            break
        time.sleep(1)
    (logs_dir / f"{label}.log").write_text(container.logs())
    docker("rm", "-f", name, check=False)
    pytest.fail(f"{label} container never became healthy; see {label}.log")


ALARMING = re.compile(r"Traceback|CRITICAL|ERROR:|Exception in ASGI")


@pytest.fixture(scope="session")
def server(platform_ref, platform, ca_volume, authkit, bentra, logs_dir):
    """The shared HTTP container. At the end of the session its log (every test's requests)
    must be free of errors and of every secret and token the tests used."""
    container = start(
        platform_ref, platform, ca_volume, http_env(authkit, bentra), logs_dir, "http"
    )
    yield container
    logs = container.logs()
    (logs_dir / "http.log").write_text(logs)
    docker("rm", "-f", container.name, check=False)
    alarming = ALARMING.search(logs)
    assert alarming is None, f"server log: {alarming.group(0)} (http.log)"
    leaked = [s for s in [SERVICE_TOKEN, *MINTED] if s in logs]
    assert not leaked and "delegated-" not in logs, "a token appears in the server log"


@pytest.fixture
def http(server):
    with httpx2.Client(base_url=server.url, timeout=30) as client:
        yield client
