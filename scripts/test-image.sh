#!/bin/sh
# Integration test of the container entrypoint (PUID/PGID/TZ, privilege drop).
# Usage: scripts/test-image.sh <image>   (run as root: it chowns test directories)
# Fictional values only; no Usenet access is made.
set -eu

IMAGE="${1:?usage: scripts/test-image.sh <image>}"
WORK="$(mktemp -d)"
NAME="monkarr-image-test-$$"
FAILED=0
KEY="$(docker run --rm --entrypoint python "$IMAGE" -c \
  'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')"
PW="fictional-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"

cleanup() { docker rm -f "$NAME" >/dev/null 2>&1 || true; rm -rf "$WORK"; }
trap cleanup EXIT

ok() { printf 'ok   %s\n' "$1"; }
ko() { printf 'FAIL %s\n' "$1"; FAILED=1; }

# Starts the container hardened like docker-compose.yml; extra docker args in "$@".
start() {
    docker rm -f "$NAME" >/dev/null 2>&1 || true
    docker run -d --name "$NAME" --read-only \
        --tmpfs /tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777 \
        --cap-drop ALL --cap-add CHOWN --cap-add DAC_READ_SEARCH --cap-add SETUID --cap-add SETGID \
        --security-opt no-new-privileges:true \
        -e MONKARR_SECRET_KEY="$KEY" -e MONKARR_ADMIN_PASSWORD="$PW" \
        -v "$WORK/data:/data" "$@" "$IMAGE" >/dev/null
}

wait_healthy() {
    i=0
    while [ $i -lt 40 ]; do
        docker exec "$NAME" python -c \
          "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8484/healthz', timeout=2)" \
          >/dev/null 2>&1 && return 0
        [ "$(docker inspect -f '{{.State.Running}}' "$NAME")" = "true" ] || return 1
        i=$((i + 1)); sleep 1
    done
    return 1
}

fresh_data() { rm -rf "$WORK/data"; mkdir -m 700 "$WORK/data"; chown "$1" "$WORK/data"; }
pid1() { docker exec "$NAME" sh -c "grep -E '^$1' /proc/1/status" | awk '{print $2}'; }

# 1. Host data owned by 1001:1001 (0700), PUID/PGID=1001, TZ=Europe/Zurich.
fresh_data 1001:1001
start -e PUID=1001 -e PGID=1001 -e TZ=Europe/Zurich
if wait_healthy; then ok "starts with data owned by PUID:PGID 1001"; else ko "starts with PUID 1001"; docker logs "$NAME" | tail -5; fi
[ "$(stat -c %u:%g "$WORK/data/monkarr.db" 2>/dev/null)" = "1001:1001" ] \
    && ok "monkarr.db written as 1001:1001" || ko "monkarr.db owner"
[ "$(pid1 Uid:)" = "1001" ] && [ "$(pid1 Gid:)" = "1001" ] \
    && ok "application runs as 1001:1001" || ko "application uid/gid"
[ "$(pid1 CapEff:)" = "0000000000000000" ] && [ "$(pid1 CapPrm:)" = "0000000000000000" ] \
    && [ "$(pid1 CapBnd:)" != "" ] && ok "no capability left in the application" || ko "capabilities not dropped"
[ "$(pid1 NoNewPrivs:)" = "1" ] && ok "no_new_privs set" || ko "no_new_privs"
[ "$(docker exec "$NAME" python -c 'import time; print(time.strftime("%Z"))')" != "UTC" ] \
    && ok "TZ=Europe/Zurich applied to the container" || ko "TZ not applied"

# 2. Data owned by another user: the entrypoint gives it to PUID:PGID (default 10001).
fresh_data 1001:1001
start
if wait_healthy; then ok "default PUID takes ownership of data"; else ko "default PUID start"; fi
[ "$(stat -c %u:%g "$WORK/data")" = "10001:10001" ] && ok "data chowned to 10001:10001" || ko "data owner"

# 3/4. Refused ids: the container exits with an explicit message.
for bad in 0 abc; do
    fresh_data 1001:1001
    start -e PUID="$bad"
    docker wait "$NAME" >/dev/null 2>&1 || true
    if [ "$(docker inspect -f '{{.State.ExitCode}}' "$NAME")" = "64" ] \
        && docker logs "$NAME" 2>&1 | grep -q "PUID"; then
        ok "PUID=$bad refused"
    else ko "PUID=$bad not refused"; fi
done

# 5. Non-root start (compose "user:"): runs unchanged, no chown.
fresh_data 10001:10001
start --user 10001:10001
if wait_healthy; then ok "non-root start still works"; else ko "non-root start"; fi

# 6. Unknown time zone: warning, still starts.
fresh_data 1001:1001
start -e PUID=1001 -e PGID=1001 -e TZ=Nowhere/Fictional
if wait_healthy && docker logs "$NAME" 2>&1 | grep -q "unknown time zone"; then
    ok "unknown TZ warned"; else ko "unknown TZ"; fi

[ "$FAILED" = "0" ] && echo "IMAGE TESTS OK" || { echo "IMAGE TESTS FAILED"; exit 1; }
