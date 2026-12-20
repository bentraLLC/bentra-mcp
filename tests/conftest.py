import json
from dataclasses import dataclass, field

import httpx2
import pytest

from bentra_mcp.client import BentraClient
from bentra_mcp.config import Config
from bentra_mcp.credentials import StaticCredentials
from bentra_mcp.server import build_server

TOKEN = "tok_super_secret_value"


@pytest.fixture
def anyio_backend():
    return "asyncio"


@dataclass
class FakeBentra:
    """Records requests; replies with `status` and `body` (or raises `error`)."""

    status: int = 200
    body: object = field(default_factory=lambda: {"success": True})
    error: Exception | None = None
    headers: dict[str, str] = field(default_factory=dict)
    calls: list[httpx2.Request] = field(default_factory=list)

    def handler(self, request: httpx2.Request) -> httpx2.Response:
        self.calls.append(request)
        if self.error:
            raise self.error
        return httpx2.Response(self.status, json=self.body, headers=self.headers)

    @property
    def last(self) -> httpx2.Request:
        return self.calls[-1]

    def last_json(self) -> object:
        return json.loads(self.last.content or b"null")


@pytest.fixture
def config():
    return Config(url="https://bentra.test", transport="stdio", org="acme", token=TOKEN)


@pytest.fixture
def bentra():
    return FakeBentra()


@pytest.fixture
def client(config, bentra):
    return BentraClient(
        config, StaticCredentials(config), transport=httpx2.MockTransport(bentra.handler)
    )


@pytest.fixture
def server(config, client):
    return build_server(config, client)
