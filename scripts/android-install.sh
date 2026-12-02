#!/usr/bin/env bash
# Build the debug APK and install it on one device (see android/DOCS/emulator.md, "Phone").
#
#   scripts/android-install.sh                 the only attached device
#   scripts/android-install.sh -s <serial>     a chosen device (see `adb devices`)
#   scripts/android-install.sh --launch        also start the app and time the cold start
#
# Works for the emulator and for a phone over USB or wireless debugging. Installing keeps the
# app's data (adb install -r); the app's token and settings survive.

set -euo pipefail

SDK="${ANDROID_SDK_ROOT:-$HOME/Android/Sdk}"
ADB="${ADB:-$SDK/platform-tools/adb}"
PACKAGE="com.ianhuntisaak.defs"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APK="$ROOT/android/app/build/outputs/apk/debug/app-debug.apk"

log() { printf '[android-install] %s\n' "$*"; }
die() { printf '[android-install] error: %s\n' "$*" >&2; exit 1; }

serial="${SERIAL:-}"
launch=false
while [[ $# -gt 0 ]]; do
  case "$1" in
    -s) [[ $# -ge 2 ]] || die "-s needs a serial"; serial="$2"; shift 2 ;;
    --launch) launch=true; shift ;;
    -h|--help) sed -n '2,9p' "$0"; exit 0 ;;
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

abi="$(adb_s shell getprop ro.product.cpu.abi | tr -d '\r')"
model="$(adb_s shell getprop ro.product.model | tr -d '\r')"
log "device $serial: $model, ABI $abi"
case "$abi" in
  arm64-v8a|x86_64) ;;
  *) die "ABI $abi is not built (the APK has arm64-v8a and x86_64)" ;;
esac

log "building the debug APK"
(cd "$ROOT/android" && ./gradlew -q :app:assembleDebug)
[[ -f "$APK" ]] || die "no APK at $APK"

log "installing $(du -h "$APK" | cut -f1) APK"
adb_s install -r "$APK" >/dev/null
log "installed $PACKAGE on $serial"

if $launch; then
  adb_s shell am force-stop "$PACKAGE"
  # -W waits for the first frame and reports TotalTime (ms) for a cold start.
  total="$(adb_s shell am start -W -n "$PACKAGE/.MainActivity" | awk -F': ' '/TotalTime/ { print $2 }' | tr -d '\r')"
  log "cold start: ${total:-?} ms to the first frame"
fi
