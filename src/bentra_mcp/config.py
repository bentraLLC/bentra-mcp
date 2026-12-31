"""Settings from the environment.

Two transports:
- stdio (default): launched locally by an AI client with a personal API token for one org,
  an account API token for one account (the `account` toolset), or both.
- http: the hosted server. Users sign in through WorkOS AuthKit (OAuth); the server exchanges
  their access token with Bentra for short-lived per-org API tokens.
"""

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

TOOLSETS = (
    "org",
    "workflows",
    "access",
    "files",
    "variables",
    "requests",
    "runs",
    "datasets",
    "admin",
    "audit",
    "modules",
    "stacks",
    "account",
)
ORG_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]*$")
ACCOUNT_ID = re.compile(r"^[a-z0-9]{6,32}$")
_TRUE = {"1", "true", "yes", "on"}


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Config:
    url: str
    transport: Literal["stdio", "http"] = "stdio"
    # stdio
    org: str | None = None
    token: str = ""
    account: str | None = None
    account_token: str = ""
    # http
    service_token: str = ""
    authkit_domain: str = ""
    resource_url: str = ""
    host: str = "0.0.0.0"  # noqa: S104 - container listens on all interfaces
    port: int = 8000
    allowed_hosts: tuple[str, ...] = ()
    rate_per_minute: int = 60
    rate_burst: int = 20
    # both
    toolsets: tuple[str, ...] = TOOLSETS
    read_only: bool = False
    timeout_seconds: float = 30.0

    def api_base(self, org: str) -> str:
        return f"{self.url}/orgs/{org}/api/v1/"

    def account_api_base(self, account: str) -> str:
        return f"{self.url}/api/v1/accounts/{account}/"

    @property
    def exchange_base(self) -> str:
        return f"{self.url}/api/v1/mcp/"

    def __repr__(self) -> str:  # never print credentials
        return (
            f"Config(url={self.url!r}, transport={self.transport!r}, org={self.org!r}, "
            f"account={self.account!r}, token='***', account_token='***', "
            f"service_token='***', toolsets={self.toolsets!r}, "
            f"read_only={self.read_only!r})"
        )


def _required(env: Mapping[str, str], name: str) -> str:
    value = env.get(name, "").strip()
    if not value:
        raise ConfigError(f"{name} is not set.")
    return value


def _url(env: Mapping[str, str], name: str) -> str:
    url = _required(env, name).rstrip("/")
    if not url.startswith(("https://", "http://")):
        raise ConfigError(f"{name} must start with https:// (or http:// for local dev).")
    return url


def _int(env: Mapping[str, str], name: str, default: int) -> int:
    raw = env.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a whole number.") from exc
    if value <= 0:
        raise ConfigError(f"{name} must be positive.")
    return value


def _toolsets(env: Mapping[str, str]) -> tuple[str, ...]:
    raw = env.get("BENTRA_TOOLSETS", "").strip()
    if not raw or raw == "all":
        return TOOLSETS
    toolsets = tuple(t.strip() for t in raw.split(",") if t.strip())
    unknown = sorted(set(toolsets) - set(TOOLSETS))
    if unknown:
        raise ConfigError(f"Unknown BENTRA_TOOLSETS {unknown}; choose from {', '.join(TOOLSETS)}.")
    return toolsets


def _stdio_credentials(env: Mapping[str, str]) -> dict[str, str | None]:
    """An organization and its API token, an account and its account token, or both. With
    neither named, the organization pair is the one asked for."""
    account = env.get("BENTRA_ACCOUNT", "").strip().lower()
    credentials: dict[str, str | None] = {}
    if account:
        if not ACCOUNT_ID.match(account):
            raise ConfigError(
                "BENTRA_ACCOUNT must be your account's ID (the id in the account console's URL)."
            )
        credentials.update(account=account, account_token=_required(env, "BENTRA_ACCOUNT_TOKEN"))
    if not account or env.get("BENTRA_ORG", "").strip():
        org = _required(env, "BENTRA_ORG")
        if not ORG_SLUG.match(org):
            raise ConfigError(
                "BENTRA_ORG must be your organization's ID (Settings -> Organization -> URL ID)."
            )
        credentials.update(org=org, token=_required(env, "BENTRA_API_TOKEN"))
    return credentials


def load_config(env: Mapping[str, str] | None = None) -> Config:
    env = os.environ if env is None else env
    transport = env.get("BENTRA_TRANSPORT", "stdio").strip() or "stdio"
    common = {
        "url": _url(env, "BENTRA_URL"),
        "toolsets": _toolsets(env),
        "read_only": env.get("BENTRA_READ_ONLY", "").strip().lower() in _TRUE,
        # How long a call to Bentra (API or token exchange) may take before the tool fails.
        "timeout_seconds": float(_int(env, "BENTRA_TIMEOUT_SECONDS", 30)),
    }

    if transport == "stdio":
        return Config(transport="stdio", **_stdio_credentials(env), **common)

    if transport == "http":
        domain = _required(env, "AUTHKIT_DOMAIN")
        if "/" in domain:
            raise ConfigError("AUTHKIT_DOMAIN is a host name, e.g. 'auth.bentralabs.com'.")
        hosts = env.get("MCP_ALLOWED_HOSTS", "").strip()
        return Config(
            transport="http",
            service_token=_required(env, "BENTRA_MCP_SERVICE_TOKEN"),
            authkit_domain=domain,
            resource_url=_url(env, "MCP_RESOURCE_URL"),
            host=env.get("HOST", "0.0.0.0").strip() or "0.0.0.0",  # noqa: S104
            port=_int(env, "PORT", 8000),
            allowed_hosts=tuple(h.strip() for h in hosts.split(",") if h.strip()),
            rate_per_minute=_int(env, "MCP_RATE_PER_MINUTE", 60),
            rate_burst=_int(env, "MCP_RATE_BURST", 20),
            **common,
        )

    raise ConfigError("BENTRA_TRANSPORT must be 'stdio' or 'http'.")
