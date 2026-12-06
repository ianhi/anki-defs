#!/usr/bin/env bash
# Build the debug or release APK and install it on one device (see android/DOCS/emulator.md,
# "Phone", and android/DOCS/release.md).
#
#   scripts/android-install.sh                 the only attached device
#   scripts/android-install.sh -s <serial>     a chosen device (see `adb devices`)
#   scripts/android-install.sh --launch        also start the app and time the cold start
#   scripts/android-install.sh --release       build and install the release variant
#   scripts/android-install.sh --release-check the minified release build with the debug key, as
#                                              com.ianhuntisaak.defs.check next to the debug app
#                                              (it stops the debug app: both use port 28737)
#
# Works for the emulator and for a phone over USB or wireless debugging. Installing keeps the
# app's data (adb install -r); the app's token and settings survive when the signatures match.

set -euo pipefail

SDK="${ANDROID_SDK_ROOT:-$HOME/Android/Sdk}"
ADB="${ADB:-$SDK/platform-tools/adb}"
PACKAGE="com.ianhuntisaak.defs"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

log() { printf '[android-install] %s\n' "$*"; }
die() { printf '[android-install] error: %s\n' "$*" >&2; exit 1; }

serial="${SERIAL:-}"
launch=false
build_type=debug
while [[ $# -gt 0 ]]; do
  case "$1" in
    -s) [[ $# -ge 2 ]] || die "-s needs a serial"; serial="$2"; shift 2 ;;
    --launch) launch=true; shift ;;
    --release) build_type=release; shift ;;
    --release-check) build_type=releaseCheck; shift ;;
    -h|--help) sed -n '2,14p' "$0"; exit 0 ;;
    *) die "unknown argument: $1" ;;
  esac
done

APK="$ROOT/android/app/build/outputs/apk/$build_type/app-$build_type.apk"
BASE_PACKAGE="$PACKAGE"
[[ "$build_type" == releaseCheck ]] && PACKAGE="$PACKAGE.check"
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

log "building the $build_type APK"
(cd "$ROOT/android" && ./gradlew -q ":app:assemble${build_type^}")
if [[ "$build_type" == release ]]; then
  metadata="${APK%/*}/output-metadata.json"
  if [[ ! -f "$APK" ]] || ! grep -q '"outputFile": "app-release.apk"' "$metadata" 2>/dev/null; then
    die "release signing is required; configure all four defs.release.* settings (see android/DOCS/release.md)"
  fi
else
  [[ -f "$APK" ]] || die "no APK at $APK"
fi

log "installing $(du -h "$APK" | cut -f1) APK"
adb_s install -r "$APK" >/dev/null
log "installed $PACKAGE on $serial"

if $launch; then
  adb_s shell am force-stop "$PACKAGE"
  # Every build serves on the same port; the other one must not hold it.
  [[ "$PACKAGE" != "$BASE_PACKAGE" ]] && adb_s shell am force-stop "$BASE_PACKAGE"
  # -W waits for the first frame and reports TotalTime (ms) for a cold start.
  total="$(adb_s shell am start -W -n "$PACKAGE/$BASE_PACKAGE.MainActivity" | awk -F': ' '/TotalTime/ { print $2 }' | tr -d '\r')"
  log "cold start: ${total:-?} ms to the first frame"
fi
