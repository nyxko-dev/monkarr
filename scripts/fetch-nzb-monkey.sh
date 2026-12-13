#!/bin/sh
# Download the official nzb-monkey-go Linux release into vendor/ and verify it.
#
# Provenance: https://github.com/Tensai75/nzb-monkey-go (MIT license).
# Checksums below are the SHA-256 digests published by GitHub for the release
# assets; they were checked against the downloaded files (see ADR 0002).
# To upgrade: bump VERSION, update both digests from the GitHub release page,
# re-run this script and update .env (NZBMONKEY_VERSION / NZBMONKEY_SHA256).
set -eu

VERSION="v0.3.3"
ARCH="${1:-amd64}"

case "$ARCH" in
  amd64) ZIP_SHA256="6c9e48ea73cc0a9d1f1d1d13264b75b43533ad2fd0376d19019a5493ce91e237" ;;
  arm64) ZIP_SHA256="7d092f74821b7f91b61b04a731b11d359b037e01f75429970e58874f6c2de4a8" ;;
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
echo "vendor/nzb-monkey-go installed. Put these values in .env:"
echo "NZBMONKEY_VERSION=${VERSION}"
echo "NZBMONKEY_SHA256=${BIN_SHA256}"
