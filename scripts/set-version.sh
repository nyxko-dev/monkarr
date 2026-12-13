#!/bin/sh
# Writes a release version into api/pyproject.toml and web/package.json (ADR 0009).
# Usage: scripts/set-version.sh <git tag>   (a leading "v" is dropped: v1.2.3 -> 1.2.3)
# Run by the GitLab CI on a tag build, before `docker build`. POSIX sh + sed only
# (busybox in the CI image). The version must look like a tag: [0-9A-Za-z][0-9A-Za-z._+-]*.
set -eu
ROOT="${MONKARR_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
TAG="${1:-}"
VERSION="${TAG#v}"
if ! printf '%s' "$VERSION" | grep -Eq '^[0-9A-Za-z][0-9A-Za-z._+-]{0,63}$'; then
  echo "set-version: invalid version tag: '$TAG'" >&2
  exit 2
fi
PYPROJECT="$ROOT/api/pyproject.toml"
PACKAGE="$ROOT/web/package.json"
# Each file has exactly one line to replace; fail rather than write nothing.
[ "$(grep -c '^version = "' "$PYPROJECT")" = 1 ] || { echo "set-version: no single version line in $PYPROJECT" >&2; exit 3; }
[ "$(grep -c '^  "version": "' "$PACKAGE")" = 1 ] || { echo "set-version: no single version line in $PACKAGE" >&2; exit 3; }
sed -i "s/^version = \".*\"\$/version = \"$VERSION\"/" "$PYPROJECT"
sed -i "s/^  \"version\": \".*\",\$/  \"version\": \"$VERSION\",/" "$PACKAGE"
echo "set-version: $VERSION"
