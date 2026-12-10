#!/usr/bin/env bash
# Writes a release version into the checkout, never committed: pyproject.toml and uv.lock (the
# installed package's version, which /healthz, serverInfo and the User-Agent report), and the
# Helm chart's version, appVersion and image tag. release.yml runs it in every job that builds or
# tests the release. A source checkout stays at 0.0.0; the git tag is the version.
set -euo pipefail
version=${1:?usage: stamp_version.sh X.Y.Z}
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "::error::'$version' is not X.Y.Z" >&2; exit 1; }
uv version "$version" --no-sync >/dev/null
sed -i.bak "s/^version:.*/version: ${version}/; s/^appVersion:.*/appVersion: \"${version}\"/" charts/bentra-mcp/Chart.yaml
sed -i.bak "s/^  tag: .*/  tag: \"${version}\"/" charts/bentra-mcp/values.yaml
rm -f charts/bentra-mcp/Chart.yaml.bak charts/bentra-mcp/values.yaml.bak
echo "stamped $version"
