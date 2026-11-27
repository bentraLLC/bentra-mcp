#!/usr/bin/env bash
# Checks a published image index (by digest): it is linux/amd64 + linux/arm64 and each
# platform carries the BuildKit SBOM (SPDX) and SLSA provenance attestations.
#
#   .github/scripts/check_image_index.sh ghcr.io/bentrallc/mcp@sha256:...
set -euo pipefail

IMAGE=${1:?image@digest}
PLATFORMS=(linux/amd64 linux/arm64)
[[ "$IMAGE" == *@sha256:* ]] || { echo "FAIL: $IMAGE is not a digest reference" >&2; exit 1; }

inspect() { docker buildx imagetools inspect "$IMAGE" --format "{{json $1}}"; }

[ "$(inspect .Manifest | jq -r .digest)" = "${IMAGE#*@}" ] || { echo "FAIL: $IMAGE resolves to another digest" >&2; exit 1; }
sbom=$(inspect .SBOM)
provenance=$(inspect .Provenance)
for platform in "${PLATFORMS[@]}"; do
  inspect .Manifest | jq -e --arg p "$platform" \
    '(.manifests // [])[] | select((.platform.os + "/" + .platform.architecture) == $p)' >/dev/null \
    || { echo "FAIL: no $platform image in $IMAGE" >&2; exit 1; }
  jq -e --arg p "$platform" '.[$p].SPDX.spdxVersion' <<<"$sbom" >/dev/null \
    || { echo "FAIL: no SBOM for $platform" >&2; exit 1; }
  jq -e --arg p "$platform" '.[$p].SLSA.buildDefinition // .[$p].SLSA.buildType' <<<"$provenance" >/dev/null \
    || { echo "FAIL: no provenance for $platform" >&2; exit 1; }
  echo "ok   $platform: image, SBOM, provenance"
done
