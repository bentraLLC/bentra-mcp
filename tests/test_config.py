import pytest

from bentra_mcp.config import TOOLSETS, ConfigError, load_config

BASE = {"BENTRA_URL": "https://bentra.test/", "BENTRA_ORG": "acme", "BENTRA_API_TOKEN": "t0k"}


def test_loads_required_settings():
    config = load_config(BASE)
    assert config.url == "https://bentra.test"
    assert config.api_base == "https://bentra.test/orgs/acme/api/v1/"
    assert config.toolsets == TOOLSETS
    assert config.read_only is False


@pytest.mark.parametrize("missing", ["BENTRA_URL", "BENTRA_ORG", "BENTRA_API_TOKEN"])
def test_missing_required_setting_fails(missing):
    env = {k: v for k, v in BASE.items() if k != missing}
    with pytest.raises(ConfigError, match=missing):
        load_config(env)


def test_rejects_non_http_url():
    with pytest.raises(ConfigError, match="https://"):
        load_config({**BASE, "BENTRA_URL": "ftp://bentra.test"})


def test_rejects_bad_org_slug():
    with pytest.raises(ConfigError, match="slug"):
        load_config({**BASE, "BENTRA_ORG": "Acme Corp"})


def test_toolsets_and_read_only():
    config = load_config({**BASE, "BENTRA_TOOLSETS": "files, runs", "BENTRA_READ_ONLY": "true"})
    assert config.toolsets == ("files", "runs")
    assert config.read_only is True


def test_unknown_toolset_fails():
    with pytest.raises(ConfigError, match="deploys"):
        load_config({**BASE, "BENTRA_TOOLSETS": "files,deploys"})


def test_repr_hides_token():
    assert "t0k" not in repr(load_config(BASE))
