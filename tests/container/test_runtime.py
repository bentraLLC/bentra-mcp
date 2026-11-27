"""The image itself: configuration, privileges, health, logs and shutdown."""

import json
import re
import subprocess

import pytest

from bentra_mcp.server import VERSION

from .conftest import docker, http_env, start

pytestmark = pytest.mark.container


def test_image_configuration(platform_ref, platform):
    config = json.loads(docker("image", "inspect", platform_ref, "--format", "{{json .Config}}"))
    arch = docker("image", "inspect", platform_ref, "--format", "{{.Architecture}}")
    assert arch == platform.split("/")[1]
    assert config["User"] == "1000"
    assert list(config["ExposedPorts"]) == ["8000/tcp"]
    assert config["Entrypoint"] == ["bentra-mcp"]
    assert config["Healthcheck"]["Test"]
    assert "BENTRA_TRANSPORT=http" in config["Env"]


def test_runs_unprivileged(server):
    assert docker("exec", server.name, "id", "-u") == "1000"
    status = docker("exec", server.name, "cat", "/proc/1/status")
    effective = re.search(r"^CapEff:\s*([0-9a-f]+)$", status, re.M).group(1)
    assert int(effective, 16) == 0
    assert docker("exec", server.name, "sh", "-c", "touch /app/x 2>&1 || echo refused").endswith(
        "refused"
    )


def test_healthz_reports_the_version(http, server):
    response = http.get("/healthz")
    assert response.json() == {"status": "ok", "version": VERSION}
    assert server.state()["Health"]["Status"] == "healthy"


def test_sigterm_stops_it_promptly(platform_ref, platform, ca_volume, authkit, bentra, logs_dir):
    container = start(
        platform_ref, platform, ca_volume, http_env(authkit, bentra), logs_dir, "stop"
    )
    try:
        elapsed = container.stop(timeout=20)
        state = container.state()
        assert state["ExitCode"] != 137 and elapsed < 15, (
            f"exit {state['ExitCode']} in {elapsed:.1f}s"
        )
    finally:
        docker("rm", "-f", container.name, check=False)


def test_a_bad_configuration_exits_with_a_clear_message(platform_ref, platform):
    run = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--platform",
            platform,
            "-e",
            "BENTRA_TRANSPORT=http",
            platform_ref,
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert run.returncode == 2
    assert "BENTRA_URL is not set" in run.stderr
    assert "Traceback" not in run.stderr
