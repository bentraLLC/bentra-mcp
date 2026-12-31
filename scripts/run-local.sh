#!/usr/bin/env bash
# Run the MCP server from this checkout over HTTP, against a local Bentra, for development.
#
#   scripts/run-local.sh            # http://localhost:8001/mcp -> Bentra on http://localhost:8000
#
# Reads BENTRA_MCP_SERVICE_TOKEN and AUTHKIT_DOMAIN from .env at the repository root
# (gitignored). Any variable set in the environment wins over .env and the defaults below:
# BENTRA_URL, PORT, HOST, MCP_RESOURCE_URL, BENTRA_TOOLSETS.
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo"

if [[ -f .env ]]; then
  while IFS='=' read -r key value; do
    [[ -z "$key" || "$key" == \#* ]] && continue
    [[ -z "${!key:-}" ]] && export "$key=$value"
  done < .env
fi

: "${BENTRA_MCP_SERVICE_TOKEN:?set it in $repo/.env}"
: "${AUTHKIT_DOMAIN:?set it in $repo/.env}"

export BENTRA_TRANSPORT=http
export BENTRA_URL="${BENTRA_URL:-http://localhost:8000}"
export HOST="${HOST:-127.0.0.1}"
export PORT="${PORT:-8001}"
export MCP_RESOURCE_URL="${MCP_RESOURCE_URL:-http://localhost:${PORT}/mcp}"

echo "bentra-mcp $(git rev-parse --abbrev-ref HEAD)@$(git rev-parse --short HEAD): ${MCP_RESOURCE_URL} -> ${BENTRA_URL}" >&2
exec uv run bentra-mcp
