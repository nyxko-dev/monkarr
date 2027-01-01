#!/bin/sh
# Frontend quality gate: lint, type check, tests, static export. Usage: web/scripts/check.sh
set -eu
cd "$(dirname "$0")/.."
export NEXT_TELEMETRY_DISABLED=1

echo "== lint ==";      npm run --silent lint
echo "== typecheck =="; npm run --silent typecheck
echo "== test ==";      npm run --silent test
echo "== build ==";     npm run --silent build

for page in index.html login.html grab.html settings.html feeds.html queue.html 404.html; do
  [ -f "out/$page" ] || { echo "missing out/$page" >&2; exit 1; }
done
echo "web check OK"
