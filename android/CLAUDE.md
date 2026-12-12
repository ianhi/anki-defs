# android/ -- Android app (native Kotlin backend)

The plan, its decision log and the "Start here" handoff are in `PLANNING/android-app.md`. Read it
before starting work here; it says which parts are fixed and which are guidance you may adapt.

The app is a **native Kotlin backend** that serves the same HTTP API as `python-server`
(`shared/api-routes.json`) on `127.0.0.1`, plus the built React client (`client/dist`) in a
WebView. The client is shared with the other backends and changes only through deliberate
platform branches. This is the one sanctioned second implementation of the backend (Ian,
2026-11-30), so drift is fought mechanically (below).

Two Gradle modules:

- **`:core`** (pure JVM, `org.jetbrains.kotlin.jvm`): all backend logic and the Ktor routes, behind
  small interfaces for platform I/O. Tested in seconds with `./gradlew :core:test`, no emulator.
  Tests read the repo's `shared/` directly (system property `defs.sharedDir`).
- **`:app`** (Android): starts the server, hosts the WebView, and implements the I/O interfaces
  (AnkiDroid ContentProvider, Keystore). No logic worth a unit test lives here.

## Invariants (changing one needs Ian)

- **Idiomatic Kotlin, not a transliteration** (Ian, 2026-12-01). The Python services are the
  reference for behavior, never a template for code: equal or better behavior, Kotlin naming,
  typed models (`@Serializable` data classes, enums, sealed results) instead of JSON maps, and
  the code split the way that is natural for Kotlin. A Python quirk Kotlin would beat is fixed in
  Python and the fixture together, never by letting the backends differ. Time comes from an
  injected `kotlin.time.Clock`. Details: `PLANNING/android-app.md` "Shared acceptance for every
  `:core` port task" and "Worker brief for port tasks".

- **Same API, same client.** Routes, request and response shapes, and SSE events match
  `shared/api-routes.json`, `shared/types.ts` and `client/src/shared/events.ts`. A route
  parity test fails the build on drift; a route not yet ported is listed in
  `android/route-status.json` (`pending`), and porting one removes it from there. Path
  parameters use the names in `shared/api-routes.json` (`{text_id}`).
- **Enforced by `:core:test`** (`enforcement/SourceRules.kt`): only `Gateway.kt` uses the provider
  packages, `okhttp3` only inside them, no `catch (e: Exception)`/`Throwable`/`runCatching`,
  `AiCircuitTripped` handled only in `Sse.kt` and `WebApp.kt`, Anki search syntax only in
  `Headwords.kt`, no `SQLiteException` in `:core` (a JVM class but an Android alias: `:core` catches
  `StorageError`, made by the host's `DriverErrors`), no regex shorthand (`\s`, `\d`, `\w`, `\b`): Android's ICU engine reads
  them unlike the JVM the tests run on, so classes are spelled out (`text/RegexClasses.kt`).
- **Shared data is bundled as-is.** Prompts, languages, defaults, the model registry and
  text-kind rules come from `shared/` at build time. Never copy or hand-edit them under `android/`.
- **Conformance fixtures.** Pure logic shared with `python-server` (tokenizing, known/new
  words, prompt rendering, card validation, pricing, breaker rules, request guard, settings
  merge) is checked by the JSON fixtures in `shared/conformance/`; pytest and the Kotlin tests
  both run every fixture. Change behavior by changing the fixture first, then both backends,
  in one commit.
- **Cost safety is ported whole.** One Kotlin gateway is the only path to a paid provider
  (cancel check, breaker, provider call, usage recorded once). Same breaker thresholds as
  `ai_circuit.py`, no automatic retries, `circuit_open` SSE event and HTTP 429 `{error, notice}`.
  Root CLAUDE.md "Cost Safety" applies here in full.
- **Loopback is not trusted on the phone.** Every installed app can reach `127.0.0.1`, so every
  `/api/*` request needs the app's token (set by the WebView host), unlike on the desktop.
- **AnkiDroid I/O stays thin.** Reading and writing go through AnkiDroid's ContentProvider in
  one small class; decisions (duplicate query, known words, delete guard, card building) live
  in the backend logic (the Anki engine; reference `anki_engine.py`).
- **One behavior, not Python's behavior** (Ian, 2026-12-05). The goal is that both backends act
  the same, not that Kotlin reproduces Python. Text handling (case folding, whitespace, trimming,
  lengths, ordering) follows the rule the fixtures state; where Python's rule is arbitrary,
  simplify it in Python and the fixture together rather than rebuilding it in Kotlin. The
  differences that bite are listed in `shared/DOCS/conformance.md` ("Porting hazards").
- **Secrets** live in the Android Keystore, never in files or SharedPreferences in plain text.

## Build

Machine-specific paths live in `android/local.properties` (gitignored): `sdk.dir=/home/ian/Android/Sdk`.

```bash
cd android
./gradlew :core:test             # all backend logic, JVM only
./gradlew :app:assembleDebug     # app/build/outputs/apk/debug/app-debug.apk
ADB=~/Android/Sdk/platform-tools/adb
$ADB install -r app/build/outputs/apk/debug/app-debug.apk
$ADB shell am start -n com.ianhuntisaak.defs/.MainActivity
$ADB logcat -s AnkiDefs
../scripts/android-install.sh -s <serial> --launch   # build + install on one device (emulator or phone)
```

Versions: AGP 9.5.3 (built-in Kotlin, needs Gradle >= 9.6.0), Gradle 9.6.0, minSdk 26,
compileSdk 36.1 (`release(36) { minorApiLevel = 1 }`), targetSdk 36. Kotlin Gradle plugin 2.4.21,
pinned through the `kotlin-jvm`/`kotlin-serialization` aliases (built-in Kotlin aligns to it).
`:core` compiles to Java 17 bytecode with the installed JDK 21 (no toolchain download). Library
versions are in `gradle/libs.versions.toml`; OkHttp stays below 5.5 until compileSdk 37 is
installed. App id
`com.ianhuntisaak.defs`, label "Defs" (no "Anki" in the name). ABIs: `arm64-v8a` (Ian's
Pixel 7a) and `x86_64` (emulator).

## Emulator

- **Never launch it without `-no-window`**: its own X11 window froze Ian's desktop. Use
  `scripts/android-emulator.sh` (`--view` opens scrcpy, a native Wayland window, to watch it).
- Stop it with `adb emu kill`, never `pkill -f qemu` (the pattern matches the calling script).
- One emulator is shared by every agent: only install, clear or uninstall your own package,
  and leave AnkiDroid's collection alone unless your task says otherwise.
- Paid AI calls from the emulator use a separate low-limit OpenRouter key that Ian enters
  himself; a task states how many paid calls it makes and never loops or retries them.
- Recipes (screenshots, taps, uiautomator, logcat, DevTools for the WebView):
  `android/DOCS/emulator.md`.

## Rules

- Never commit `local.properties`, APKs or build directories.
- Gradle daemon memory is capped in `gradle.properties`; keep it that way.
- **Dependency verification is on** (`gradle/verification-metadata.xml`): a library whose bytes
  differ from the recorded SHA-256 fails the build. After changing a version in
  `libs.versions.toml`, regenerate it with `./gradlew --write-verification-metadata sha256 :core:test
  :app:assembleDebug :app:assembleRelease :app:assembleReleaseCheck :app:lintDebug` and review the
  diff: only the changed libraries may change. Never delete the file to get a build through. The
  wrapper pins the distribution's SHA-256 (`distributionSha256Sum`); upgrade with
  `./gradlew wrapper --gradle-version <v> --gradle-distribution-sha256-sum <official sum>`.
- Update `android/DOCS/file-map.md` when adding or moving files, and record plan changes in
  `PLANNING/android-app.md` (decision log for anything that changes direction).
