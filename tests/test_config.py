import pytest

from bentra_mcp.config import TOOLSETS, ConfigError, load_config

BASE = {"BENTRA_URL": "https://bentra.test/", "BENTRA_ORG": "acme", "BENTRA_API_TOKEN": "t0k"}
HTTP = {
    "BENTRA_TRANSPORT": "http",
    "BENTRA_URL": "https://bentra.test",
    "BENTRA_MCP_SERVICE_TOKEN": "svc",
    "AUTHKIT_DOMAIN": "auth.bentra.test",
    "MCP_RESOURCE_URL": "https://mcp.bentra.test/mcp",
}


def test_loads_stdio_settings():
    config = load_config(BASE)
    assert config.transport == "stdio"
    assert config.url == "https://bentra.test"
    assert config.api_base("acme") == "https://bentra.test/orgs/acme/api/v1/"
    assert config.toolsets == TOOLSETS
    assert config.read_only is False


@pytest.mark.parametrize("missing", ["BENTRA_URL", "BENTRA_ORG", "BENTRA_API_TOKEN"])
def test_stdio_missing_required_setting_fails(missing):
    env = {k: v for k, v in BASE.items() if k != missing}
    with pytest.raises(ConfigError, match=missing):
        load_config(env)


def test_rejects_non_http_url():
    with pytest.raises(ConfigError, match="https://"):
        load_config({**BASE, "BENTRA_URL": "ftp://bentra.test"})


def test_rejects_bad_org_id():
    with pytest.raises(ConfigError, match="organization's ID"):
        load_config({**BASE, "BENTRA_ORG": "Acme Corp"})


def test_toolsets_and_read_only():
    config = load_config({**BASE, "BENTRA_TOOLSETS": "files, runs", "BENTRA_READ_ONLY": "true"})
    assert config.toolsets == ("files", "runs")
    assert config.read_only is True


def test_unknown_toolset_fails():
    with pytest.raises(ConfigError, match="deploys"):
        load_config({**BASE, "BENTRA_TOOLSETS": "files,deploys"})


def test_repr_hides_secrets():
    assert "t0k" not in repr(load_config(BASE))
    assert "svc" not in repr(load_config(HTTP))


def test_loads_http_settings():
    config = load_config({**HTTP, "PORT": "9000", "MCP_ALLOWED_HOSTS": "mcp.bentra.test, x"})
    assert config.transport == "http"
    assert config.org is None
    assert config.port == 9000
    assert config.allowed_hosts == ("mcp.bentra.test", "x")
    assert config.exchange_base == "https://bentra.test/api/v1/mcp/"


@pytest.mark.parametrize(
    "missing", ["BENTRA_MCP_SERVICE_TOKEN", "AUTHKIT_DOMAIN", "MCP_RESOURCE_URL"]
)
def test_http_missing_required_setting_fails(missing):
    env = {k: v for k, v in HTTP.items() if k != missing}
    with pytest.raises(ConfigError, match=missing):
        load_config(env)


def test_http_does_not_need_org_or_token():
    load_config(HTTP)


def test_unknown_transport():
    with pytest.raises(ConfigError, match="BENTRA_TRANSPORT"):
        load_config({**BASE, "BENTRA_TRANSPORT": "sse"})


def test_bad_port():
    with pytest.raises(ConfigError, match="PORT"):
        load_config({**HTTP, "PORT": "eighty"})


def test_upstream_timeout_defaults_to_30_seconds():
    assert load_config(BASE).timeout_seconds == 30.0


def test_upstream_timeout_is_configurable():
    assert load_config({**BASE, "BENTRA_TIMEOUT_SECONDS": "5"}).timeout_seconds == 5.0
    assert load_config({**HTTP, "BENTRA_TIMEOUT_SECONDS": "2"}).timeout_seconds == 2.0


@pytest.mark.parametrize("value", ["0", "-1", "soon"])
def test_upstream_timeout_must_be_positive(value):
    with pytest.raises(ConfigError, match="BENTRA_TIMEOUT_SECONDS"):
        load_config({**BASE, "BENTRA_TIMEOUT_SECONDS": value})
