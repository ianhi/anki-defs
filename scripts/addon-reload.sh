#!/usr/bin/env bash
# Hot-reload the dev-installed anki-defs add-on inside a running Anki.
#
# POSTs /api/dev/reload (loopback only), polls /api/dev/reload/status until the
# reload finishes, prints "ok" or the traceback. Exit 0 = ok, 1 = failed/timeout.
# After a failure, fix the code and run this again: a fallback server keeps the
# route alive on the same port. Top-level anki-addon/__init__.py edits need an
# Anki restart.
#
# Usage: ./scripts/addon-reload.sh   (port: ANKI_DEFS_ADDON_PORT, default 28735)

set -uo pipefail

BASE="http://127.0.0.1:${ANKI_DEFS_ADDON_PORT:-28735}/api/dev/reload"

code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 -X POST "$BASE" || true)
if [ "$code" != "202" ]; then
    echo "Reload request failed (HTTP ${code:-none}). Is Anki running with a dev install (.dev-install)?" >&2
    exit 1
fi

for _ in $(seq 1 30); do
    sleep 0.5
    # Connection refused while the server restarts reads as empty output: keep polling.
    body=$(curl -s --max-time 2 "$BASE/status" || true)
    [ -n "$body" ] || continue
    state=$(printf '%s' "$body" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("state",""))' 2>/dev/null || true)
    case "$state" in
        ok)
            echo "ok"
            exit 0
            ;;
        failed)
            printf '%s' "$body" | python3 -c 'import json,sys; d=json.load(sys.stdin); print("reload FAILED:", d.get("error")); print(d.get("traceback") or "")' >&2
            exit 1
            ;;
    esac
done
echo "Timed out waiting for reload to finish (15s)." >&2
exit 1
