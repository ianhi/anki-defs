# android/ -- Android app (third backend, Chaquopy)

Plan: `PLANNING/android-app.md`. The app embeds CPython (Chaquopy) and runs the shared
`anki_defs` Bottle app on loopback inside a WebView host. Kotlin and Python here are thin I/O
only; every paid AI/TTS call stays in `services/gateway.py`.

## Build

Machine-specific paths live in `android/local.properties` (gitignored): `sdk.dir` and
`buildPython` (a Python 3.13 interpreter whose major.minor matches `chaquopy.defaultConfig.version`).

```bash
cd android
./gradlew assembleDebug          # app/build/outputs/apk/debug/app-debug.apk
./gradlew --stop                 # stop daemons when done (shared 16 GB machine)
ADB=~/Android/Sdk/platform-tools/adb
$ADB install -r app/build/outputs/apk/debug/app-debug.apk
$ADB shell am start -n com.ianhuntisaak.defs/.MainActivity
$ADB logcat -s python.stdout python.stderr AnkiDefs
```

Versions: AGP 9.5.3 (built-in Kotlin, needs Gradle >= 9.6.0), Gradle 9.6.0, Chaquopy 17.2.0,
Python 3.13, minSdk 26, compile/targetSdk 36 (compile 36.1).

## Rules

- **Emulator: never launch without `-no-window`** (its X11 window froze the desktop). Stop it
  with `adb emu kill`, never `pkill -f qemu`. Recipes: `android/DOCS/emulator.md`.
- Never commit `local.properties`, APKs or build directories.
- Gradle daemon memory is capped in `gradle.properties`; keep it that way.
- Update `android/DOCS/file-map.md` when adding or moving files.
