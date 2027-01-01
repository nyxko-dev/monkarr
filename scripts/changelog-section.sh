#!/bin/sh
# Prints the section of a version in CHANGELOG.md, without its heading (ADR 0008).
# Usage: scripts/changelog-section.sh <git tag>
# Run by the GitHub workflow to write the notes of a release. Fails on a missing or empty section.
set -eu
ROOT="${MONKARR_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
TAG="${1:-}"
# The heading is `## <tag> - YYYY-MM-DD`. Compared as text: a dot is not a wildcard.
# `$(...)` drops the trailing blank lines, and awk the leading ones.
NOTES=$(TAG="$TAG" awk '
  { sub(/\r$/, "") }
  /^## / { inside = ($2 == ENVIRON["TAG"]); next }
  inside && (started || NF) { started = 1; print }
' "$ROOT/CHANGELOG.md")
if [ -z "$NOTES" ]; then
  echo "changelog-section: no notes for '$TAG' in CHANGELOG.md" >&2
  exit 2
fi
printf '%s\n' "$NOTES"
