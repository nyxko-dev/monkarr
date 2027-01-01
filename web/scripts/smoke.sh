#!/bin/sh
# Integration smoke: serve the static export with the real backend (FastAPI, same origin)
# in a throwaway python:3.15-slim container and check it with curl.
# Needs docker and a built export (`npm run build`). Only fictitious secrets are used.
# Usage: web/scripts/smoke.sh
set -eu

WEB_DIR="$(cd "$(dirname "$0")/.." && pwd)"
API_DIR="$(cd "$WEB_DIR/../api" && pwd)"
PORT="${SMOKE_PORT:-18484}"
NAME="monkarr-smoke-$$"
BASE="http://127.0.0.1:$PORT"
ADMIN_PASSWORD="smoke-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"
JAR="$(mktemp)"
BODY="$(mktemp)"

[ -f "$WEB_DIR/out/index.html" ] || { echo "web/out is missing: run 'npm run build' first" >&2; exit 1; }

cleanup() {
  docker stop "$NAME" >/dev/null 2>&1 || true
  rm -f "$JAR" "$BODY"
}
trap cleanup EXIT INT TERM

docker run -d --rm --name "$NAME" -p "127.0.0.1:$PORT:8484" \
  -v "$API_DIR":/src/api:ro -v "$WEB_DIR/out":/static:ro \
  -e PYTHONDONTWRITEBYTECODE=1 -e PIP_ROOT_USER_ACTION=ignore -e PIP_DISABLE_PIP_VERSION_CHECK=1 \
  -e MONKARR_ADMIN_PASSWORD="$ADMIN_PASSWORD" -e MONKARR_STATIC_DIR=/static \
  -e MONKARR_DATA_DIR=/tmp/data -e MONKARR_TMP_DIR=/tmp/run \
  -w /src/api python:3.15-slim sh -c '
    set -eu
    mkdir -p /tmp/data /tmp/run
    pip install -q -r requirements.txt
    MONKARR_SECRET_KEY="$(python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")"
    export MONKARR_SECRET_KEY
    exec python -m uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8484 --no-access-log
  ' >/dev/null

echo "waiting for the server on $BASE ..."
i=0
until curl -fsS "$BASE/healthz" >/dev/null 2>&1; do
  i=$((i + 1))
  [ "$i" -le 120 ] || { echo "server did not start" >&2; docker logs "$NAME" 2>&1 | tail -20 >&2; exit 1; }
  sleep 1
done

fail() { echo "FAIL: $1" >&2; exit 1; }
status_of() { curl -s -o "$BODY" -w '%{http_code}' "$@"; }

for path in / /login /grab /feeds /queue /settings; do
  code="$(status_of "$BASE$path")"
  [ "$code" = "200" ] || fail "GET $path -> $code"
  grep -q '<html' "$BODY" || fail "GET $path is not HTML"
  echo "ok   GET $path 200"
done

asset="$(curl -s "$BASE/login" | grep -o '/_next/static/[^"]*\.js' | head -1)"
[ -n "$asset" ] || fail "no /_next asset referenced by /login"
code="$(status_of "$BASE$asset")"; [ "$code" = "200" ] || fail "asset $asset -> $code"
echo "ok   GET $asset 200"
css="$(curl -s "$BASE/login" | grep -o '/_next/static/[^"]*\.css' | head -1)"
code="$(status_of "$BASE$css")"; [ "$code" = "200" ] || fail "css $css -> $code"
echo "ok   GET $css 200"

code="$(status_of "$BASE/does-not-exist")"; [ "$code" = "404" ] || fail "unknown path -> $code"
grep -q 'Page not found' "$BODY" || fail "404 page is not the exported 404.html"
echo "ok   GET /does-not-exist 404 (404.html)"

curl -sI "$BASE/login" | grep -qi '^content-security-policy:' || fail "no CSP header"
echo "ok   CSP header present"

code="$(status_of "$BASE/api/auth/session")"; [ "$code" = "200" ] || fail "session (anonymous) -> $code"
grep -q '"authenticated":false' "$BODY" || fail "anonymous session expected"
echo "ok   GET /api/auth/session (anonymous)"

code="$(status_of "$BASE/api/settings")"; [ "$code" = "401" ] || fail "settings without session -> $code"
echo "ok   GET /api/settings without session 401"

code="$(status_of -c "$JAR" -H "Origin: $BASE" -H 'Content-Type: application/json' \
  -d "{\"username\":\"admin\",\"password\":\"$ADMIN_PASSWORD\"}" "$BASE/api/auth/login")"
[ "$code" = "200" ] || fail "login -> $code"
echo "ok   POST /api/auth/login 200"

code="$(status_of -b "$JAR" "$BASE/api/auth/session")"; [ "$code" = "200" ] || fail "session -> $code"
grep -q '"authenticated":true' "$BODY" || fail "authenticated session expected"
grep -q '"csrf_token":"' "$BODY" || fail "no csrf token"
echo "ok   GET /api/auth/session (authenticated, csrf token)"

code="$(status_of -b "$JAR" "$BASE/api/settings")"; [ "$code" = "200" ] || fail "settings -> $code"
grep -q '"configured"' "$BODY" || fail "settings without configured flags"
echo "ok   GET /api/settings 200"

echo "SMOKE OK"
