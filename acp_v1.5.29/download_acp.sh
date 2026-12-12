#!/usr/bin/env bash
# Download and SHA-256 verify the latest antigravity-acp binary from the official GitHub ACP registry.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="${SCRIPT_DIR}/bin"
mkdir -p "${BIN_DIR}"

OS="$(uname -s | tr '[:upper:]' '[:lower:]')"
ARCH="$(uname -m)"
case "${OS}-${ARCH}" in
  linux-x86_64)  PLATFORM="linux-x86_64" ;;
  linux-aarch64) PLATFORM="linux-aarch64" ;;
  darwin-arm64)  PLATFORM="darwin-aarch64" ;;
  darwin-x86_64) PLATFORM="darwin-x86_64" ;;
  *) echo "Unsupported platform: ${OS}-${ARCH}" >&2; exit 1 ;;
esac

echo "Fetching latest antigravity-acp manifest from GitHub ACP registry..."
MANIFEST="$(curl -fsSL -H "Accept: application/vnd.github.raw+json" \
  https://api.github.com/repos/agentclientprotocol/registry/contents/antigravity-acp/agent.json)"

read -r VERSION ARCHIVE SHA256 CMD < <(python3 -c '
import json, sys
m = json.loads(sys.stdin.read())
p = m["distribution"]["binary"][sys.argv[1]]
print(m["version"], p["archive"], p["sha256"], p["cmd"])
' "${PLATFORM}" <<< "${MANIFEST}")

echo "Latest version : ${VERSION}"
echo "Platform       : ${PLATFORM}"
echo "Archive        : ${ARCHIVE}"
echo "Expected SHA256: ${SHA256}"

TMP_ARCHIVE="${BIN_DIR}/$(basename "${ARCHIVE}")"
curl -fsSL -o "${TMP_ARCHIVE}" "${ARCHIVE}"

if command -v sha256sum >/dev/null 2>&1; then
  echo "${SHA256}  ${TMP_ARCHIVE}" | sha256sum -c -
else
  echo "${SHA256}  ${TMP_ARCHIVE}" | shasum -a 256 -c -
fi

tar -xzf "${TMP_ARCHIVE}" -C "${BIN_DIR}"
rm -f "${TMP_ARCHIVE}"
chmod +x "${BIN_DIR}/${CMD#./}"
echo "Installed: ${BIN_DIR}/${CMD#./} ($("${BIN_DIR}/${CMD#./}" --version))"
