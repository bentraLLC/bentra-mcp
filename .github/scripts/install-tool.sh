#!/usr/bin/env bash
# Install a pinned CI tool into $RUNNER_TEMP/tools/bin (added to PATH), checksum-verified.
#   .github/scripts/install-tool.sh gitleaks|kubeconform
# To update a tool: change its version and both sha256 values (each release publishes a
# checksums file).
set -euo pipefail

tool=${1:?usage: install-tool.sh <tool>}
case "$(uname -m)" in
  aarch64 | arm64) arch=arm64 ;;
  x86_64 | amd64) arch=amd64 ;;
  *) echo "::error::Unsupported runner architecture $(uname -m)" >&2; exit 1 ;;
esac

case "$tool:$arch" in
  gitleaks:arm64)
    url=https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_linux_arm64.tar.gz
    sha=e4a487ee7ccd7d3a7f7ec08657610aa3606637dab924210b3aee62570fb4b080 member=gitleaks ;;
  gitleaks:amd64)
    url=https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_linux_x64.tar.gz
    sha=551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb member=gitleaks ;;
  kubeconform:arm64)
    url=https://github.com/yannh/kubeconform/releases/download/v0.8.0/kubeconform-linux-arm64.tar.gz
    sha=1f53fc8e81258197a35e8603054162a5af1de8c5af13746c71ab680d9534ed87 member=kubeconform ;;
  kubeconform:amd64)
    url=https://github.com/yannh/kubeconform/releases/download/v0.8.0/kubeconform-linux-amd64.tar.gz
    sha=9bc2bffbf71f261128533edaf912153948b7ff238f9a531ae6d34466ec287883 member=kubeconform ;;
  *) echo "::error::Unknown tool '$tool'" >&2; exit 1 ;;
esac

bin_dir="${RUNNER_TEMP:?}/tools/bin"
work=$(mktemp -d "${RUNNER_TEMP}/install-${tool}.XXXXXX")
trap 'rm -rf "$work"' EXIT
mkdir -p "$bin_dir"
curl -fsSL --retry 3 -o "$work/archive.tar.gz" "$url"
echo "${sha}  ${work}/archive.tar.gz" | sha256sum --check --quiet \
  || { echo "::error::Checksum mismatch for ${url}" >&2; exit 1; }
tar -xzf "$work/archive.tar.gz" -C "$work" "$member"
install -m 0755 "$work/$member" "$bin_dir/$tool"
if [ -n "${GITHUB_PATH:-}" ]; then
  echo "$bin_dir" >> "$GITHUB_PATH"
fi
echo "Installed $tool ($arch) from $url"
