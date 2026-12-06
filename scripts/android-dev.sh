#!/usr/bin/env bash
# Start Vite with hot reload against the API of a running Android debug build.
#
#   scripts/android-dev.sh                 the only attached device
#   scripts/android-dev.sh -s <serial>     a chosen device (see `adb devices`)
#
# The app must already be running. This script does not install, launch or stop anything on the
# device. The debug token is passed to Vite through the environment and is never printed.

set -euo pipefail

SDK="${ANDROID_SDK_ROOT:-$HOME/Android/Sdk}"
ADB="${ADB:-$SDK/platform-tools/adb}"
PACKAGE="com.ianhuntisaak.defs"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

log() { printf '[android-dev] %s\n' "$*"; }
die() { printf '[android-dev] error: %s\n' "$*" >&2; exit 1; }

serial="${SERIAL:-}"
while [[ $# -gt 0 ]]; do
  case "$1" in
    -s) [[ $# -ge 2 ]] || die "-s needs a serial"; serial="$2"; shift 2 ;;
    -h|--help) sed -n '2,8p' "$0"; exit 0 ;;
    *) die "unknown argument: $1" ;;
  esac
done

[[ -x "$ADB" ]] || die "adb not found at $ADB"

if [[ -z "$serial" ]]; then
  mapfile -t devices < <("$ADB" devices | awk 'NR > 1 && $2 == "device" { print $1 }')
  case "${#devices[@]}" in
    0) die "no device attached (start the emulator, or connect the phone with USB/wireless debugging)" ;;
    1) serial="${devices[0]}" ;;
    *) die "several devices attached (${devices[*]}); choose one with -s <serial>" ;;
  esac
fi
adb_s() { "$ADB" -s "$serial" "$@"; }

state="$(adb_s get-state 2>/dev/null | tr -d '\r')" || die "device $serial is not available"
[[ "$state" == "device" ]] || die "device $serial is not ready (state: $state)"
if ! adb_s shell pidof "$PACKAGE" >/dev/null 2>&1; then
  die "$PACKAGE is not running on $serial; launch the debug app first"
fi

adb_s forward tcp:28737 tcp:28737 >/dev/null
if ! ANDROID_API_TOKEN="$(adb_s shell run-as "$PACKAGE" cat files/anki-defs/debug-token | tr -d '\r\n')"; then
  die "could not read the debug token; use a running debug build"
fi
[[ -n "$ANDROID_API_TOKEN" ]] || die "the debug token is empty; restart the debug app and try again"

export API_TARGET="http://127.0.0.1:28737"
export ANDROID_API_TOKEN
log "starting Vite for $serial with its API at $API_TARGET"
cd "$ROOT"
exec npm run dev:client
