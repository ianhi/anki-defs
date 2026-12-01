# Android app: the shared Python backend on the phone (Chaquopy)

Status: **Planned (2026-11-30), not started.** Phase 0 (the smoke test) decides go/no-go.

Ian wants anki-defs to run entirely on his Android phone: no desktop, no Tailscale. The desktop
python-server and the Anki add-on stay as they are. This is the plan for a **third backend**.

## Decided approach

Embed CPython in the APK with **Chaquopy**. Run the existing `anki_defs` Bottle app
(`web_app.build_app`) on `127.0.0.1` inside the app process, and show the built React client
(`client/dist`) in a WebView. Android-specific code is only thin I/O behind the protocols that
already exist:

| Concern                    | Desktop server                          | Anki add-on                          | Android (this plan)                                                                                                         |
| -------------------------- | --------------------------------------- | ------------------------------------ | --------------------------------------------------------------------------------------------------------------------------- |
| Anki I/O (`AnkiTransport`) | `anki_connect._Transport` (HTTP)        | `anki_service._Transport` (`mw.col`) | `anki_defs_android/anki_transport.py` `_Transport` → Kotlin `AnkiDroidIo` → AnkiDroid ContentProvider                       |
| Settings (`SettingsStore`) | `services/settings.py` JSON file        | Anki add-on config                   | **Same JSON file store as the desktop**, in app-private storage (no new store)                                              |
| Secrets                    | `keyring` (system)                      | `keyring` (system)                   | `keyring` with a **custom backend** over Android Keystore (Kotlin `SecretStore`). `settings_base`/`settings_core` unchanged |
| Paths (`config.py`)        | repo-relative                           | add-on's own `config.py`             | `python-server/anki_defs/config.py` + env overrides (`ANKI_DEFS_DATA_DIR`, `ANKI_DEFS_SHARED_DIR`, `ANKI_DEFS_WEB_DIR`)     |
| Bind / trust               | `0.0.0.0`, loopback + Tailscale trusted | same                                 | `127.0.0.1` only; **loopback NOT trusted** (every app on the phone shares loopback); token cookie set by the WebView host   |
| Platform value             | `web`                                   | `anki-addon`                         | `android`                                                                                                                   |

Nothing Android-side may call an AI or TTS provider: every paid call stays in
`services/gateway.py`, unchanged.

### Why each choice

- **Keyring backend, not a new secret path.** `settings_base` probes `keyring.get_keyring()` at
  import. If the bootstrap calls `keyring.set_keyring(AndroidKeystoreBackend())` before anything
  imports `anki_defs.services`, all of `settings_core` (merge order, consent fallback, masking)
  works unchanged. The secret logic stays in one implementation.
- **Same JSON settings store.** `services/settings.py` writes `CONFIG_DIR/settings.json`
  atomically and owner-only. On Android `CONFIG_DIR` is `filesDir/anki-defs`, which is
  app-private, so the store needs no Android adapter.
- **Env-overridable `config.py`** rather than a copied, sed-patched package (the add-on's
  approach). Chaquopy packages `anki_defs` as-is, and the Android bootstrap sets three env vars
  before importing it. The desktop gets the same defaults as today.
- **Loopback is untrusted on Android.** `request_guard.check_request` trusts any loopback peer.
  On a phone, any installed app with INTERNET permission can reach `127.0.0.1:<port>` and could
  spend money or read settings. So the Android app builds the app with `trust_loopback=False`
  (a new guard option), and the token rides in an `HttpOnly; SameSite=Strict` cookie that Kotlin
  sets in the WebView's `CookieManager` before the first load. The client needs no change.
- **Fixed port (28737).** The client keeps drafts, the route and per-viewer state in
  `localStorage`, which is keyed by origin. A random port would wipe that on every launch. If the
  port is taken, show an error screen. Do not fall back to another port.
- **Kotlin helper for the ContentProvider.** Iterating a `Cursor` from Python costs one JNI hop
  per cell. `AnkiDroidIo` (Kotlin) does one ContentProvider operation per method and returns
  JSON strings or primitive arrays. Python's `_Transport` maps those to the protocol shapes.
  Neither side makes decisions: the engine keeps all of them.
- **Back at the root screen calls `moveTaskToBack(true)`, not `finish()`.** This follows the "leaving
  never silently drops paid work" rule: the WebView, and any stream it holds, stays alive. Below
  the root, Back calls `webView.goBack()`. The client router keeps exactly the parent chain in
  history (`client/src/lib/router.ts`), and its leave guard runs on popstate.

## Verified facts and versions (checked 2026-11-30)

- **Chaquopy 17.2.0** (2026-10-26): Python 3.10–3.15, AGP 7.3–9.5, minSdk 24. 17.0 made pip
  `--only-binary` (pure-Python wheels are fine) and requires `buildPython` to match the app's
  Python major.minor. For 16 KB-page devices it recommends Python 3.13+. Chaquopy has been MIT
  licensed since 2022, so no license key. **Use Python 3.13.** The host has uv's
  `cpython-3.13.5` at `~/.local/share/uv/python/cpython-3.13.5-linux-x86_64-gnu/bin/python3.13`
  for `buildPython`; the system `python3` is 3.12 and will not do.
- **AGP 9.x**: built-in Kotlin (no `org.jetbrains.kotlin.android` plugin). 9.0 needs Gradle
  ≥ 9.1.0; 9.1 needs Gradle ≥ 9.3.1. AGP 9.0 maxes out at API 36.1; 9.1.1 supports up to 37.0.
  **Pick the newest AGP ≤ 9.5 that Chaquopy 17.2 lists**, with the Gradle version it requires.
- **Runtime deps are pure Python.** `uv export --no-dev --no-emit-project` gives httpx, httpcore,
  h11, anyio, idna, certifi, bottle, keyring, jaraco.\*, more-itertools. `cryptography`, `cffi`,
  `jeepney` and `secretstorage` carry `sys_platform == 'linux'`. On Python 3.13 Android,
  `sys.platform == "android"`, so they should drop out. **Unverified: whether Chaquopy's pip
  evaluates the marker that way.** If it does not, strip those lines from the generated
  requirements file (cryptography would need a binary wheel).
- **AnkiDroid API.** The permission is `com.ichi2.anki.permission.READ_WRITE_DATABASE`, a
  runtime permission. `<queries><package android:name="com.ichi2.anki"/></queries>` is required
  on Android 11+. Authority: `com.ichi2.anki.flashcards`. Checked against the `CardContentProvider.kt` source
  on `main`:
  - `notes` query: the `selection` is an **Anki search string**, run through `col.findNotes`
    with no limit and no sort. `notes_v2`: the selection is raw SQL on the notes table.
  - `notes/<id>` **delete is supported** (`col.removeNotes`). The bulk `notes` delete throws.
  - `models` insert needs `name`, `field_names` and `num_cards`, and reads `css` and `type`
    (`1` = cloze). **Templates are auto-generated**, so the real templates must be written
    afterwards with `models/<id>/templates/<ord>` update (name, question_format,
    answer_format) or `models/<id>/templates` insert.
  - `models/<id>` update accepts `name`, `css`, `type`, `deck_id` and `sort_field_index`.
  - `models/<id>/fields` insert adds a field (`field_name`), which covers `add_fields`.
  - `field_names` is **separated by `\x1f`**. The removed Kotlin app parsed it as JSON, which
    was a bug.
  - `media` insert takes `file_uri` (a content URI the app grants to AnkiDroid through a
    FileProvider) and `preferred_name` **without extension**. The extension comes from the MIME
    type. The stored name may be renamed to avoid overwriting different content. Our clip names
    are content hashes (`tts_providers.audio_filename`), so a rename should never happen. The
    transport checks the returned name and raises `RuntimeError` on a mismatch rather than
    writing a broken `[sound:]` reference.
  - Sync: start an Activity with action `com.ichi2.anki.DO_SYNC`. AnkiDroid errors on more than
    one sync per 5 minutes.
  - Permission enforcement: query, insert, update and delete all require the permission and throw
    `SecurityException` otherwise.
- **Prior art**: `git show a8eaa55^:android/...` (the word2anki app, removed in `a8eaa55`).
  `AnkiRepository.kt` and `FlashCardsContract.kt` show the provider calls and the
  permission-launcher flow. `MainActivity.kt` shows WebView setup. Reuse the constants. Do not
  reuse its JSON `field_names` parsing or its `catch (e: Exception)` swallowing.
- **Local toolchain**: SDK at `~/Android/Sdk` with `platforms/android-36.1`,
  `build-tools/36.1.0`, `platform-tools/adb`, `emulator`, and system image
  `android-36.1/google_apis_playstore/x86_64`. AVD `Medium_Phone_API_36.1` (x86_64, 2 GB RAM).
  Java 21. **No `cmdline-tools`** (no `sdkmanager`/`avdmanager`); AGP can auto-install missing
  components when the licenses are accepted. **No `gradle` on PATH**, but a cached
  `~/.gradle/wrapper/dists/gradle-9.0.0-bin/*/gradle-9.0.0/bin/gradle` can generate the wrapper.
  `adb` is not on PATH, so use `~/Android/Sdk/platform-tools/adb`.

**Unverified (check during the task named):**

- Chaquopy extracts non-`.py` data files of a package on first import, so `open()` relative
  paths work (A0.4/A0.5). Fallback: Kotlin copies assets to `filesDir` once per app version.
- Exact AGP DSL for `compileSdk` 36.1 (A0.2).
- The `notes_v2` SQL selection `id in (...)` works for batched `notes_info` (M3a).
- AnkiDroid accepts a `type=1` model insert whose auto-generated template has no `{{cloze:}}`,
  before we overwrite the template (M3c). If it does not, insert as type 0, write the templates,
  then update `type=1`.
- The `media` insert MIME→extension for `audio/mpeg` gives `.mp3` (M3b).
- `androidx.security:security-crypto` (EncryptedSharedPreferences) was deprecated in 2025.
  Plan: raw Android Keystore AES-GCM with ciphertext in SharedPreferences (M2).
- Android WebView has no Web Speech `speechSynthesis`. `client/src/lib/tts.ts` already guards
  `typeof speechSynthesis`. Server TTS is unaffected (P6).

## Code layout (new `android/` scope)

```
android/
  CLAUDE.md, DOCS/file-map.md, DOCS/emulator.md, PLANNING/   (agent docs for this scope)
  settings.gradle.kts, build.gradle.kts, gradle/libs.versions.toml, gradlew, gradle/wrapper/
  pyproject.toml            ruff + pyright + pytest for the Android Python (host-side)
  typings/java/__init__.pyi stub for Chaquopy's `java` module
  tests/                    host pytest with a fake `java` module
  app/build.gradle.kts      Chaquopy, staging tasks (python-server/anki_defs, shared/, client/dist)
  app/src/main/AndroidManifest.xml
  app/src/main/kotlin/<pkg>/
    AnkiDefsApp.kt          starts Python + the server once per process
    MainActivity.kt         WebView, Back, permission launcher, cookie, file chooser
    AnkiDroidIo.kt          ContentProvider I/O, one method per provider operation
    AnkiDroidContract.kt    URIs/columns (from the old FlashCardsContract.kt)
    SecretStore.kt          Keystore AES-GCM get/set/delete
  app/src/main/python/anki_defs_android/
    bootstrap.py            env + keyring backend, then build_app(..., "android", trust_loopback=False)
    anki_transport.py       `_Transport` (exact AnkiTransport methods) + `engine = AnkiEngine(...)`
    keystore_keyring.py     keyring backend over SecretStore
```

Generated, gitignored: `android/app/build/generated/python/` (a copy of
`python-server/anki_defs` plus the package `anki_defs_assets/{shared,web}`) and
`requirements.txt` from `uv export`.

### Kotlin ↔ Python interface (fixed up front so M3 and M4 can run in parallel)

`AnkiDroidIo` is a Kotlin `object` with `@JvmStatic` methods and no logic. It raises
`AnkiDroidUnavailable` (an `IllegalStateException` subclass) when AnkiDroid is missing, the
permission is denied, or a provider call returns null or throws `SecurityException`. Python
catches that one class and raises `RuntimeError`, which the engine already treats as "not
connected".

| Kotlin                                                                              | Returns                                                        | Used by `_Transport.`                                    |
| ----------------------------------------------------------------------------------- | -------------------------------------------------------------- | -------------------------------------------------------- |
| `isAvailable()`                                                                     | `Boolean` (installed and permission granted)                   | `is_connected`                                           |
| `decks()`                                                                           | JSON `[{"id":Long,"name":String}]`                             | `deck_names`, `add_note` (name→id)                       |
| `findNotes(query: String)`                                                          | `LongArray`                                                    | `find_notes`                                             |
| `notesByIds(ids: LongArray)`                                                        | JSON `[{"id","mid","tags","flds"}]` (`flds` raw `\x1f`-joined) | `notes_info`                                             |
| `models()`                                                                          | JSON `[{"id","name","fieldNames":[...],"css","type"}]`         | `model_names`, `field_names`, `notes_info`, `read_model` |
| `templates(mid: Long)`                                                              | JSON `[{"ord","name","qfmt","afmt"}]`                          | `read_model`, `write_templates_and_css`                  |
| `addNote(mid, deckId, flds: String, tags: String)`                                  | `Long` note id                                                 | `add_note`                                               |
| `deleteNote(id: Long)`                                                              | `Int` rows                                                     | `delete_notes`                                           |
| `addMedia(preferredName, mime, data: ByteArray)`                                    | `String` stored file name                                      | `store_media`                                            |
| `insertModel(name, fieldNames: Array<String>, css, type: Int, numCards: Int)`       | `Long` mid                                                     | `create_model`                                           |
| `updateTemplate(mid, ord, name, qfmt, afmt)` / `addTemplate(mid, name, qfmt, afmt)` | `Unit`                                                         | `create_model`, `write_templates_and_css`                |
| `updateModelCss(mid, css)` / `addField(mid, name)`                                  | `Unit`                                                         | `write_templates_and_css`, `create_model`, `add_fields`  |
| `requestSync()`                                                                     | `Unit` (starts the `DO_SYNC` Activity)                         | `sync`                                                   |

Anki search strings are built only in `headwords.py`, as today. No `deck:`, `is:new`, `rated:`,
`note:` or `tag:` literal may appear in `AnkiDroidIo.kt` or `anki_transport.py`; M4 extends
`test_thin_adapters.py` to check both.

## Phases and tasks

Conventions for every task:

- Worktree per agent (`PLANNING/team-workflow.md`). Each task's commit updates the docs in its
  scope (`android/DOCS/file-map.md`, this file's status lines).
- **Scope** is the set of files the task may change. Cross-scope needs go in the agent's output
  for the coordinator.
- Any python-server change must keep `npm run check:py` green. That covers both existing
  backends, because the add-on is built from the same `services/`; also run
  `cd anki-addon && uv run pytest tests/ -q`.
- `ADB=~/Android/Sdk/platform-tools/adb`. The emulator recipes are in `android/DOCS/emulator.md`
  (A0.1).
- **Paid calls in tasks**: only M9, P6 and P5 make paid calls, each with an explicit count. No
  task may script a loop of taps on lookup or "speak", or re-run a paid step to "check again"
  after an error; it stops and reports instead. The emulator uses a **separate low-limit
  OpenRouter key** that Ian enters himself (see Questions).

Models: **haiku** = mechanical and well specified; **sonnet** = needs judgment or debugging.

### Phase 0: smoke test (de-risk; nothing merged to `main` until Go)

Phase 0 work goes on branch `android/phase0`. Unfinished transport methods raise
`RuntimeError("not implemented on Android yet")`. `test_thin_adapters` is not extended until M4.

| id   | Task                                                    | Model  | Deps       | Parallel        |
| ---- | ------------------------------------------------------- | ------ | ---------- | --------------- |
| A0.1 | Emulator + AnkiDroid runbook                            | haiku  | –          | with A0.2, A0.3 |
| A0.2 | Gradle + Chaquopy skeleton                              | sonnet | –          | with A0.1, A0.3 |
| A0.3 | `config.py` env overrides                               | haiku  | –          | with A0.1, A0.2 |
| A0.4 | Stage Python, shared files, client, deps into the build | haiku  | A0.2       | –               |
| A0.5 | Bootstrap: Bottle serves inside the app                 | sonnet | A0.3, A0.4 | –               |
| A0.6 | WebView host loads the client                           | sonnet | A0.5       | with A0.7       |
| A0.7 | AnkiDroid permission + deck list through Python→Kotlin  | sonnet | A0.5, A0.1 | with A0.6       |
| A0.8 | Measure and write go/no-go                              | sonnet | A0.6, A0.7 | –               |

**A0.1 Emulator + AnkiDroid runbook** (haiku)

- Status: **done** (ffaa269). AnkiDroid 2.25.3 (x86_64 APK, sha256 checked) installed and
  onboarded; the collection is empty, so AnkiDroid's UI hides the Default deck (it still
  exists; A0.7 reads it through the provider). Script: `scripts/android-emulator.sh`
  [`--view` | `--stop` | `--status`].

- Scope: `scripts/android-emulator.sh` (new), `android/DOCS/emulator.md` (new).
- Do: write a script that starts the AVD headless
  (`emulator -avd Medium_Phone_API_36.1 -no-window -gpu host -no-audio -no-boot-anim -no-snapshot -cores 4 -memory 3072`;
  verified 2026-11-30 on Ian's machine: boots in ~18s on the AMD GPU. **Never** start it without `-no-window`:
  the emulator's own X11 window froze the desktop. `-gpu swiftshader_indirect` is the fallback),
  waits for `sys.boot_completed`, and is idempotent. A `--view` flag also opens scrcpy as a
  native Wayland window (`ADB=$ADB SDL_VIDEODRIVER=wayland ${SCRCPY:-scrcpy} --no-audio --max-size 1200`;
  Ian's copy is `~/.local/opt/scrcpy-linux-x86_64-v5.0.1/scrcpy`). Stop with `adb emu kill`, never
  `pkill -f qemu` (it matches the calling script). Download the latest AnkiDroid release APK
  (x86*64 or universal) from GitHub releases into the scratchpad, verify it against the
  release's published checksum if one exists, and `adb install -r`. Document recipes:
  `screencap -p` → `adb pull`, `input tap/text/keyevent`,
  `uiautomator dump` + grep for button bounds, `logcat -s python.stdout python.stderr AnkiDefs`,
  `pm grant <pkg> com.ichi2.anki.permission.READ_WRITE_DATABASE`, `adb forward tcp:28737 tcp:28737`,
  and Chrome DevTools: `adb forward tcp:9222 localabstract:webview_devtools_remote*<pid>`, then
`curl localhost:9222/json`. Open AnkiDroid once so it creates its collection (onboarding taps
  via uiautomator), and confirm the "Default" deck.
- Accept: `$ADB shell pm list packages | grep -x package:com.ichi2.anki`. A screenshot shows
  AnkiDroid's deck list with "Default".
- Must not touch: `python-server/`, `client/`, `anki-addon/`, `android/app/`.

**A0.2 Gradle + Chaquopy skeleton** (sonnet)

- **Status: done (2026-11-30).** AGP 9.5.3, Gradle 9.6.0, Chaquopy 17.2.0, Python 3.13;
  `assembleDebug` builds (~80 s cold), logcat shows `3.13.16 android`.

- Scope: `android/` except `android/app/src/main/python/` and `android/DOCS/emulator.md`.
- Do: create a Gradle project (Kotlin DSL, version catalog). Generate the wrapper with the
  cached `gradle-9.0.0/bin/gradle wrapper --gradle-version <what AGP needs>`. Use the newest AGP
  ≤ 9.5 that Chaquopy 17.2 supports, built-in Kotlin, Chaquopy `com.chaquo.python` 17.2.0,
  Python `"3.13"`, and `buildPython` set to uv's 3.13 path through a `local.properties` key (do
  not hardcode it in the tracked file). Set `abiFilters("arm64-v8a", "x86_64")`, minSdk 26,
  compileSdk/targetSdk 36(.1), and applicationId `com.ianhuntisaak.defs`, app name "Defs"
  (no "Anki" in the name; display name may change later). Add an empty `MainActivity` and an
  `android/.gitignore` (build/, .gradle/, local.properties, \*.apk). Add one Python file
  `hello.py` called from `MainActivity` that logs `sys.version` and `sys.platform`.
- Accept: `cd android && ./gradlew assembleDebug` succeeds. After install and launch, logcat
  shows `3.13.* android`.
- Must not touch: anything outside `android/`.

**A0.3 `config.py` env overrides** (haiku)

- Status: **done** (8676974). Constant names in code: `CONFIG_DIR`, `SHARED_DIR`, `CLIENT_DIST`
  (the web dir). Blank values count as unset. Documented in `DOCS/api-contract.md`.

- Scope: `python-server/anki_defs/config.py`, `python-server/tests/` (one new test file),
  `DOCS/api-contract.md` (env vars section, if one exists, else `python-server/DOCS/`).
- Do: `CONFIG_DIR` = `$ANKI_DEFS_DATA_DIR` or `~/.config/anki-defs`; `SHARED_DIR` =
  `$ANKI_DEFS_SHARED_DIR` or repo `shared/`; `CLIENT_DIST` = `$ANKI_DEFS_WEB_DIR` or repo
  `client/dist`. Derive the other paths from these as now. Test: with the env set, reloading
  `config` points every path under the override. With it unset, the paths are unchanged.
- Accept: `npm run check:py` passes and `cd anki-addon && uv run pytest tests/ -q` passes.
- Must not touch: `anki-addon/config.py` (the add-on keeps its own), any other module.

**A0.4 Stage Python, shared files, client and deps into the build** (haiku)

- Scope: `android/app/build.gradle.kts`, `android/build-logic/` if needed.
- Do: Gradle `Sync` tasks, wired before Chaquopy's merge:
  1. `python-server/anki_defs/**` (no `__pycache__`, no `main.py`/`__main__.py`, no
     `services/anki_connect.py`) → `build/generated/python/anki_defs/`;
  2. `shared/{prompts,languages,defaults,data}/*.json` →
     `build/generated/python/anki_defs_assets/shared/...`, plus an empty `__init__.py`;
  3. `client/dist/**` → `build/generated/python/anki_defs_assets/web/`. Run `npm run
build:client` first if `client/dist` is missing or older than `client/src` (an Exec task);
  4. `uv export --no-dev --no-hashes --no-emit-project --format requirements-txt` (in
     `python-server/`) → `build/generated/requirements.txt`, then Chaquopy
     `pip { install("-r", <that file>) }`.

  Add `build/generated/python` to Chaquopy's `python.srcDir`.

- Accept: `./gradlew assembleDebug` succeeds. The build log shows pip installing
  httpx/bottle/keyring and **not** `cryptography`/`cffi`. If they appear, filter `sys_platform ==
'linux'` lines and note it here. `unzip -l app/build/outputs/apk/debug/*.apk | grep -c
anki_defs_assets` > 0.
- Must not touch: `python-server/`, `shared/`, `client/` (read only).

**A0.5 Bootstrap: Bottle serves inside the app** (sonnet)

- Scope: `android/app/src/main/python/anki_defs_android/{__init__,bootstrap,anki_transport}.py`,
  `android/app/src/main/kotlin/<pkg>/AnkiDefsApp.kt`.
- Do: `bootstrap.start(data_dir, port) -> str` sets `ANKI_DEFS_DATA_DIR` (filesDir/anki-defs),
  `ANKI_DEFS_SHARED_DIR` and `ANKI_DEFS_WEB_DIR` (from `anki_defs_assets.__file__`). Only then
  does it import `anki_defs.services.web_app`. It runs `settings.run_startup_migrations()` and
  `api_token.ensure_token()`, then
  `build_app(engine, engine.word_cache, "android", web_dir)` and
  `make_threaded_server("127.0.0.1", port, app)` in a daemon thread, and returns `"ok"`.
  `anki_transport.py` holds `_Transport` with every protocol method; unimplemented ones raise
  `RuntimeError`. `AnkiDefsApp.onCreate` calls `Python.start(AndroidPlatform(this))` and
  `bootstrap.start` on a background thread.
- Accept: `$ADB forward tcp:28737 tcp:28737 && curl -s localhost:28737/api/health` returns
  JSON. `curl -s localhost:28737/api/platform` returns `{"platform": "android"}`. `curl -s
localhost:28737/ | grep -c '<div id="root"'` returns 1. `curl -s -o /dev/null -w '%{http_code}'
localhost:28737/api/settings` returns 200. Note in the output: `ls` of the data dir via
  `run-as <pkg>` shows `session.db`, `settings.json`.
- Must not touch: `python-server/` (if a change is needed, describe it).
- Cost: no AI routes exercised. Do not call `/api/chat*`, `/api/tts*` or `/api/photo*`.

**A0.6 WebView host loads the client** (sonnet)

- Scope: `android/app/src/main/kotlin/<pkg>/MainActivity.kt`, `res/`, `AndroidManifest.xml`
  (INTERNET, `android:usesCleartextTraffic` limited to 127.0.0.1 through a
  `network_security_config.xml`).
- Do: a splash view until `GET /api/health` answers (poll ≤ 15 s, 200 ms apart; this is free),
  then `loadUrl("http://127.0.0.1:28737/")`. Enable JavaScript and DOM storage, and
  `setWebContentsDebuggingEnabled(BuildConfig.DEBUG)`. Back: `goBack()` if `canGoBack()`,
  else `moveTaskToBack(true)`. `onRenderProcessGone`: recreate the WebView at most once per
  minute, never in a loop. Show a plain error view if the server never comes up.
- Accept: screenshot after launch shows the Chat screen. DevTools `/json` lists the page.
  `logcat -s chromium` shows no uncaught errors. Back from Settings returns to Chat. Back at Chat
  backgrounds the app (`dumpsys activity activities | grep mResumed` no longer shows it, and the
  process stays alive).
- Must not touch: `client/`, Python files.

**A0.7 AnkiDroid permission + deck list** (sonnet)

- Scope: `AnkiDroidContract.kt`, `AnkiDroidIo.kt` (only `isAvailable`, `decks`), `MainActivity.kt`
  (permission launcher only), `AndroidManifest.xml` (`uses-permission`, `<queries>`),
  `anki_transport.py` (`deck_names`, `is_connected`).
- Do: request the permission at first launch with `ActivityResultContracts.RequestPermission`.
  Python: `jclass("<pkg>.AnkiDroidIo")`; catch `AnkiDroidUnavailable` only and raise
  `RuntimeError`.
- Accept: clear the app's data, launch, and use uiautomator to tap "Allow" on the dialog.
  `curl -s localhost:28737/api/anki/decks` (with `adb forward`) contains `"Default"`.
  `/api/anki/status` returns `{"connected": true}`. After `pm revoke`, status is
  `connected:false`, the app does not crash, and logcat shows no traceback storm (the client's
  poll interval only).
- Must not touch: engine or `python-server/`.

**A0.8 Measure and write go/no-go** (sonnet)

- Scope: this file (a "Phase 0 results" section).
- Do and record: cold start from launch to the Chat screen (median of 3, emulator); APK size per
  ABI (`./gradlew assembleDebug` with each `abiFilters` alone); `dumpsys meminfo <pkg>` PSS
  at idle on Chat; one Bottle-thread → Kotlin → provider round trip time (`/api/anki/decks`,
  10 sequential curls, median).
- Accept: the section exists with numbers and a Go/No-go line for Ian.

**Go criterion (all must hold):**

1. `assembleDebug` is reproducible from a clean checkout with the documented commands.
2. `anki_defs` imports and Bottle serves on the device with **no change to shared code** beyond
   A0.3.
3. The WebView renders the client and its API calls succeed.
4. AnkiDroid's permission flow works, and the deck list comes through Python→Kotlin→provider from a
   Bottle request thread.
5. Cold start to the Chat screen is ≤ 6 s on the emulator (target; record the real phone later).
   The APK is ≤ 80 MB per ABI.

**No-go** if any of these fails after two focused debugging sessions. Typical causes: Chaquopy
cannot build with the local SDK/AGP, Java calls from Bottle threads crash or deadlock, `sqlite3`
or threading misbehaves, or startup is above 10 s.

**Fallbacks, in order:**

- **(B) Chaquopy + AnkiConnect Android.** The third-party "AnkiConnect Android" app serves the
  AnkiConnect HTTP API on the phone. The existing `anki_connect._Transport` would work unchanged,
  with no Kotlin transport. Unverified: which actions it supports (`createModel`,
  `updateModelTemplates` and `storeMediaFile` are the likely gaps). This applies only if the
  ContentProvider part fails while Python itself works.
- **(C) Kotlin rewrite.** Port the backend to Kotlin: gateway, breaker, prompts, engine,
  settings, Texts, around 40 modules. That is a **second implementation of every rule**, which
  the project forbids ("Shared fundamentals, thin adapters"). It is the drift the removed
  word2anki app (`a8eaa55`) suffered. Every cost-safety guard would need re-proving. Treat it as
  a separate project needing Ian's explicit decision, not a fallback an agent starts.
- **(D) Status quo.** The phone uses the desktop over Tailscale.

### Phase 1 (MVP): add a card from Chat on the phone

Merge `android/phase0` to `main` after Go. "Done" for the MVP: on the emulator, then on Ian's
phone, the app does all of the following with the desktop off:

- set the OpenRouter key and a language with a Chat deck;
- look up a word in Chat;
- add the card (the note type is auto-created);
- see the note in AnkiDroid;
- delete it again from the app.

| id  | Task                                                      | Model  | Deps            | Parallel              |
| --- | --------------------------------------------------------- | ------ | --------------- | --------------------- |
| M1  | Guard: `trust_loopback=False` + token cookie              | sonnet | –               | with M2, M3\*, M5, M7 |
| M2  | Keystore `SecretStore` + keyring backend                  | sonnet | A0.5            | with M1, M3\*         |
| M3a | `AnkiDroidIo` reads                                       | sonnet | A0.7            | with M3b, M3c, M4     |
| M3b | `AnkiDroidIo` note + media writes                         | sonnet | A0.7            | with M3a, M3c, M4     |
| M3c | `AnkiDroidIo` note types + sync                           | sonnet | A0.7            | with M3a, M3b, M4     |
| M4  | Python `_Transport` complete + adapter tests              | sonnet | interface above | with M3\*             |
| M5  | Android Python tooling (ruff/pyright/pytest, `java` stub) | haiku  | A0.5            | with M1–M4            |
| M6  | Bootstrap: secure startup, cookie, platform               | sonnet | M1, M2          | –                     |
| M7  | Gateway enforcement covers Android Python                 | haiku  | –               | with M1–M5            |
| M8  | Install script + phone run                                | haiku  | M6              | with M10              |
| M9  | End-to-end card on the emulator                           | sonnet | M3\*, M4, M6    | –                     |
| M10 | Docs: CLAUDE, file maps, INDEX, api-contract              | haiku  | M6              | with M8               |

**M1 Guard: untrusted loopback + token cookie** (sonnet)

- Scope: `python-server/anki_defs/services/{request_guard,web_app}.py`,
  `python-server/tests/test_services/test_request_guard.py` (+ a web_app test),
  `PLANNING/security-audit.md` (a short note).
- Do: add `trust_loopback: bool = True` to `check_request` and `build_app`. When it is False, a
  loopback peer is not trusted; the request needs the token from `Authorization: Bearer` or the
  `anki_defs_token` cookie (cookie accepted **only** when `trust_loopback` is False). Use
  `hmac.compare_digest` as now. `/api/auth/token` must not reveal the token to an
  unauthenticated loopback peer in this mode (the guard runs first; assert it in a test).
  Desktop and add-on behavior is byte-for-byte unchanged.
- Tests (one per rule): Android mode with loopback and no token → 401; with the right cookie →
  allowed; with a wrong cookie → 401; the cookie is ignored in desktop mode for a non-loopback
  peer; desktop loopback with no token is still allowed; `/api/auth/token` in Android mode
  without a token → 401.
- Accept: `npm run check:py`; `cd anki-addon && uv run pytest tests/ -q`;
  `uv run python ../scripts/export-api-contract.py --check` shows no drift.
- Must not touch: `android/`, `client/`, `anki-addon/`.

**M2 Keystore secrets** (sonnet)

- Scope: `SecretStore.kt`, `anki_defs_android/keystore_keyring.py`, `android/tests/`.
- Do: Kotlin `SecretStore` (`get(name): String?`, `set(name, value)`, `delete(name)`) using an
  Android Keystore AES-256-GCM key (`KeyGenParameterSpec`, no user auth) and ciphertext + IV in
  private SharedPreferences. Python `AndroidKeystoreBackend(keyring.backend.KeyringBackend)`
  with `priority = 10`, `get_password`/`set_password`/`delete_password` mapped by
  `service + "/" + username`. Raise `keyring.errors.PasswordDeleteError` when missing. Wrap
  Kotlin failures (`GeneralSecurityException` → `keyring.errors.KeyringError`). Do not install
  it here; M6 does. Host test with a fake `SecretStore` covering round trip and delete-missing.
- Accept: `cd android && uv run pytest tests/ -q`. On the emulator, after M6: save a dummy key
  (`sk-or-v1-TEST…`, not a real one) in Settings. `$ADB shell run-as <pkg> cat
files/anki-defs/settings.json | grep -c openRouterApiKey` returns 0. After a force-stop and
  relaunch, Settings shows the masked key `••••••••…TEST`.
- Must not touch: `python-server/` (`settings_base`/`settings_core` stay unchanged; if the
  probe needs a change, describe it).
- Data safety: never log values. A decryption failure (for example, a Keystore key lost after a
  restore) returns `None` and logs the field name only.

**M3a `AnkiDroidIo` reads** (sonnet)

- Scope: `AnkiDroidIo.kt`, `AnkiDroidContract.kt`.
- Do: `findNotes` (`notes` URI, projection `_id`, selection = the query as given), `notesByIds`
  (`notes_v2`, selection `id in (...)` in chunks of 500; if the provider rejects it, fall back
  to `notes/<id>` per id and note it), `models` (split `field_names` on `\x1f`), and `templates`.
  `Cursor.use {}` everywhere. Catch `SecurityException`, `IllegalArgumentException` and
  `SQLiteException` only, and rethrow as `AnkiDroidUnavailable` with the cause.
- Accept: a debug-only instrumented smoke (or a temporary curl to the A0.5 routes once M4
  lands) shows `/api/anki/models` lists AnkiDroid's stock models and
  `/api/anki/models/Basic/fields` returns `["Front","Back"]`.
- Must not touch: Python, `python-server/`.

**M3b `AnkiDroidIo` note + media writes** (sonnet)

- Scope: `AnkiDroidIo.kt` (its methods only), `res/xml/file_paths.xml`, manifest `<provider>`
  (FileProvider).
- Do: `addNote` (`mid`, `deckId`, `flds`, `tags` columns; return the id from the URI);
  `deleteNote` (`notes/<id>`); `addMedia`: write bytes to `cacheDir/media-out/<name>`, grant
  read on the FileProvider URI to `com.ichi2.anki`, insert `file_uri` + `preferred_name`
  (without extension), return the stored file name from the result URI, then delete the temp
  file.
- Accept: verified through M9. Standalone: the instrumented smoke adds and deletes one note
  in "Default".
- Must not touch: Python.

**M3c `AnkiDroidIo` note types + sync** (sonnet)

- Scope: `AnkiDroidIo.kt` (its methods only).
- Do: `insertModel`, `updateTemplate`, `addTemplate`, `updateModelCss`, `addField`, and
  `requestSync` (`Intent("com.ichi2.anki.DO_SYNC")` with `FLAG_ACTIVITY_NEW_TASK`). Confirm the
  cloze insert question in "Unverified".
- Accept: after M4/M9, the card add creates the `<prefix>-<lang>-vocab` model.
  `/api/anki/template-versions` (or the route `check_template_versions` serves) reports it
  current. Ian's question: does sync need to work in the MVP? If yes, after a sync tap,
  AnkiDroid's sync screen appears in a screenshot.
- Must not touch: Python.

**M4 Python `_Transport` complete** (sonnet)

- Scope: `anki_defs_android/anki_transport.py`, `android/tests/test_anki_transport.py`,
  `python-server/tests/test_services/test_thin_adapters.py` (add the Android transport to
  `ENGINES`, `bootstrap.py` to `SERVER_MODULES`, and scan `AnkiDroidIo.kt` with the same
  `_SEARCH_SYNTAX` substrings).
- Do: implement every `AnkiTransport` + `NoteTypeStore` method by delegating to the interface
  table. `notes_info` builds `{"noteId","modelName","tags","fields":{name:{"value","order"}}}`
  in input order, skipping missing ids (the add-on's shape). `add_note` maps deck name → id and
  orders fields by the model's `fieldNames`. `store_media` checks the returned name equals
  `filename`, else `RuntimeError`. `create_model` inserts with `numCards=len(templates)`, then
  `updateTemplate` per ord. Module-level `engine = AnkiEngine(_Transport(_io), get_settings)`.
  `_io` is typed by a `Protocol` of the Kotlin methods; the only untyped point is the `jclass`
  stub (M5).
- Tests (pure logic that can corrupt cards): field order in `add_note` when the model's order
  differs from the dict's; `notes_info` order, the missing-id skip and the `\x1f` split;
  `store_media` raises on a renamed file; `AnkiDroidUnavailable` → `RuntimeError`.
- Accept: `cd android && uv run pytest tests/ -q && uv run pyright && uv run ruff check .`;
  `npm run check:py` (the thin-adapter test now covers three transports).
- Must not touch: `anki_engine.py` and other shared services. If the engine needs something,
  report it.

**M5 Android Python tooling** (haiku)

- Scope: `android/pyproject.toml`, `android/typings/java/__init__.pyi`, `android/tests/conftest.py`
  (a fake `java` module in `sys.modules`), root `package.json` (`"check:android-py"` script;
  coordinator-approved exception), `.github/workflows/ci.yml` (a job running it, no Gradle).
- Do: mirror `anki-addon/pyproject.toml`. Python path includes `../python-server` so
  `anki_defs` imports resolve. ruff `target-version = "py313"`. pyright basic, `stubPath =
"typings"`.
- Accept: `npm run check:android-py` passes on the A0.5 code.
- Must not touch: `python-server/`.

**M6 Bootstrap: secure startup** (sonnet)

- Scope: `bootstrap.py`, `AnkiDefsApp.kt`, `MainActivity.kt` (cookie only).
- Do: the import order is env → `keyring.set_keyring(AndroidKeystoreBackend(...))` →
  `anki_defs` imports. Then `run_startup_migrations()`, `secure_files.sweep(files=[SETTINGS_FILE],
db_file=DB_FILE, private_dirs=[CONFIG_DIR/"backups", CONFIG_DIR/"files"])`,
  `api_token.ensure_token()`, and `build_app(..., "android", web_dir, trust_loopback=False)`.
  Return the token to Kotlin, which sets the cookie
  `anki_defs_token=<t>; Path=/; HttpOnly; SameSite=Strict` for `http://127.0.0.1:28737` and
  calls `CookieManager.flush()` before `loadUrl`. Install `log_redaction` on the root handlers
  (as `main.py` does). If this startup sequence is now a third copy of `main.run`/the add-on's
  `start_server`, **extract the shared part first**
  (`services/startup.py`, coordinator merges the python-server half) per "Extract before copying".
- Accept: from the host, with `adb forward`, `curl -s -o /dev/null -w '%{http_code}'
localhost:28737/api/settings` returns **401**. The app's WebView loads Settings fine (screenshot).
  `curl -H "Authorization: Bearer $(…token from run-as…)"` returns 200. The token never appears
  in `logcat -d | grep -c <last 8 chars>` (expect 0).
- Must not touch: `client/`.

**M7 Gateway enforcement covers Android Python** (haiku)

- Scope: `python-server/tests/test_services/test_gateway_enforcement.py`.
- Do: also scan `android/app/src/main/python/**/*.py`. No import of `providers`,
  `tts_providers`, `gateway`, `ai` or `httpx` is allowed there.
- Accept: `npm run check:py`. A temporary `import httpx` in `bootstrap.py` makes it fail (revert).

**M8 Install script + phone run** (haiku)

- Scope: `scripts/android-install.sh`, `android/DOCS/emulator.md` (phone section).
- Do: `./gradlew assembleDebug` + `adb -s <serial> install -r`, and print the device ABI. Ian
  enables USB debugging (or wireless debugging) and runs it.
- Accept: the script installs on the emulator. Ian confirms on the phone (cold start time
  recorded here).

**M9 End-to-end card on the emulator** (sonnet)

- Scope: none (a test pass). Fixes go back to the owning task's scope as a follow-up task.
- Precondition: Ian has entered a **low-limit** OpenRouter key in the emulator's Settings, and
  card audio is **off** for the first run.
- Do: Settings → Languages: add Bangla (or Spanish) with Chat deck "Default". In Chat, type
  one word and send: **exactly 1 paid call**. Add the vocab card. Check: `/api/anki/...`
  search shows the note; a screenshot of AnkiDroid's Browse shows it under the new note type;
  delete it from the app (the auto-generated tag guard); check it is gone. Then turn audio on
  and add a second word: **≤ 2 paid calls** (lookup + TTS). The note has `[sound:<hash>.mp3]`
  and AnkiDroid plays it. Look at the Usage dashboard; it must show exactly those calls.
- Cost: if any step fails, stop and report. No retries of a paid step. Total budget ≤ 3 paid
  calls.
- Accept: the screenshots and the usage numbers are in this file's "MVP results".

**M10 Docs** (haiku)

- Scope: `android/CLAUDE.md` (scope rules, build/test commands, the interface table pointer),
  `android/DOCS/file-map.md`, `DOCS/api-contract.md` (`/api/platform` gains `android`; the
  guard's Android mode), `PLANNING/INDEX.md` (component row "Android app"). The coordinator
  updates root `CLAUDE.md` (Architecture list, Network & Security: "on Android, loopback is
  untrusted; the token cookie").
- Accept: `npx prettier --check` on the changed Markdown.

### Phase 2: parity (each independent unless noted; all can run in parallel after M6)

| id  | Task                                                                      | Model  | Deps |
| --- | ------------------------------------------------------------------------- | ------ | ---- |
| P1  | File chooser: photo/PDF/audio upload (`onShowFileChooser`)                | sonnet | M6   |
| P2  | Camera capture for photos (TakePicture + FileProvider)                    | sonnet | P1   |
| P3  | Recording: `RECORD_AUDIO` + `onPermissionRequest` for `getUserMedia`      | sonnet | M6   |
| P4  | Reader performance: known words on a large deck                           | sonnet | M9   |
| P5  | Paid work while backgrounded                                              | sonnet | M9   |
| P6  | Audio playback + missing `speechSynthesis`                                | sonnet | M9   |
| P7  | Release build (signing, R8 keep rules for Chaquopy, versionCode from git) | haiku  | M8   |
| P8  | Platform UI branches (hide Tailscale/API-token prefs on Android)          | sonnet | M10  |
| P9  | Gradle build in CI (assembleDebug, no emulator)                           | haiku  | M5   |

- **P1** Scope: `MainActivity.kt`. Accept: in Reader → Photo, "Choose photo" opens the system
  picker; picking a pushed test JPEG (`adb push` to `/sdcard/Pictures`, then media scan) shows
  the crop step (screenshot); PDF pick shows the chapter picker. **Cost:** stop before "Read
  it"/"Make cards". `estimateOnly` screens are free; any paid confirm is Ian's.
- **P2** Scope: `MainActivity.kt`, `file_paths.xml`. Accept: "Take photo" opens the camera (the
  emulator's virtual scene) and the photo lands in the crop step.
- **P3** Scope: `MainActivity.kt`, manifest. Accept: the Reader AudioBar records 3 s and the clip
  appears on the page. A denied permission shows the client's own error, with no crash.
- **P4** Scope: `AnkiDroidIo.kt`, `anki_transport.py`. Import a ~5k-note `.apkg` fixture into
  AnkiDroid. Measure `/api/anki/known-words` (or the route behind `known_words`); target ≤ 3 s
  on the emulator. Tune the chunk size and the projection. **Cost:** the comprehensibility
  route may start a paid lemma-index build. Use only `estimateOnly`/`indexBuildCalls` and never
  confirm.
- **P5** Scope: `AnkiDefsApp.kt`, and maybe a `ForegroundService`. Question: does a 10-page photo
  read survive 60 s in the background? Measure with 1–2 pages (**≤ 2 paid calls**, Ian
  confirms in the UI). If Android kills it, add a foreground service while any SSE or paid route is
  open: a server-side in-flight counter exposed to Kotlin, not a client change. Usage must still
  be recorded for every call that ran.
- **P6** Scope: `MainActivity.kt` (`mediaPlaybackRequiresUserGesture`), no client change unless
  needed. Accept: the chat speaker button plays (≤ 1 paid TTS call), and a card's audio plays
  in AnkiDroid. Confirm the browser-voice option is hidden or harmless when `speechSynthesis` is
  absent. If a client change is needed, it is a separate client-scope task.
- **P7** Accept: `./gradlew assembleRelease` with a keystore from `~/.android/anki-defs.jks`
  (never committed). The release APK starts and serves (R8 must keep Chaquopy and
  `AnkiDroidIo`/`SecretStore`, which Python reaches through reflection).
- **P8** Scope: `client/` and the coordinator's `shared/` change if a `Platform` type is added.
  The client never calls `/api/platform` today (`grep -rn api/platform client/src`: no hits), so
  this adds the first caller. Decide with Ian which preferences to hide.
- **P9** Scope: `.github/workflows/ci.yml`. Accept: the CI job builds the debug APK.

Deferred until Ian asks: a share target / `PROCESS_TEXT` entry (the client has no receiver;
the old `sharedText` listener was dead and deleted), Android `TextToSpeech` as a free browser
voice, backup/restore of `session.db`.

## Cost-safety summary

- The Android code never imports a provider, `gateway`, `ai` or `httpx` (M7 enforces it). Kotlin
  has no network code except the WebView pointed at `127.0.0.1`.
- The breaker, work plans, `estimateOnly` and cancel events all live in the shared server and
  apply unchanged. Usage is recorded in `filesDir/anki-defs/session.db`.
- Host-side loops are banned: the health wait polls only `/api/health` (free), and the
  render-process recovery is capped at once a minute. No Kotlin code replays a request.
- Agents' paid calls are counted per task (M9 ≤ 3, P5 ≤ 2, P6 ≤ 1); everything else is free.
- The new risk is that another app on the phone spends the key over loopback. M1 + M6 close it,
  and M6's acceptance proves a token-less local request gets 401.

## Task count

Phase 0: 8 tasks (3 haiku, 5 sonnet). MVP: 12 tasks (4 haiku, 8 sonnet). Parity: 9 tasks
(2 haiku, 7 sonnet). Total 29.

## Questions for Ian

Answered 2026-11-30:

1. **Phone**: Pixel 7a (Tensor G2, arm64-v8a, 4 KB pages). `abiFilters("arm64-v8a", "x86_64")`
   (phone + emulator). The app itself targets minSdk 26 (Android 8+); the ABI list only decides
   which compiled CPython copies the APK carries.
2. **applicationId / name**: `com.ianhuntisaak.defs`, display name "Defs" for now (Ian avoids
   "Anki" in the name). Debug build is enough for the MVP.

Still open (needed by Phase 1, not Phase 0):

3. **Emulator API key**: will you create a separate low-limit OpenRouter key for agent testing
   and enter it yourself? Agents should not handle your main key.
4. **Sync in the MVP**: should the app's Sync button trigger AnkiDroid's sync (M3c), or leave
   it to AnkiDroid?
5. **Backgrounding**: may the app show a foreground-service notification while a long paid job
   (photo/PDF reading) runs (P5)?
6. **Backup**: `allowBackup=false` (planned; Keystore keys do not survive restore anyway), or
   back up `session.db` and Texts?
