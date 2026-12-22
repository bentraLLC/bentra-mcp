# Contributing

Thanks for helping improve the Bentra MCP server. Bug reports, feature requests, docs fixes and
pull requests are all welcome.

## Before you start

- **Bugs and feature requests**: open an issue first, using the forms. For a security problem,
  follow [SECURITY.md](SECURITY.md) instead.
- **New tools**: every tool wraps a documented endpoint of Bentra's public API, one tool per
  task, with no logic Bentra does not have. If the endpoint you need does not exist, open a
  feature request: the API comes first, then the tool.
- **Small fixes** (typos, docs, an obvious bug with a test): go straight to a pull request.

## Development setup

Requires [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run pytest                                   # unit tests and the tool contract suite (Bentra is mocked)
uv run ruff check . && uv run ruff format --check .
npx @modelcontextprotocol/inspector uv run bentra-mcp   # try it interactively
```

`uv run pytest -m integration` runs against a real Bentra (`BENTRA_URL`, `BENTRA_ORG`,
`BENTRA_API_TOKEN` set). The container suite and releases are described in
[docs/RELEASING.md](docs/RELEASING.md).

`scripts/run-local.sh` runs the HTTP server from your checkout on `http://localhost:8001/mcp`
against a Bentra on `http://localhost:8000`, with AuthKit sign-in like the hosted server. Put
`BENTRA_MCP_SERVICE_TOKEN` and `AUTHKIT_DOMAIN` in a `.env` at the repository root (gitignored).

## Pull requests

- One change per pull request, with tests. A new tool needs a contract test entry
  (`tests/test_tool_contract.py` discovers every registered tool), the right read-only or
  destructive annotation, and a line in the README's toolset list.
- The pull request title follows [Conventional Commits](https://www.conventionalcommits.org)
  (`feat(tools): ...`, `fix(auth): ...`, `docs: ...`; a check enforces it). Pull requests are
  squash-merged, so the title becomes the commit, and it decides the next version: `feat` minor,
  `fix`/`perf` patch, `!` major. Release notes are generated from these titles.

## Developer Certificate of Origin

Every commit must be signed off, certifying the
[Developer Certificate of Origin](https://developercertificate.org): that you wrote the change
or otherwise have the right to submit it under this project's license. Add the sign-off with
`git commit -s`, which appends:

```
Signed-off-by: Your Name <you@example.com>
```

The name and email must match the commit author. CI checks every commit of a pull request.
To sign off commits you already made: `git rebase --signoff main`, then force-push.

Contributions are accepted under the [Apache License 2.0](LICENSE), the same license as the
project. There is no separate contributor license agreement.

## Code of conduct

This project follows the [Contributor Covenant](CODE_OF_CONDUCT.md). Report unacceptable
behaviour to contact@bentralabs.com.
