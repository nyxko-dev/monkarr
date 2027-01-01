#!/bin/sh
# Monkarr container entrypoint.
#
# Started as root (default): validates PUID/PGID, gives the data directory to
# PUID:PGID, then replaces itself with the application running as PUID:PGID with
# no capabilities left (setpriv; uid 0 -> non-zero clears the capability sets).
# Started as a non-root user (compose "user:"): runs the application unchanged.
set -eu

log() { printf 'monkarr-entrypoint: %s\n' "$*" >&2; }
fail() { log "error: $*"; exit 64; }

# A numeric id, at most 10 digits, never 0 (the application must not run as root).
check_id() {
    case "$2" in
        '' | *[!0-9]*) fail "$1 must be a numeric id (got '$2')" ;;
    esac
    [ "${#2}" -le 10 ] || fail "$1 is too long"
    [ "$2" -ne 0 ] || fail "$1=0 is refused: Monkarr never runs as root"
}

if [ -n "${TZ:-}" ] && [ ! -f "/usr/share/zoneinfo/$TZ" ]; then
    log "warning: unknown time zone TZ='$TZ', times are shown in UTC"
fi

if [ "$(id -u)" != "0" ]; then
    exec "$@"
fi

PUID="${PUID:-10001}"
PGID="${PGID:-10001}"
check_id PUID "$PUID"
check_id PGID "$PGID"

DATA_DIR="${MONKARR_DATA_DIR:-/data}"
if [ -d "$DATA_DIR" ]; then
    chown -R "$PUID:$PGID" "$DATA_DIR" || fail "cannot give $DATA_DIR to $PUID:$PGID"
fi

log "starting as $PUID:$PGID"
exec setpriv --reuid="$PUID" --regid="$PGID" --clear-groups --inh-caps=-all --no-new-privs -- "$@"
