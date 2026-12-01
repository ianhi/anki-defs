#!/usr/bin/env bash
# Headless Android emulator helper for anki-defs (see android/DOCS/emulator.md).
#
#   scripts/android-emulator.sh            start the AVD headless and wait for boot (idempotent)
#   scripts/android-emulator.sh --view     also open a scrcpy window (native Wayland)
#   scripts/android-emulator.sh --stop     stop the running emulator (adb emu kill)
#   scripts/android-emulator.sh --status   print attached devices and boot state
#
# The emulator is ALWAYS started with -no-window: a windowed emulator froze the desktop.
# Never stop it with pkill -f qemu (that pattern matches this script).

set -euo pipefail

SDK="${ANDROID_SDK_ROOT:-$HOME/Android/Sdk}"
ADB="${ADB:-$SDK/platform-tools/adb}"
EMULATOR="${EMULATOR:-$SDK/emulator/emulator}"
SCRCPY="${SCRCPY:-$HOME/.local/opt/scrcpy-linux-x86_64-v5.0.1/scrcpy}"
AVD="${AVD:-Medium_Phone_API_36.1}"
SERIAL="${SERIAL:-emulator-5554}"
LOG_DIR="${LOG_DIR:-${XDG_STATE_HOME:-$HOME/.local/state}/anki-defs}"
BOOT_TIMEOUT="${BOOT_TIMEOUT:-300}"

log() { printf '[android-emulator] %s\n' "$*"; }
die() { printf '[android-emulator] error: %s\n' "$*" >&2; exit 1; }

running_serials() {
  "$ADB" devices | awk '$1 ~ /^emulator-[0-9]+$/ && $2 == "device" { print $1 }'
}

is_running() {
  [[ -n "$(running_serials)" ]]
}

boot_completed() {
  [[ "$("$ADB" -s "$SERIAL" shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" == "1" ]]
}

cmd_status() {
  "$ADB" devices
  if is_running && boot_completed; then
    log "$SERIAL is booted"
  else
    log "no booted emulator"
  fi
}

cmd_stop() {
  if ! is_running; then
    log "no emulator running"
    return 0
  fi
  "$ADB" -s "$SERIAL" emu kill || die "adb emu kill failed"
  log "stopped $SERIAL"
}

cmd_start() {
  [[ -x "$ADB" ]] || die "adb not found at $ADB"
  [[ -x "$EMULATOR" ]] || die "emulator not found at $EMULATOR"

  if is_running; then
    log "an emulator is already attached ($(running_serials | tr '\n' ' '))"
  else
    mkdir -p "$LOG_DIR"
    log "starting $AVD headless (log: $LOG_DIR/emulator.log)"
    setsid nohup "$EMULATOR" -avd "$AVD" -no-window -gpu host -no-audio -no-boot-anim \
      -no-snapshot -cores 4 -memory 3072 >"$LOG_DIR/emulator.log" 2>&1 </dev/null &
  fi

  "$ADB" wait-for-device
  local waited=0
  until boot_completed; do
    if (( waited >= BOOT_TIMEOUT )); then
      die "timed out after ${BOOT_TIMEOUT}s waiting for sys.boot_completed"
    fi
    sleep 2
    waited=$((waited + 2))
  done
  log "booted $SERIAL"
}

cmd_view() {
  [[ -x "$SCRCPY" ]] || die "scrcpy not found at $SCRCPY (set SCRCPY=...)"
  mkdir -p "$LOG_DIR"
  log "opening scrcpy window (log: $LOG_DIR/scrcpy.log)"
  ADB="$ADB" SDL_VIDEODRIVER=wayland setsid nohup "$SCRCPY" -s "$SERIAL" --no-audio \
    --max-size 1200 --window-title "Android emulator" >"$LOG_DIR/scrcpy.log" 2>&1 </dev/null &
}

main() {
  case "${1:-}" in
    "")       cmd_start ;;
    --view)   cmd_start; cmd_view ;;
    --stop)   cmd_stop ;;
    --status) cmd_status ;;
    -h|--help)
      sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//' ;;
    *) die "unknown option: $1 (see --help)" ;;
  esac
}

main "$@"
