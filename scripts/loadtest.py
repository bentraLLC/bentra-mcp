"""Load test the hosted (http) server over a real socket.

Bentra is mocked with configurable latency and AuthKit tokens are signed locally, so this measures
the MCP server itself: token verification, exchange caching, rate limiting and HTTP handling.

    uv run python scripts/loadtest.py --users 50 --calls 20 --bentra-latency-ms 50
"""

import argparse
import asyncio
import socket
import statistics
import sys
import time
from pathlib import Path
from unittest.mock import patch

import httpx2
import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bentra_mcp.auth import AuthKitTokenVerifier  # noqa: E402
from bentra_mcp.client import BentraClient  # noqa: E402
from bentra_mcp.credentials import ExchangedCredentials  # noqa: E402
from bentra_mcp.server import build_server, http_app  # noqa: E402
from tests.hosted import HTTP_CONFIG, FakeHostedBentra, FakeJwks, sign  # noqa: E402

CALL = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "tools/call",
    "params": {"name": "list_workflows", "arguments": {}},
}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def run(args) -> int:
    fake = FakeHostedBentra()

    async def slow(request):
        await asyncio.sleep(args.bentra_latency_ms / 1000)
        return fake.handler(request)

    port = free_port()
    config = HTTP_CONFIG.__class__(
        **{
            **HTTP_CONFIG.__dict__,
            "port": port,
            "allowed_hosts": (f"127.0.0.1:{port}",),
            "rate_per_minute": args.rate_per_minute,
            "rate_burst": args.rate_burst,
        }
    )
    transport = httpx2.MockTransport(slow)
    from bentra_mcp.auth import RateLimiter

    client = BentraClient(
        config,
        ExchangedCredentials(config, transport=transport),
        transport=transport,
        limiter=RateLimiter(config.rate_per_minute, config.rate_burst),
    )
    app = http_app(config, build_server(config, client))
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    serving = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.05)

    tokens = [sign(sub=f"user_{i}", sid=f"consent_{i}") for i in range(args.users)]
    latencies: list[float] = []
    outcomes = {"ok": 0, "rate_limited": 0, "error": 0}
    headers = {
        "accept": "application/json, text/event-stream",
        "content-type": "application/json",
        "mcp-protocol-version": "2025-06-18",
    }

    async def user(http: httpx2.AsyncClient, token: str) -> None:
        for _ in range(args.calls):
            start = time.perf_counter()
            response = await http.post(
                "/mcp", json=CALL, headers={**headers, "authorization": f"Bearer {token}"}
            )
            latencies.append((time.perf_counter() - start) * 1000)
            result = response.json().get("result", {}) if response.status_code == 200 else {}
            text = str(result.get("content", ""))
            if response.status_code == 200 and not result.get("isError"):
                outcomes["ok"] += 1
            elif "Too many requests" in text:
                outcomes["rate_limited"] += 1
            else:
                outcomes["error"] += 1

    started = time.perf_counter()
    limits = httpx2.Limits(max_connections=args.users)
    async with httpx2.AsyncClient(
        base_url=f"http://127.0.0.1:{port}", limits=limits, timeout=30
    ) as http:
        await asyncio.gather(*(user(http, t) for t in tokens))
    elapsed = time.perf_counter() - started

    server.should_exit = True
    await serving

    total = len(latencies)
    q = statistics.quantiles(latencies, n=100)
    print(f"users={args.users} calls/user={args.calls} bentra_latency={args.bentra_latency_ms}ms")
    print(f"requests={total} in {elapsed:.1f}s -> {total / elapsed:.0f} req/s")
    print(f"latency ms: p50={q[49]:.1f} p95={q[94]:.1f} p99={q[98]:.1f} max={max(latencies):.1f}")
    print(f"outcomes: {outcomes}")
    exchanges = sum(1 for path, _ in fake.exchanges if path.endswith("token/"))
    print(f"token exchanges={exchanges} (expected ~1 per user thanks to caching)")
    return 0 if outcomes["error"] == 0 else 1


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--users", type=int, default=50)
    parser.add_argument("--calls", type=int, default=20)
    parser.add_argument("--bentra-latency-ms", type=float, default=50)
    parser.add_argument("--rate-per-minute", type=int, default=60)
    parser.add_argument("--rate-burst", type=int, default=20)
    args = parser.parse_args()
    with patch.object(AuthKitTokenVerifier, "_jwks", FakeJwks()):
        sys.exit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
