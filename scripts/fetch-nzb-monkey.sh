#!/bin/sh
# Download the official nzb-monkey-go Linux release into vendor/ and verify it.
#
# Provenance: https://github.com/Tensai75/nzb-monkey-go (MIT license).
# Checksums below are the SHA-256 digests published by GitHub for the release
# assets; they were checked against the downloaded files (see ADR 0002).
# To upgrade: first run the read-only audit of ADR 0021 and wait for its approval
# (docs/domain/workflows.md, "Upgrading nzb-monkey-go"); then bump VERSION, update both
# digests from the GitHub release page,
# re-run this script for amd64 and arm64 and update the defaults of NZBMONKEY_VERSION /
# NZBMONKEY_SHA256 (amd64) and the arm64 SHA-256 in the comment of docker-compose.yml.
set -eu

VERSION="v0.5.0"
ARCH="${1:-amd64}"

case "$ARCH" in
  amd64) ZIP_SHA256="795cb4c5a5f277f6a806acd706c2f833a59af971aab16ac85dff9c9abde39128" ;;
  arm64) ZIP_SHA256="fc1dbc24ef850b8d37600469e33c236accc2a449cacd4fc4ba4402de172295f9" ;;
  *) echo "Unsupported architecture: $ARCH (expected amd64 or arm64)" >&2; exit 2 ;;
esac

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ASSET="nzb-monkey-go_${VERSION}-linux-${ARCH}.zip"
URL="https://github.com/Tensai75/nzb-monkey-go/releases/download/${VERSION}/${ASSET}"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT INT TERM

echo "Downloading ${ASSET}"
curl --fail --silent --show-error --location --proto '=https' --tlsv1.2 -o "$WORK/$ASSET" "$URL"

echo "${ZIP_SHA256}  $WORK/$ASSET" | sha256sum -c -

unzip -q -o "$WORK/$ASSET" nzb-monkey-go -d "$WORK/extracted"
install -m 0755 "$WORK/extracted/nzb-monkey-go" "$ROOT/vendor/nzb-monkey-go"

BIN_SHA256="$(sha256sum "$ROOT/vendor/nzb-monkey-go" | cut -d' ' -f1)"
echo
echo "vendor/nzb-monkey-go installed. Values pinned in docker-compose.yml (amd64):"
echo "NZBMONKEY_VERSION=${VERSION}"
echo "NZBMONKEY_SHA256=${BIN_SHA256}"
