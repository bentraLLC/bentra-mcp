"""Settings from the environment. The server refuses to start without a URL, org and token."""

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass

TOOLSETS = ("workflows", "files", "variables", "requests", "runs")
_ORG_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_TRUE = {"1", "true", "yes", "on"}


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Config:
    url: str
    org: str
    token: str
    toolsets: tuple[str, ...] = TOOLSETS
    read_only: bool = False
    timeout_seconds: float = 30.0

    @property
    def api_base(self) -> str:
        return f"{self.url}/orgs/{self.org}/api/v1/"

    def __repr__(self) -> str:  # never print the token
        return (
            f"Config(url={self.url!r}, org={self.org!r}, token='***', "
            f"toolsets={self.toolsets!r}, read_only={self.read_only!r})"
        )


def _required(env: Mapping[str, str], name: str) -> str:
    value = env.get(name, "").strip()
    if not value:
        raise ConfigError(f"{name} is not set.")
    return value


def load_config(env: Mapping[str, str] | None = None) -> Config:
    env = os.environ if env is None else env
    url = _required(env, "BENTRA_URL").rstrip("/")
    if not url.startswith(("https://", "http://")):
        raise ConfigError("BENTRA_URL must start with https:// (or http:// for local dev).")
    org = _required(env, "BENTRA_ORG")
    if not _ORG_SLUG.match(org):
        raise ConfigError("BENTRA_ORG must be your organization's slug, e.g. 'acme'.")
    token = _required(env, "BENTRA_API_TOKEN")

    raw_toolsets = env.get("BENTRA_TOOLSETS", "").strip()
    if raw_toolsets and raw_toolsets != "all":
        toolsets = tuple(t.strip() for t in raw_toolsets.split(",") if t.strip())
        unknown = sorted(set(toolsets) - set(TOOLSETS))
        if unknown:
            raise ConfigError(
                f"Unknown BENTRA_TOOLSETS {unknown}; choose from {', '.join(TOOLSETS)}."
            )
    else:
        toolsets = TOOLSETS

    return Config(
        url=url,
        org=org,
        token=token,
        toolsets=toolsets,
        read_only=env.get("BENTRA_READ_ONLY", "").strip().lower() in _TRUE,
    )
