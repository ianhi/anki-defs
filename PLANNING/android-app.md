# Android app: a native Kotlin backend on the phone

Status: **Phase 1 and Phase 2 done; the signed release `0.1.894-6cf7daa` runs on Ian's Pixel (2026-12-12).** See "Start here".

## Start here (handoff for the next coordinator)

**Handoff 2026-12-12 (end of the fourth session).** Branch `android/phase-d` and `main` are both
at the same pushed commit (Ian approved fast-forwarding `main`, 2026-12-12; ask again before the
next push of `main`). Tree clean, no workers or worktrees. Checks green on the last code commit
`515f918`: `npm run check` (162 tests); `check:android`, `check:py` and `:app:lintDebug` green at
`45447bf` (later commits change only the client and docs).

**On Ian's Pixel 7a: the signed release `0.1.894-6cf7daa`** (installed 2026-12-12 over `0.1.890`,
data kept; started clean, logcat quiet). What this session shipped:

- **The select-text popup** ([android-popup-lookup.md](android-popup-lookup.md), "Status"):
  "Defs" in any app's selection menu (under ⋮ in Chrome), or **Share → Defs**. A single word is
  looked up on open (1 call); a sentence opens with no call: tap words to choose them, then
  "Look up N words · 1 AI call", or "Whole sentence · 1 AI call". Paid check on the emulator
  passed (3 calls, Add into AnkiDroid, close mid-stream, idle 2 min); Ian's lookups on the phone
  work. An app can't raise its place in the selection menu (`android:priority` is ignored for
  non-system apps).
- **Reader:** "Add photos / Add text" at the end of a notes Text's last page; Back from add and
  edit returns to the reading (`/reader/read/{paste,photo}`); "Highlight unknown" checks a page
  only on a tap, with the opt-in "Every new page by itself" (stories still check themselves).

**Next agent, in order** (Ian, 2026-12-12):

1. The Android items 2–4 below: the voice menu (hold a speaker), the app icon, pages vs.
   continuous text in the Reader.
2. Plan **with Ian** an agent that works on his deck (find notes that ought to be deleted, refresh
   audio, …). Open, to decide together: the app never deletes notes today (no route can, tests
   enforce it), so may the agent only propose deletions, or delete after a confirm? Any audio
   refresh is bulk paid work: estimate and confirm, `work_plan`.
3. Later: romanized (Latin-script) Bangla in Chat and the popup; the bigger ideas in
   [INDEX.md](INDEX.md) (card sentence trim, reading stats, graded stories).

**Setup notes.** The release key is `~/.config/anki-defs/release.jks` (passwords in
`~/.gradle/gradle.properties`, both mode 600; Ian keeps the backup); every Pixel update is
`scripts/android-install.sh --release -s 3B161JEHN05294`, after `--release-check` on the emulator
and the checklist below. The emulator (`emulator-5554`, headless; show it to Ian with scrcpy,
memory `android_emulator_headless`) runs the debug build with **a fresh low-limit key Ian entered
2026-12-12** (usage at 20 requests after this session's checks), spoken audio off, Chrome for
the popup; `/sdcard/Pictures` holds four 12 MP test photos (`defs-*.jpg`). AnkiDroid there holds
old test notes (ভাত, সকাল "test") plus the `সকাল` "morning" note this session added.
`com.ianhuntisaak.defs.check` (the minified check build) shares port 28737 with the debug app:
only one runs at a time. The shell can't query AnkiDroid's provider; check notes through
`POST /api/anki/search` with the debug token (`run-as com.ianhuntisaak.defs cat
files/anki-defs/debug-token`).

**Done this session (2026-12-12, second):** the free phone voice (item 1 below); 10 client
tests that had been failing since `1d14b5e` fixed (their `useAnki` mocks lacked `usePlatform`;
among them the Reader's paid-call guards), and `npm run check` now runs vitest so that cannot
slip again; the Reader's translation prompt transliterates names (Ian saw ফটিকদা rendered as
"Fatuk-da"; a model slip on names, now a prompt rule; an already translated page keeps its old
text until it is translated again, which is a paid tap). For a minified build, R8's
`mapping.txt` shows whether the bridge survived: `PhoneSpeech.onPostMessage` is inlined into
androidx's adapter and `WebMessageListenerBoundaryInterface` keeps its name.

**Debugging on the Pixel (Ian keeps USB debugging on for the next agent).** Serial
`3B161JEHN05294`, over USB (`adb devices` shows it; if it says `unauthorized`, ask Ian to accept the
prompt on the phone). The release build is not debuggable: `run-as` is refused, so the app's files
(`diagnostics.log`, `session.db`, the token) cannot be read from the host, and no API curl works
without the token. What works: `adb -s 3B161JEHN05294 logcat -s AnkiDefs` (the app's own lines:
chooser and photo timings, server failures; the page's `console.info` lines are under `chromium`),
screenshots (`adb exec-out screencap -p`), `uiautomator dump`, and `dumpsys package` for the
installed version. For the full picture ask Ian to tap Settings, Debug, "Share debug report" (it
holds `diagnostics.log` plus the app's logcat, redacted). Only look and read on the phone: no taps
that spend money or write to AnkiDroid, never clear data or uninstall; reproduce on the emulator
and fix there.

**Done the session before (2026-12-12, first):** security audit fixes (`//api` paths now need the token; a
template update writes only the app's own note types), Gradle dependency and wrapper checksums,
"Open Android settings" for refused permissions, the debug report (Settings, Debug), dark mode
following the phone, a saved-key hint, native photo shrinking (`PhotoShrinker`, ~0.15 s for 12 MP;
the page no longer re-encodes those), multi-photo gallery picks (all arrive), photo tiles in a
wrapping grid, and an up-front dollar estimate on a story's Play all (`_ttsEffective.pricePerChar`,
both backends). Findings that were not bugs: "koto" (কত) is in no note as a headword, only inside
sentences, so Chat rightly offered it as new; the key was saved, the masked field just looked empty.

**Ian's requests, in order (the popup, 5, goes first):**

1. **Free on-device speech, on by default: done 2026-12-12; on the Pixel since `0.1.884`.**
   `PhoneSpeech.kt` speaks with Android's TextToSpeech behind an `androidx.webkit` message listener
   scoped to our origin (`android-host.json` `speechBridge`); `lib/tts.ts` uses it where
   `speechSynthesis` is missing, so speakers show on the phone with the AI voice off. Play all
   and story paragraphs speak with the device voice when no server voice is set (free, no
   confirm; `useStoryAudio.test.ts` guards that it never calls `/api/tts/speak`). Preferences
   shows "Phone voice" with "Open text-to-speech settings" (where Ian adds the Bengali voice if
   the Pixel lacks it). Checked on the emulator: Bengali spoke (`ended` after 2.3 s), Stop
   answers `interrupted`, an unknown language answers an error naming the settings, Play all ran
   both paragraphs with `/api/session/usage` unchanged. On the Pixel, check that Google's
   engine has a Bengali voice installed.
2. **Press and hold a speaker to choose the voice** (Ian's idea): a hold opens a small menu, "Phone
   voice · free" and, when set up, "AI voice · <model> · about $X" (from `pricePerChar`); a tap
   on an entry plays once and remembers the choice for that language. The hold itself never
   starts a paid call (test that, per the root CLAUDE.md test rules).
3. **App icon**: still Android's default. Ian has not given a direction; keep it generic, no
   "Anki" in name or art.
4. **Reader pages vs. continuous text**: Ian finds "per page" the wrong unit when reading or
   listening (a sentence can cross photos). Asked, not answered: one continuous scroll across
   pages, following along by sentence, or both. Adding pages: Ian found it hard to find
   (2026-12-12); "Add photos / Add text" now end the last page; ask whether more is wanted
   (keep-shooting camera, two pages per shot).
5. **Look up selected text from any app: on the Pixel since 2026-12-12**,
   [android-popup-lookup.md](android-popup-lookup.md).
6. Older follow-ups: story new words without a gloss (inflected forms); ideas from Ian ("same
   meaning?" judgment inside the lookup call; cache `relemmatize` in the lemma index).
7. Push after every merge; regular quality passes (Ian's rule).

History (2026-12-05 to 12-12, short): every Phase 2 area is done and route parity is frozen; area 9
(foreground service for SSE jobs), 11 (signed, minified release, `releaseCheck`), 12
(`npm run dev:android`). Notes from first Pixel use: a camera photo took ~10 s to show (on-device
JS compression with no feedback; fixed as above, with timing lines in the debug report to confirm
on the Pixel); a multi-pick kept only the first photo because `FileChooserParams.parseResult`
ignores `ClipData`.

Rules learned: OpenCode workers started in the same second race (stagger by ~20 s); the app is
frozen by Android shortly after it leaves the screen unless a job runs, so curl from the host hangs
then (open the app first); Android protects the "previous app" from freezing for about a minute,
so a freeze test switches to another app first; in the WebView, `browser-image-compression` can
stall for many seconds with the CPU idle, so do image work natively.

**Before anything goes on Ian's phone (M15 and every later install): be extremely careful.**
The Pixel holds Ian's real AnkiDroid collection and his real key. The emulator is the place to find
problems; the phone only confirms. Do every step, and stop and ask Ian at any doubt:

1. Tree clean, the commit pushed, and every check green with exit codes read: `npm run check`,
   `npm run check:py`, `npm run check:android`, `cd android && ./gradlew :app:lintDebug`, add-on
   ruff + pytest.
2. The exact same commit installed on the emulator first: cold start, `adb logcat -s AnkiDefs`
   with no crash or stack trace, every route the change touches curled (token from `run-as`), and
   the screens it touches looked at in the WebView (screenshots).
3. Cost: `/api/session/usage` read before and after the emulator run; it rose by exactly the paid
   calls you chose to make. Leave the app idle 2 minutes, read it again: no change (no loop, no
   retry). The breaker status is closed.
4. Collection safety: diff every write path the change touches (transport, engine, note-type
   sync); the no-delete guards pass; nothing writes to a note type that is not `anki-defs-…`.
   Ask Ian to make an AnkiDroid backup (Settings, Backup) before the first install of a build
   that writes to the collection, and say which writes it makes.
5. Install with `scripts/android-install.sh -s <pixel serial>` only after Ian says the phone is
   connected and ready. Never clear app data, uninstall or touch AnkiDroid on the phone. Ian
   enters the key himself; never type, read or log it.
6. On the phone: start the app and read logcat, check `/api/anki/status` and the decks, and do
   free actions only. Any paid action is Ian's tap, one at a time. Afterwards, check usage again.
7. Write down what was checked, with the commit, in "MVP results" (or the area's notes).

Rules learned this session: never add commit attribution trailers (tell workers too); install on
the emulator before merging anything that touches startup or error handling; check exit codes,
never `| tail` a check.

### State in one screen

| Area                  | State                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| --------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Phase 0′ (K0.1–K0.7)  | Done. The APK runs a Ktor server on `127.0.0.1:28737`, serves the client in a WebView, lists AnkiDroid decks. Routes live: `/api/health`, `/api/platform`, `/api/anki/decks`, `/api/anki/status` (verified on the emulator 2026-12-01).                                                                                                                                                                                                                              |
| Phase D (anti-drift)  | Done: D1–D10, fixture sets D3a–D3g. 742 fixture cases, the fresh-DB schema dump (`shared/schema/*.sql`), 6 route scenarios (`shared/conformance/routes/`), port map, route parity, enforcement rules, CI job.                                                                                                                                                                                                                                                        |
| Kotlin ported         | Phase 1 core (2026-12-01): shared snapshot + model registry (M1), settings (M2a), language resolution (M2c), database + session/usage stores (M3), breaker (M4), gateway + OpenRouter (M5), prompts (M6), cards + note types (M7), Anki engine + word cache (M8), route-scenario harness (M10), Keystore secrets (M2b). `Backend.kt` is the composition root; `ServerDeps` carries it. 23 fixture functions and 17 routes still pending (Phase 2 areas; 2026-12-04). |
| Idiomatic-Kotlin rule | In force (Ian, 2026-12-01): see "Shared acceptance for every `:core` port task" and the decision log. Existing Kotlin was cleaned to it. Phase 1 task texts state behavior, with Python as the reference.                                                                                                                                                                                                                                                            |
| Python side           | `ruff format`-clean; pure pytests moved into fixtures; fixtures name only public functions.                                                                                                                                                                                                                                                                                                                                                                          |

### Decisions already made for Phase 1 (don't let workers re-decide them)

- **Clock:** `kotlin.time.Clock` (stable on the pinned Kotlin 2.4.21; checked 2026-12-01),
  injected; tests use a settable fake. Never `System.currentTimeMillis()` in logic.
- **Meter:** `cost/Meter.kt` (`Meter.Ai` / `Meter.Tts`, `wire` = `"ai"`/`"tts"`) is the one enum
  for the breaker, usage rows and the gateway.
- **Breaker seed input** is the breaker's own small type (meter, age in seconds, cost USD), as
  Python's `seed`. M3 returns typed usage rows; M5 adapts one to the other. M3 and M4 therefore
  never import each other.
- **Language resolution is split** so M1 and M2a stay parallel: M1 owns the shared snapshot,
  the model registry and typed language _files_; M2a owns `Settings` and the settings-only
  language rules (`code_for_deck`, `custom_language`, `primary_language_code`, `chat_deck`);
  **M2c** joins them (deck or code → language definition) after both.

### Next: Phase 1 in waves

Each worker gets the "Worker brief for port tasks" (end of this file) plus its task text. One
task per worktree, one commit per task, reviewed and merged by you before its dependents start.

1. **Wave 1** (M1, M2a, M3, M4) and **wave 2** (M2c, M5, M6, M7, M8, M10): done and merged
   2026-12-01. M2b (Keystore) and the `Backend` composition root were done by the coordinator
   (the engine's new constructor had broken `:app`; `check:android` now also compiles `:app`).
2. **Wave 3:** M11, M12, M13 (routes; launched 2026-12-01), then M14 (guard), M9a/b/c (`:app`,
   emulator, one at a time: all edit `AnkiDroidTransport.kt`), then M15–M17. M2b's settings
   acceptance (key never in `settings.json`, masked after relaunch) runs once M11 lands.
3. Every route task may add scenarios under `shared/conformance/routes/`, Python-first.

The worker preamble used this session is in the job's tmp dir; its content is "Worker brief for
port tasks" below plus: Ian's words "idiomatic clear good kotlin", machine etiquette (shared
16 GB, never `./gradlew --stop`), and keep edits to `Registry.kt`/pending/port-map minimal.

Before briefing a task, add any fixture function it needs that doesn't exist yet (candidates:
`prompt_builder.render_user_template`, `tts.resolve_provider` / `effective_providers` /
`get_voices`, `language_resolver.get_language_for_deck` for M2c, `ai.parse_names`). Add them
Python-first with `scripts/conformance.py --write`, register them (below), then brief.

**Review checklist for every port** (run it yourself, don't trust the report):

- `git log -1` in the worktree first: agent worktrees start from an old commit; the brief
  tells the worker to `git merge --ff-only main`, and **you must fast-forward `main` after
  every merge** (forgetting this once sent three workers off an old base).
- `npm run check:android` and `npm run check:py` green; the pending list only shrank, and by
  exactly the task's functions.
- Read the Kotlin against the idiomatic rule: typed models, no `Map<String, Any?>`/`JsonObject`
  through `:core`, enums/sealed types, Kotlin names, no grab-bag `object`, no broad catch,
  injected `Clock`. A port that passes fixtures but mirrors Python fails review: send it back.
- Cost-safety tasks (M4, M5, M13): read every path to a provider yourself.
- Anything that changes `:app` or server startup: install on the emulator and curl the routes
  (`android/DOCS/emulator.md`).

**Registering a new fixture set** after merging it: add each new file to its module's `fixtures`
in `port-map.json` and its function to `conformance-pending.json` (sorted), then Prettier both
(`npx prettier --write`, not chained after a failing `--check`).

### History of this session (2026-12-01), for context

- Merged D3e (settings/guard/resolver/redaction fixtures), D3f (graded story/TTS/limits/helpers;
  OpenCode `kimi-k3.1-pro`, good quality, check Prettier on its output), D5 (shared DDL; a copy
  of Ian's real session DB migrated cleanly), D6 (route scenarios).
- Fixed: 85de1a2 long story paragraphs lost closing quotes at TTS split points (found by D3f).
  Earlier: 4bb7af4 usage without token counts was a silent $0.
- Ian reversed "mirror Python's structure": ports are idiomatic Kotlin, equal or better
  behavior; a Python quirk Kotlin would beat is fixed in Python and the fixture together.
- Cleanup: existing Kotlin made idiomatic (typed responses, `normalizeWord` top-level, sealed
  test outcomes); `GestureBackNavigation` lint explained and suppressed (Android 13+ uses
  `OnBackInvokedDispatcher`); `ruff format` on python-server and the add-on; 97 pure pytests
  deleted as fixture duplicates or moved into fixtures (+14 cases).
- Left out of fixtures as not pure: `SettingsService`, the file-backed parts of
  `language_resolver`, `_helpers.require_confirmation` (sets Bottle's status),
  `lemma_index.language_code(None)`, `graded_story.code_new_words` (database). Route scenarios
  cover them later.

**Open findings for Ian** (all in `PLANNING/next-steps.md`, low priority, none blocks Phase 1):
cloze blanking with a stray `*` (also in `tts.spoken_text`); empty-word textbook match; the
breaker banner never shows a TTS trip; plan usage can read 400/300 after a restart; the TTS
character limit is 99,999; list-of-parts content and a 200 reply with an error body read as empty
text; redaction misses a bare `Bearer` token and `?apikey=`; IPv6 Tailscale peers need the
token; `strip_article` reads only 20 particles. Each fix changes a fixture and both backends.

**Ian's test key:** not entered yet. When M2a/M2b/M11 land, he types it into the app's Settings
on the emulator. Never in `.env` (the desktop server loads `.env` and the key would override his
real one). Agents never type, read or log a key.

**Emulator.** Use `scripts/android-emulator.sh` to start it **headless**; `--view` opens a
scrcpy window, and there are also `--status` and `--stop`.

- **Never start the emulator without `-no-window`**: its own window froze Ian's desktop.
- Stop it with `adb emu kill` (`--stop`), never `pkill -f qemu`.
- Recipes (screenshot, tap, uiautomator, logcat, port forward, DevTools):
  `android/DOCS/emulator.md`.
- `adb` is at `~/Android/Sdk/platform-tools/adb`.
- AnkiDroid 2.25.3 is already installed and onboarded.
- Only the coordinator starts or stops it; workers install and launch only the app.

**What to do first.**

1. Read root `CLAUDE.md`, `PLANNING/team-workflow.md`, `android/CLAUDE.md` and this file's "Fixed
   vs guidance".
2. `git status` (clean), `git log --oneline -5`, `git worktree list` (only the stale
   `agent-a14eb9…` worktree from 2026-11-14 should exist; it belongs to old reader work, leave
   it).
3. Start wave 1 per "Next" above.

**Coordinator lessons from the first session (2026-11-30).**

- **Check each worktree's base.** Agent worktrees were created from an older `main` commit, not
  from `android/phase0`, so one agent could not find this file. Tell every agent to run
  `git merge --ff-only android/phase0` (or the branch you are on) first, or check `git log -1`
  in its worktree before it starts.
- **One emulator, many agents.** Agents may install and launch only their own package. Only the
  coordinator starts or stops the emulator.
- **Gradle daemons are shared.** `./gradlew --stop` stops every agent's daemon. Agents build with
  `--no-daemon` or leave daemons running; the coordinator stops them at the end of a session.
- **Check what is staged before every commit** (`git diff --cached --stat`): `git rm` stages at
  once, and a deletion meant for one task once landed in an unrelated commit (2026-11-30).
- **`scripts/build-addon.sh` rewrites Ian's dev install** (copies instead of symlinks). After
  running it, run `scripts/install-dev.sh`.
- **Ask before writing to AnkiDroid's collection** unless the task says so (an agent rightly
  refused to add test cards on its own). Writing test notes on the emulator is fine when a task
  states it.

**Branches.** `android/phase0` should not live long: Ian keeps using the desktop on `main`.
Merge it to `main` once Phase 0′ passes (the app id, the emulator script and the Gradle project
are harmless on `main`). Phase D tasks change `python-server/` and `shared/`; branch them from
`main` and merge them to `main` one at a time, so the desktop app never waits on Android work.

**Where things are.**

- Open questions for Ian: "Questions for Ian" at the end of this file.
- Decisions so far: "Decision log", which you append to.
- Task status: the status line under each task.

## Fixed vs guidance

**Fixed.** Changing any of these needs Ian:

- A **native Kotlin backend** in the APK (no Chaquopy, no embedded Python), serving the **same HTTP
  API** (`shared/api-routes.json`) and SSE events (`shared/events.ts`) on `127.0.0.1:28737`.
- The **client is unchanged** except for deliberate platform branches inside a component.
- Python (python-server + add-on) and Kotlin are the **only** two implementations.
- The **cost-safety rules** ("Cost safety port"):
  - one gateway;
  - the breaker with the Python thresholds;
  - no auto-retry;
  - the `circuit_open` event and the 429 `{error, notice}`;
  - estimate and confirm before fanning out;
  - a started call is always recorded;
  - counted paid calls per task;
  - a separate low-limit key that only Ian enters.
- **Loopback is untrusted**: the token is required on every `/api/*` request. The port is fixed,
  with no fallback.
- The **anti-drift mechanisms** ("Anti-drift" items 1–8). Their file formats are guidance; their
  existence and their "fail on drift" behavior are fixed.
- The **emulator safety rules** (headless only; `adb emu kill`).
- AnkiDroid only through its ContentProvider. Transports make no decisions and contain no search
  syntax.
- Back behavior: `goBack()` below the root, `moveTaskToBack` at the root.

**Guidance.** Agents may change these when they find a better way:

- library picks and versions;
- module and package layout;
- file names;
- the task breakdown, order and models;
- the fixture and scenario formats;
- which modules get fixtures versus scenarios;
- the parity order.

Record each change in the "Decision log" and update the affected sections in the same commit. Do
not silently diverge from this file.

## Decision (Ian, 2026-11-30)

The Android app gets a **native Kotlin backend**. Chaquopy is dropped. Development becomes
**Android-first**. The desktop python-server and the Anki add-on stay and keep getting features;
most new features are expected to be frontend-only.

The project has two backend implementations now, Python and Kotlin, and Ian accepts that. It is a
**sanctioned exception** to the CLAUDE.md rule "Shared fundamentals, thin adapters". The add-on
and the python-server still share one Python implementation. Kotlin is the only second copy, and
the plan prevents drift **mechanically**, not with good intentions (see "Anti-drift").

Why native Kotlin instead of Chaquopy: Ian chose a phone-first app that is not tied to a CPython
runtime inside the APK. That removes JNI hops on every ContentProvider cell, the reflection-based
Python↔Kotlin boundary, the pip/ABI build constraints and the startup cost of an embedded
interpreter. The price is a second implementation of every rule, paid for with fixtures.

### Phase 0 history (Chaquopy, short)

- **A0.1 Emulator + AnkiDroid runbook: done** (ffaa269). Still used:
  `scripts/android-emulator.sh`, `android/DOCS/emulator.md`.
- **A0.2 Gradle + Chaquopy skeleton: done** (0ce2096). AGP 9.5.3, Gradle 9.6.0, built-in Kotlin,
  compileSdk 36.1, app id `com.ianhuntisaak.defs`, label "Defs". It built and ran Python 3.13 on
  the emulator. **To be converted** (K0.2): the Chaquopy plugin, `hello.py` and `buildPython` go;
  the Gradle project, wrapper, ids and manifest stay.
- **A0.3 `config.py` env overrides: done** (8676974). **To be reverted** (K0.1). Nothing will
  read `ANKI_DEFS_DATA_DIR`, `ANKI_DEFS_SHARED_DIR` or `ANKI_DEFS_WEB_DIR`, and per "no shims"
  unused code goes.
- A0.4–A0.8 (staging Python, bootstrap, Python→Kotlin transport, Chaquopy go/no-go): **dropped**.

## Architecture

```
WebView (client/dist, unchanged)  ──HTTP──▶  Ktor CIO on 127.0.0.1:28737 (in the app process)
                                                 │  same API as shared/api-routes.json
                                                 ├─ core: guard, routes, gateway, breaker, stores …
                                                 ├─ SQLite (bundled driver) in filesDir/anki-defs/
                                                 ├─ OkHttp ──▶ OpenRouter / TTS (gateway only)
                                                 └─ AnkiTransport ──▶ AnkiDroid ContentProvider
```

The React client is unchanged except for deliberate platform branches (`/api/platform` returns
`"android"`). The Kotlin server implements the **same HTTP API**, the same SSE events
(`shared/events.ts`) and the same SQLite schema as the Python server.

### Gradle modules

| Module  | Plugin                                      | Contents                                                                                                           | Tests                                                         |
| ------- | ------------------------------------------- | ------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------- |
| `:core` | `org.jetbrains.kotlin.jvm` + serialization  | All backend logic and the Ktor routes; interfaces for platform I/O (`AnkiTransport`, `SecretStore`, `AssetSource`) | JVM JUnit: conformance fixtures, route scenarios, enforcement |
| `:app`  | `com.android.application` (built-in Kotlin) | `DefsApp` (starts the server), `MainActivity` (WebView), `AnkiDroidTransport`, `KeystoreSecretStore`, assets       | Emulator checks (adb/curl/screenshot); no logic to unit-test  |

`:core` is pure JVM so every rule is tested in seconds with `./gradlew :core:test`, with no
emulator. `:app` is thin I/O, the Kotlin equivalent of the Python transports.

Package layout in `:core` (`com.ianhuntisaak.defs.core`). The layout is a Kotlin design, not a
copy of the Python modules: a Python module may become several files, or share one with another,
and `shared/conformance/port-map.json` lists whichever Kotlin files cover each Python module.
Ports are idiomatic Kotlin (see "Shared acceptance for every `:core` port task"). The sketch
below is a starting point for the areas, not a list of files to create. Names are what a Kotlin
developer would pick (types over `shared_files`-style module names). The enforcement rules name
`Gateway.kt`, `Headwords.kt` and `Sse.kt`; a worker who splits or renames one updates the
matching rule in `enforcement/` in the same commit, and the rule's meaning stays the same.

```
shared/      shared data snapshot (prompts, languages, models.json …), model registry, language resolution
settings/    typed Settings model + merge, JSON-file store, SecretStore (interface)
db/          Database (bundled SQLite, shared DDL), session store, Texts store and files
cost/        AiCircuit, Gateway, usage and pricing
ai/          typed AI calls, providers/OpenRouter   ← only the gateway imports providers
tts/         speech helpers, providers/{OpenRouterTts,GoogleTts,KurdishTts} ← only the gateway imports
anki/        AnkiTransport, NoteTypeStore, the Anki engine, Headwords, note types and their sync,
             word cache
reader/      known-word check, lemma index, graded story
prompts/     prompt building
cards/       card extraction
server/      buildServer (the ONE app builder), request guard, Sse, errors,
             routes/{Common,Anki,Chat,Settings,Session,Usage,Texts,Photo,Pdf,Tts,Story,Translate,…}
```

### Library choices

| Concern     | Choice                                                                                 | Why                                                                                                                                                                                                                                                                                                                                                                                                                  |
| ----------- | -------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| HTTP server | **Ktor 3.6.1, CIO engine** (`ktor-server-core`, `-cio`, `-test-host` for tests)        | Coroutine-native. A client disconnect cancels the handler's coroutine, which maps directly onto the Python `cancel` event. Streaming via `respondBytesWriter`. CIO is pure Kotlin (no Netty: several MB more and no benefit for one user). `testApplication` runs routes in JVM tests without sockets. NanoHTTPD (used by the removed app) is unmaintained since 2016, thread-per-request, and SSE needs pipe hacks. |
| SSE         | Our own writer over `respondBytesWriter`, not the `ktor-server-sse` plugin             | Byte-identical to Python's `sse_event` (`data: <json>\n\n`) and heartbeat (`: ping\n\n`), with the same 10 s heartbeat and 10 min cap.                                                                                                                                                                                                                                                                               |
| HTTP client | **OkHttp 5.4.0** (`okhttp`, `okhttp-coroutines`; 5.5.x needs compileSdk 37)            | Small, standard on Android, `Call.cancel()`. Ktor client would add an engine layer for nothing. Only provider packages may import `okhttp3` (enforced).                                                                                                                                                                                                                                                              |
| SQLite      | **androidx.sqlite 2.7.1 `sqlite-bundled`** (+ `sqlite-bundled-jvm` for tests); no Room | Plain SQL keeps the schema **identical** to `session.py`/`texts_store.py` (Room generates and validates its own schema). The bundled driver gives the same SQLite version on device and in JVM tests, including JSON1 (`texts_store` uses `json_extract`), whatever the phone's framework SQLite has. Cost: about 1–2 MB per ABI (measure in K0.7).                                                                  |
| JSON        | **kotlinx.serialization 1.13.0** (`JsonElement` + `@Serializable`)                     | Typed `@Serializable` classes at API boundaries that mirror `shared/types.ts`, and typed models for settings, language definitions and note-type definitions, parsed once where they enter `:core`. `JsonObject` only where the data is genuinely open (fields passed through to the client unread).                                                                                                                 |
| Coroutines  | **kotlinx-coroutines 1.11.0**                                                          | `bulkWorkers` from `limits.json` (3) → `Semaphore`; cancellation as below.                                                                                                                                                                                                                                                                                                                                           |
| Secrets     | Android Keystore AES-256-GCM key; ciphertext + IV in private SharedPreferences         | `androidx.security:security-crypto` is deprecated (2025). `SecretStore` is an interface in `:core` (in-memory fake in tests).                                                                                                                                                                                                                                                                                        |
| Logging     | `slf4j-nop` (Ktor pulls in slf4j-api); our own `Log` wrapper with redaction            | No secret ever reaches logcat (redaction behavior is the `log_redaction` fixtures').                                                                                                                                                                                                                                                                                                                                 |
| Tests       | `kotlin-test` + JUnit 5 on `:core`                                                     | JVM only.                                                                                                                                                                                                                                                                                                                                                                                                            |

**Cancellation mapping.** Python's SSE worker gets a `threading.Event`. The gateway checks it
**before** a paid call, and a call that has started runs to completion and is recorded once. Kotlin
does exactly the same. The handler coroutine is cancelled when the client disconnects. `Gateway.call`
calls `ensureActive()` before the breaker; the provider call and the usage write run in
`withContext(NonCancellable)`, so a started call is never abandoned unrecorded. (Cancelling the
OkHttp call mid-flight would not stop billing, and it would lose the usage row.) Plain JSON routes
behave as in Python: at most one call plus one JSON heal.

**Threads and the database.** Python uses one connection per thread because Bottle answers each
request on its own thread. Coroutines hop threads, so Kotlin uses **one connection behind a
`Mutex`** (for example `Database.write { }` / `read { }`). A multi-statement write holds the
lock, so no request's commit ends another's transaction. That is ample for one user.

### Verified facts and versions (checked 2026-11-30)

- **Build**: AGP 9.5.3 and Gradle 9.6.0 are built and work (A0.2). With built-in Kotlin, AGP 9.0–9.5
  defaults to **KGP 2.2.10**. Declaring another Kotlin Gradle plugin at the top level, such as
  `org.jetbrains.kotlin.plugin.serialization` or `org.jetbrains.kotlin.jvm` at a version ≥ 2.2.10,
  **aligns KGP to that version** (developer.android.com, "Migrate to built-in Kotlin"). Applying
  `org.jetbrains.kotlin.multiplatform` together with the application plugin is not allowed, but
  `kotlin.jvm` in a separate module is.
- **Library ↔ Kotlin**: Ktor 3.6.1 depends on kotlin-stdlib **2.3.21**. kotlinx.serialization
  1.13.0 depends on **2.4.10** (Maven Central POMs). The default 2.2.10 compiler cannot read 2.4
  metadata, so **pin KGP 2.4.21** through the serialization and `kotlin.jvm` plugin versions in the
  catalog. Ktor 3.6.2 was released 2026-11-26; use 3.6.1 until 3.6.2 has aged. Latest on Central:
  OkHttp 5.5.1, coroutines 1.11.0, androidx.sqlite 2.7.1 stable (2.8 is alpha).
- **AnkiDroid API** (checked against `CardContentProvider.kt` on `main`):
  - Permission: `com.ichi2.anki.permission.READ_WRITE_DATABASE`, a runtime permission.
  - Android 11+ needs `<queries><package android:name="com.ichi2.anki"/></queries>`.
  - Authority: `com.ichi2.anki.flashcards`.
  - `notes` query: the `selection` is an **Anki search string**, run through `col.findNotes` with
    no limit and no sort. `notes_v2`: the selection is raw SQL on the notes table.
  - `notes/<id>` delete is supported by the provider (`col.removeNotes`); the app never calls it.
  - `models` insert needs `name`, `field_names` and `num_cards`, and reads `css` and `type`
    (`1` = cloze). **Templates are auto-generated**, so write the real ones afterwards with the
    `models/<id>/templates/<ord>` update (name, question_format, answer_format) or the
    `models/<id>/templates` insert.
  - `models/<id>` update accepts `name`, `css`, `type`, `deck_id` and `sort_field_index`.
    `models/<id>/fields` insert adds a field (`field_name`).
  - **`field_names` is separated by `\x1f`.** The removed Kotlin app parsed it as JSON, which was a
    bug.
  - `media` insert takes `file_uri` (a FileProvider content URI granted to AnkiDroid) and
    `preferred_name` without an extension. The MIME type decides the extension. AnkiDroid may
    rename the file to avoid overwriting different content. Our clip names are content hashes, so
    the transport **fails loudly on a renamed file** rather than writing a broken `[sound:]`.
  - Sync: start an Activity with action `com.ichi2.anki.DO_SYNC`. AnkiDroid refuses more than one
    sync per 5 minutes.
  - Query, insert, update and delete all throw `SecurityException` without the permission.
- **Security finding (still valid): loopback is untrusted on a phone.** Every app with INTERNET
  permission can reach `127.0.0.1:28737`, so another app could spend the OpenRouter key or read
  settings. The Kotlin guard therefore **requires the token on every `/api/*` request, from every
  peer**. The token is in an `anki_defs_token` cookie (`HttpOnly; SameSite=Strict`) that
  `MainActivity` sets in `CookieManager` before the first load, or in `Authorization: Bearer` for
  adb/curl. The Host, Origin and `Sec-Fetch-Site` checks are kept. No CORS headers are sent (the
  client is same-origin). The WebView gets no `addJavascriptInterface` and no file access.
- **Fixed port 28737.** The client keeps drafts, route and per-viewer state in `localStorage`,
  keyed by origin. A random port would wipe that on every launch. If the port is taken, show an
  error screen; never fall back to another port.
- **Back**: below the root, `webView.goBack()` (the client router keeps exactly the parent chain;
  its leave guard runs on popstate). At the root, `moveTaskToBack(true)`, not `finish()`: leaving
  never silently drops paid work.
- **Prior art** (`git show a8eaa55^:android/...`, the word2anki app). Reuse:
  `FlashCardsContract.kt` constants, the `resolveContentProvider` + `checkSelfPermission`
  availability check, the Gradle `Copy` of `client/dist` into assets, and the WebView setup. **Do not
  reuse**:
  - `catch (e: Exception)` everywhere, returning empty lists (it hid "not connected");
  - JSON `field_names` parsing;
  - Anki search strings built in the repository (`deck:"…"` belongs in `Headwords.kt` only);
  - `Access-Control-Allow-Origin: *`;
  - NanoHTTPD;
  - hand-mirrored prompts (`PromptTemplates.kt`, which drifted from the server: the exact failure
    this plan is built to prevent).
- **Local toolchain**:
  - Android SDK at `~/Android/Sdk` (`platforms/android-36.1`, `build-tools/36.1.0`), with AVD
    `Medium_Phone_API_36.1` (x86_64).
  - Java 21. No `cmdline-tools`.
  - `adb` is at `~/Android/Sdk/platform-tools/adb` (not on PATH).
- **Phone**: Pixel 7a (arm64-v8a). `abiFilters("arm64-v8a", "x86_64")` (the bundled SQLite is
  native). minSdk 26.

**Unverified (check in the task named):**

| What to check                                                                  | Task      | Fallback                                                                  |
| ------------------------------------------------------------------------------ | --------- | ------------------------------------------------------------------------- |
| ~~KGP 2.4.21 + AGP 9.5.3 + a `kotlin.jvm` module build cleanly~~ verified K0.2 | K0.2      | —                                                                         |
| Ktor CIO runs on Android 8 (API 26)                                            | K0.5      | Only the emulator (36.1) and the Pixel are tested; raise minSdk if needed |
| ~~`getAllRoutes()`~~ absent in Ktor 3.6.1; the parity test walks selectors     | D7        | —                                                                         |
| `notes_v2` selection `id in (...)` works for batched `notes_info`              | M9a       | `notes/<id>` per id                                                       |
| AnkiDroid accepts a `type=1` model insert before the cloze template is written | M9c       | Insert as type 0, write the templates, then update `type=1`               |
| `media` insert maps `audio/mpeg` → `.mp3`                                      | Parity 5  | —                                                                         |
| R8 keep rules for Ktor and serialization                                       | Parity 11 | —                                                                         |
| ~~Size: `sqlite-bundled` per ABI, APK with the client~~ measured in K0.7       | K0.7      | —                                                                         |

## Anti-drift (the heart of the plan)

The removed word2anki app died of drift: hand-copied prompts and parallel logic that no test
compared. Here every shared rule has **one spec that both backends must pass**:

1. **Data, not code.** Shared inputs are bundled as they are, never copied by hand:
   - prompts (`shared/prompts`), languages (`shared/languages`), defaults
     (`shared/defaults/settings.json`), `shared/data/*.json` (models, note-types, text-kinds,
     tts-models);
   - `shared/data/limits.json` (D4): breaker windows, plan allowance, the TTS char budget,
     `CONFIRM_ABOVE_CALLS`, `BULK_WORKERS`, SSE heartbeat and cap, every `_limits.py` input cap,
     story limits;
   - **new** `shared/data/settings-fields.json` (D4): `SECRET_FIELDS`, `VISIBLE_SECRET_FIELDS`,
     `SERVER_OWNED_FIELDS`;
   - **new** `shared/schema/*.sql` (D5).

   Python reads them from `SHARED_DIR`. Gradle stages them into the APK's assets at build time,
   and `:core` tests read `../../shared` directly. A constant that both backends need goes in
   `shared/data/`, never as a literal in two languages.

2. **Conformance fixtures** (`shared/conformance/`). Language-neutral JSON cases (input →
   expected) for every pure rule. pytest and Kotlin JUnit **both run every file**. Format below
   (D1).
3. **Route scenarios** (`shared/conformance/routes/`). HTTP-level cases: Anki state, scripted
   provider replies, a request sequence, the expected status/JSON/SSE events, **the prompts sent to
   the provider**, and the usage rows recorded. They run against the Bottle app (Python) and the
   Ktor app (Kotlin). This catches drift in the glue code that pure fixtures cannot (D6, M10).
4. **Schema fixture.** The DDL lives once in `shared/schema/session.sql` and `texts.sql`.
   `shared/conformance/schema/fresh-db.json` is a dump of a fresh database: tables, columns, types,
   defaults and indexes, generated from Python. Kotlin's fresh database must dump identically
   (D5, M3).
5. **Route parity.** The routes Kotlin registers must equal `shared/api-routes.json` minus
   `android/route-status.json`. That file has two lists: `excluded` (with a reason; permanent) and
   `pending` (not yet ported). The test fails on any route that is in neither, on any extra route,
   and on any route that is both registered and listed (D7).
6. **Port map.** `shared/conformance/port-map.json` maps every Python module under
   `anki_defs/services/` to its Kotlin file(s), its fixture files and a status: `ported`,
   `pending` or `excluded: <reason>`. pytest fails if a services module is missing from the map.
   The Kotlin test fails if a `ported` file does not exist. A new Python module therefore cannot
   land without a decision about Kotlin (D9).
7. **Enforcement tests in Kotlin**, enforcing the same rules as the Python ones (D7). The rules
   name files as they are today; renaming a file updates its rule in the same commit:
   - only `Gateway.kt` imports the `ai.providers` or `tts.providers` packages;
   - only the provider packages import `okhttp3`;
   - `:app` never imports `okhttp3`;
   - no Anki search syntax (`deck:`, `is:new`, `rated:`, `note:`, `tag:`) outside `Headwords.kt`,
     which covers `AnkiDroidTransport.kt`;
   - no `catch (e: Exception)`, `catch (e: Throwable)` or `runCatching` around gateway calls;
   - `AiCircuitTripped` is never caught outside `Sse.kt` and the 429 handler.
8. **Pending lists only shrink.** `route-status.json` and the per-function pending list of the
   Kotlin conformance runner (`android/core/src/test/resources/conformance-pending.json`) each carry
   `"frozen": false`. At parity close-out (parity area 13) they are set to `true`, and from then on any `pending` entry
   fails the build.

### Conformance fixture format (D1 decides the details; this is the contract)

```json
{
  "function": "headwords.tokenize",
  "description": "Word tokens: letters + combining marks, NFC, lowercased",
  "cases": [
    {
      "name": "Bangla vowel signs stay inside the word",
      "input": { "text": "বাড়িতে গেলাম।" },
      "expected": ["বাড়িতে", "গেলাম"]
    },
    {
      "name": "oversized input is refused",
      "input": { "text": "…" },
      "error": { "kind": "client_error", "status": 413 }
    }
  ]
}
```

- **One file per function, grouped by area** (`shared/conformance/headwords/tokenize.json`).
  Inputs and outputs are plain JSON. Errors use neutral `kind`s that a registry maps to
  exceptions: `client_error` (+status), `value_error`, `circuit_tripped` (+window),
  `plan_refused`, `capability_error`.
- **Stateful rules** (the breaker, `UsageAccumulator`, `WordCache` TTL) are tested with
  **timelines**: `steps: [{ "at": 0.0, "op": "call", "meter": "ai" }, …]`, each step with an
  expected outcome. Python passes `now=`; Kotlin injects a clock.
- **The generator** is `scripts/conformance.py`. `--write` fills `expected` from the current Python
  code. `--check` (in `npm run check:py`) fails when Python disagrees with any fixture. In
  Android-first work, you write the expected value by hand; `--check` then makes Python agree.
  Either way, the fixture is the spec.
- **The runners**:
  - Python: `python-server/tests/test_conformance.py` with a registry `function → callable`.
  - Kotlin: `android/core/src/test/kotlin/.../ConformanceTest.kt` with a registry `when`.

  Each enumerates the whole directory. An unknown `function` fails, so a new fixture can never be
  silently skipped.

**Which modules get fixtures (pure) and which are I/O (tested by route scenarios or on the
emulator):**

| Fixtures (pure logic)                                                                                                                                                                                      | Route scenarios (glue)                                                 | I/O only / not ported                                                     |
| ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------- | ------------------------------------------------------------------------- |
| `headwords` (all), `known_check` (all), `prompt_builder` (every builder × 4 languages × translit), `card_extraction`, `note_types` (render, fields, cloze, template version, audio embed)                  | chat stream / relemmatize / shorten / distractors                      | `anki_connect` (desktop only)                                             |
| `_utils` (price_tokens, UsageAccumulator, parse_json_response), `gateway.normalize_usage`, `models` (registry parse, capability check), `ai.parse_names`/`split_title_line`                                | anki notes add/get/search, duplicate check                             | `settings_migration` (legacy desktop settings: excluded)                  |
| `ai_circuit` (timelines: storm windows, the 400/h latch, `work_plan` admit/refuse, TTS char budget, seed, status)                                                                                          | settings get/put (masking, server-owned stripped)                      | `secure_files` (app-private storage: excluded)                            |
| `request_guard` (host, origin and fetch-site decisions for loopback names; `effective_peer`); the Android token rule is Kotlin-only                                                                        | session cards/pending/usage, `/api/ai/circuit`, usage series           | `log_redaction`: patterns get fixtures; the handler is per platform       |
| `settings_base`/`settings_core` (merge order without env, mask, `normalize_languages`/`normalize_updates`/`strip_masked`/clamp), `language_resolver`                                                       | texts CRUD/pages/marks/recordings                                      | `shared_files` (loader; Android assets are immutable: one snapshot)       |
| `graded_story` (prompt_words, code_new_words, split_paragraph, clean_story), `lemma_index` (pure parts), `texts_store.auto_title`, `tts` (spoken_text, resolve_locale, select_provider_id, audio_filename) | photo/pdf/read with `estimateOnly` + confirm, story, comprehensibility | `request_guard` DNS/Tailscale (not applicable on a phone)                 |
| `routes/_limits.too_large`, `_helpers.strip_article`/`require_confirmation`, `providers/openrouter` `build_payload`/`parse_response` (from `tests/fixtures/openrouter`)                                    | the 429 `{error, notice}` and the `circuit_open` event                 | `api_token` CLI and `/api/auth/token` (excluded: the host owns the token) |

**Porting hazards the fixtures must cover**: each has at least one case, so a naive port fails.

- **Case folding**:
  - Python `str.lower()` vs Kotlin `lowercase()`: use `Locale.ROOT`, and note the final-sigma
    difference.
  - `unicodedata.category` and `combining` vs ICU `UCharacter`: which Unicode version each runtime
    has.
- **Counting and sorting**:
  - `len()` counts code points; Kotlin `length` counts UTF-16 units. This matters for every char
    cap, the TTS char budget and `MAX_SPEAK_CHARS`.
  - `sorted()` on strings orders by code point; Kotlin orders by UTF-16 unit.
- **Regex**: `\w`, `\s`, `\d` and `\b` differ between Python, the JVM and Android's ICU engine,
  which rejects `Pattern.UNICODE_CHARACTER_CLASS` at runtime (the JVM tests pass, the app crashes).
  Spell classes out with `text/RegexClasses.kt` (`SPACE_CLASS`, `DIGIT_CLASS`, `WORD_END`); the
  `regexShorthand` enforcement rule refuses shorthand in main sources. Check the lookbehind in
  the graded-story sentence-end pattern.
- **Rounding and floats**: `round()` (banker's) vs `roundToInt` (half-up); float formatting in
  cost math.
- **Library behavior**:
  - `html.unescape` covers all HTML5 entities; Kotlin needs a full table.
  - `json.dumps` output inside prompts (separators, `ensure_ascii`): the **prompt fixtures compare
    exact strings**.

## Cost safety port (non-negotiable)

- **One gateway** (`Gateway.kt`) with a call entry point (spec, optional work plan) and a speech
  entry point, in this order. A `sealed interface` outcome or typed exceptions are natural; the
  worker decides, and the order is fixed:
  1. cancel check (`ensureActive`);
  2. model resolution and capability check (400-class, no breaker hit);
  3. seed the breaker from `usage_log` once;
  4. `AiCircuit.recordAndCheck(meter, units, plan)`;
  5. the provider call and usage normalization;
  6. record the usage **exactly once**.

  Steps 5–6 run under `NonCancellable`. An unknown price is `priced=false` and cost `null`, never
  `$0`. **No retry anywhere** in the gateway or providers (OkHttp `retryOnConnectionFailure(false)`).

- **The breaker** (`AiCircuit`) with the same numbers, read from `shared/data/limits.json`:
  - storm windows short 25/10 s (60 s cooldown) and medium 120/300 s (300 s), and the long
    400/3600 s that **latches**;
  - the plan allowance of 300 calls per 30 min;
  - the TTS windows 60/10 s, 600/300 s and 2000/3600 s (latched);
  - the TTS char budget of $4/h at the registry's maximum price per char;
  - refusals visible for 120 s;
  - `workPlan(calls, label)` admits the whole plan or refuses it before any paid call;
  - calls without the handle are storm-metered; a call carrying a used-up plan is refused (`PlanExhausted`);
  - the hourly latch counts plan calls too.

  It passes the D3d timelines, with an injected `Clock`.

- **Breaker trips are reported in exactly two places**:
  - `Sse.kt` turns `AiCircuitTripped` into `{"type":"circuit_open","data":notice}`;
  - a Ktor `StatusPages` handler turns it into **429 `{error, notice}`**.

  `AiCircuitTripped` is a sealed exception outside the `RuntimeException`/`IllegalStateException`
  families that route code catches, and enforcement (D7) bans catching it elsewhere.

- **Estimate before fanning out**: `estimateOnly`, `require_confirmation` and
  `indexBuildCalls`/`confirmIndexBuild` are implemented with the routes. A route scenario asserts that an
  unconfirmed request makes **0** provider calls.
- **Enforcement test** (D7): no Kotlin file outside `Gateway.kt` imports a provider package, and
  `okhttp3` appears only in the provider packages.
- **Host-side loops are banned**:
  - the splash polls only `/api/health` (free), ≤15 s;
  - render-process recovery runs at most once a minute;
  - no Kotlin code replays a request.
- **Agents' paid calls are counted per task**: M16 ≤ 3; parity budgets per area (photos ≤ 3,
  TTS ≤ 2, story ≤ 2, background ≤ 2). Everything else is free. The emulator uses a **separate low-limit OpenRouter
  key** that Ian enters himself; agents never type or read a key. A failed paid step is not
  re-run: stop and report.

## CLAUDE.md rule "Two backends, one spec" (applied 2026-11-30, Ian approved)

> **Two backends, one spec.** The Kotlin backend (`android/core`) is a sanctioned second
> implementation of `python-server/anki_defs/services/`. A change to shared backend behavior (a rule,
> prompt rendering, a route's request/response, a limit, the schema) lands in **one commit** that
> updates the spec and both backends:
>
> - the spec: `shared/conformance/` fixtures and/or route scenarios, `shared/data/`,
>   `shared/schema/`;
> - `python-server` (and therefore the add-on);
> - `android/core`.
>
> `npm run check:py` and `npm run check:android` must both pass. Constants both backends use live
> in `shared/data/`, never as literals in two languages. A new Python services module needs a
> `shared/conformance/port-map.json` entry in the same commit. `android/route-status.json` pending
> lists only shrink, and are frozen at parity. Never edit a fixture's `expected` to make one side
> pass without making the other side agree. Kotlin follows the same cost-safety rules: only
> `Gateway.kt` reaches a provider, nothing auto-retries, and no catch swallows `AiCircuitTripped`.

Applied in root `CLAUDE.md`: the section "Two backends, one spec", an exception note under
"Shared fundamentals, thin adapters", the `android/` line in "Architecture", and the Android
loopback line in "Network & Security".

## Phases and tasks

Conventions for every task:

- **Worktree per agent** (`PLANNING/team-workflow.md`).
- **Docs**: each commit updates the docs in its scope (`android/DOCS/file-map.md`, this file's
  status lines, `port-map.json` status).
- **Scope**: the files a task may change. Cross-scope needs go in the agent's output.
- **Python changes** keep `npm run check:py` green and `cd anki-addon && uv run pytest tests/ -q`
  green.
- **Kotlin changes** keep `cd android && ./gradlew :core:test` green, plus `:app:assembleDebug`
  when `:app` changes. Do not run `./gradlew --stop` while other agents may be building (it stops
  their daemons too); the coordinator stops daemons at the end (shared 16 GB machine).
- **Emulator**: `ADB=~/Android/Sdk/platform-tools/adb`, recipes in `android/DOCS/emulator.md`.
  For curl from the host: `$ADB forward tcp:28737 tcp:28737`. The debug token comes from
  `run-as com.ianhuntisaak.defs cat files/anki-defs/debug-token` (a debug-build-only file, M14).
- **Cost**: tasks with no stated paid calls make **zero**. Never call a paid route "to see if it
  works"; use `estimateOnly` and route scenarios.
- **Models**: **haiku** for mechanical, well-specified work; **sonnet** for judgment or debugging.
- **Parallelism**: parallel tasks are marked ∥.
- **Shared files**: tasks touching `shared/`, root `package.json` or CI are merged by the
  coordinator (team-workflow: cross-cutting).

### Phase 0′: the Kotlin smoke test

Goal: the app starts a Kotlin server, the WebView shows the client, `/api/health` answers, and the
AnkiDroid deck list arrives through the Kotlin transport.

| id   | Task                                                                  | Model  | Deps       | ∥          |
| ---- | --------------------------------------------------------------------- | ------ | ---------- | ---------- |
| K0.1 | Revert A0.3 (`config.py` env overrides)                               | haiku  | –          | ∥ K0.2, D1 |
| K0.2 | Convert the skeleton: drop Chaquopy, add `:core`, catalog             | sonnet | –          | ∥ K0.1, D1 |
| K0.3 | Stage `shared/` + `client/dist` into assets                           | haiku  | K0.2       | ∥ K0.4     |
| K0.4 | `buildServer` skeleton: errors, health, platform, SPA                 | sonnet | K0.2       | ∥ K0.3     |
| K0.5 | `DefsApp` + WebView host                                              | sonnet | K0.3, K0.4 | ∥ K0.6     |
| K0.6 | AnkiDroid permission + `deckNames`/`isConnected`, decks/status routes | sonnet | K0.4       | ∥ K0.5     |
| K0.7 | Measure and record Phase 0′ results                                   | haiku  | K0.5, K0.6 | –          |

**K0.1 Revert A0.3** (haiku)

- Scope: `python-server/anki_defs/config.py`, `python-server/tests/test_config_env.py` (delete),
  `DOCS/api-contract.md` (the env table rows).
- Do: `git revert 8676974`, or restore the file by hand if the revert conflicts.
- Accept: `grep -rn ANKI_DEFS_DATA_DIR python-server DOCS` finds nothing.
  `npm run check:py` and `cd anki-addon && uv run pytest tests/ -q` pass.
- Must not touch: `android/`, `anki-addon/`.
- **Status: done** (8164182). `check:py` and add-on pytest green.

**K0.2 Convert the Gradle skeleton** (sonnet)

- Scope: `android/` except `android/DOCS/emulator.md`.
- Do:
  - Remove the Chaquopy plugin, `app/src/main/python/`, the `buildPython` property and its
    `local.properties` requirement.
  - Add module `:core` (`org.jetbrains.kotlin.jvm`, `org.jetbrains.kotlin.plugin.serialization`,
    JVM bytecode target 17, compiled with the installed JDK 21; do not configure a toolchain that
    makes Gradle download another JDK).
  - Catalog: KGP 2.4.21 (through those plugin aliases; check KGP alignment in
    `./gradlew buildEnvironment`), Ktor 3.6.1 (`server-core`, `server-cio`, `server-status-pages`,
    `server-test-host`), OkHttp 5.5.1 (+ `okhttp-coroutines`), kotlinx.serialization-json 1.13.0,
    coroutines 1.11.0, androidx.sqlite 2.7.1 (`sqlite-bundled`, `sqlite-bundled-jvm`), slf4j-nop,
    kotlin-test + JUnit 5.
  - `:app` depends on `:core`. `MainActivity` becomes an empty Activity that logs "Defs started".
  - Update `android/CLAUDE.md` (drop the Chaquopy text; add the module rules and commands) and
    `android/DOCS/file-map.md`.
- Accept: `cd android && ./gradlew :core:test :app:assembleDebug` succeeds from a clean clone
  without `buildPython`. One trivial `:core` test passes. The APK installs, and logcat shows
  "Defs started". If KGP 2.4.21 does not build, use the fallback row in "Unverified" and record it
  here.
- Must not touch: anything outside `android/`.
- **Status: done.** KGP 2.4.21 builds with AGP 9.5.3 (`buildEnvironment`: 2.2.10 → 2.4.21).
  OkHttp is **5.4.0**, not 5.5.1: 5.5.x's AAR requires compileSdk 37, and only 36.1 is installed
  (no `cmdline-tools`). Debug APK 7.5 MB before assets; logcat shows "Defs started (defs-core)".

**K0.3 Stage assets** (haiku)

- Scope: `android/app/build.gradle.kts`.
- Do:
  - A `Sync` task copies `shared/{prompts,languages,defaults,data,schema}/**` →
    `build/generated/assets/shared/`, and `client/dist/**` → `build/generated/assets/web/`.
  - Register the directory with
    `androidComponents.onVariants { it.sources.assets?.addGeneratedSourceDirectory(...) }`.
  - An `Exec` runs `npm run build:client` when `client/dist/index.html` is missing or older than
    any file in `client/src` (inputs/outputs declared, so it is incremental).
  - Nothing is copied into `src/`.
- Accept: `unzip -l app/build/outputs/apk/debug/app-debug.apk | grep -c 'assets/shared/prompts/'`
  ≥ 20, and `assets/web/index.html` is present. `git status` is clean after a build.
- Must not touch: `client/`, `shared/` (read only).
- **Status: done.** A custom `StageAssets` task (AGP's `addGeneratedSourceDirectory` needs a
  `DirectoryProperty` output, which `Sync` lacks). 20 prompts and `web/index.html` in the APK;
  a second build is fully up to date; debug APK 8.4 MB.

**K0.4 `buildServer` skeleton** (sonnet)

- Scope: `android/core/src/main/kotlin/.../server/{WebApp,Errors}.kt`, `routes/Common.kt`,
  `shared/AssetSource.kt` (interface: `read(path): ByteArray?`), and their tests.
- Do:
  - `buildServer(deps: ServerDeps): Application.() -> Unit` is **the one app builder**, the
    Kotlin `web_app.build_app`: JSON errors (`{error}`, a `ClientError(status, message)` →
    status), a placeholder guard hook (allow all; M14 replaces it), `/api/health`
    `{"status":"ok"}`, `/api/platform` `{"platform":"android"}`, and SPA static from
    `AssetSource` (`web/`) with an `index.html` fallback for non-`/api` paths.
  - Unknown `/api/*` returns a 404 JSON.
  - A JVM test uses `testApplication` with a directory-backed `AssetSource` over `client/dist` if
    present, else a temp dir.
- Accept: `./gradlew :core:test`.
- Must not touch: `:app`.
- **Status: done.** `server/WebApp.kt` (`buildServer`, `ServerDeps`, StatusPages for
  `ClientError` and 404, the SPA), `server/Errors.kt`, `server/routes/Common.kt`,
  `shared/AssetSource.kt` (+ `DirectoryAssetSource`, `RepoAssetSource`). No placeholder guard
  hook: M14 adds the real one in `buildServer` (an allow-all stub would be dead code). An
  extensionless traversal path gets the SPA index, as in Python; the file is never served.

**K0.5 `DefsApp` + WebView host** (sonnet)

- Scope: `app/.../DefsApp.kt`, `MainActivity.kt`, `AndroidAssetSource.kt`, `res/`,
  `AndroidManifest.xml` (INTERNET; `network_security_config.xml` allowing cleartext only to
  `127.0.0.1`).
- Do:
  - `DefsApp.onCreate` starts `embeddedServer(CIO, host = "127.0.0.1", port = 28737)` on
    `Dispatchers.IO`. Bind failure → a flag that `MainActivity` shows as an error view.
  - `MainActivity`:
    - shows a splash until `/api/health` answers (poll ≤ 15 s, 200 ms apart), then
      `loadUrl("http://127.0.0.1:28737/")`;
    - enables JS and DOM storage, and `setWebContentsDebuggingEnabled(BuildConfig.DEBUG)`; no
      JS interface, file access off;
    - Back: `goBack()` if `canGoBack()`, else `moveTaskToBack(true)`;
    - `onRenderProcessGone`: recreate the WebView at most once per minute.
- Accept:
  - A screenshot shows the client (it may show "not connected"/no key banners).
  - With `adb forward`, `curl -s localhost:28737/api/health` returns `{"status":"ok"}`.
  - Back at the root backgrounds the app, and `pidof` still shows the process.
  - `logcat -s chromium` shows no uncaught errors other than failed calls to routes not yet
    ported.
- Must not touch: `client/`, `:core` (except an `AssetSource` fix, reported).
- **Status: done.** Verified on the emulator: the client renders, `curl /api/health` → ok, Back at
  the root backgrounds the app with the same pid, and the only console errors are 404s from routes
  not yet ported. Findings: Android 15+ enforces edge to edge for targetSdk 36, so the WebView sits
  in a `FrameLayout` padded by the system-bar, cutout and IME insets (a WebView ignores its own
  padding), with `adjustResize` and dark bar icons. Predictive Back is on
  (`enableOnBackInvokedCallback`; `onBackPressed` covers API < 33). `configChanges` keeps the
  WebView across rotation.

**K0.6 AnkiDroid deck list** (sonnet)

- Scope:
  - `:core`: `anki/AnkiTransport.kt` (the full interface, a 1:1 port of `AnkiTransport` +
    `NoteTypeStore` signatures; types from `notes_info` as `JsonObject` lists), and
    `anki/AnkiEngine.kt` (only `getDecks`, `getStatus`);
  - routes `GET /api/anki/decks`, `GET /api/anki/status`;
  - `:app`: `AnkiDroidContract.kt` (constants from the old `FlashCardsContract.kt`),
    `AnkiDroidTransport.kt` (`isConnected`, `deckNames`; every other method throws
    `NotImplementedError`), the `MainActivity` permission launcher, and the manifest
    (`uses-permission`, `<queries>`).
- Do: catch only `SecurityException`, `IllegalArgumentException` and `SQLiteException`, and
  rethrow `AnkiUnavailable`. The engine reports it as `connected: false`.
- Accept:
  - Clear app data, launch, and tap "Allow" through uiautomator.
  - `curl localhost:28737/api/anki/decks` contains `"Default"`, and `/api/anki/status` returns
    `{"connected": true}`.
  - After `pm revoke`, status is `connected:false` and nothing crashes.
- Must not touch: `client/`, `python-server/`.
- **Status: done.** Verified on the emulator: clear data → the permission dialog → Allow →
  `{"decks":["Default"]}` and `{"connected":true}`. After `pm revoke` (Android kills the process),
  a relaunch reports `{"connected":false}`, and decks returns 500 `{"error"}`; no crash. Transport
  calls are blocking, like Python's, and routes run them on `Dispatchers.IO`. `isConnected` is
  installed + permitted + a deck query that succeeds. `NoteTypeStore` has its own file
  (`anki/NoteTypeStore.kt`). `get_status`'s free word-cache refresh comes with `WordCache` (M8).

**K0.7 Phase 0′ results** (haiku)

- Scope: this file ("Phase 0′ results").
- Record:
  - cold start to the client screen (median of 3, emulator);
  - APK size (debug, and each ABI alone);
  - idle PSS (`dumpsys meminfo`);
  - `/api/anki/decks` median of 10 curls.
- Accept: the section has numbers. Targets: cold start ≤ 2 s, debug APK ≤ 25 MB.
- **Status: done.** See "Phase 0′ results".

#### Phase 0′ results (2026-11-30, emulator `Medium_Phone_API_36.1`, debug build, commit f5b8c53)

| Measure                                     | Result                                                                         | Target  |
| ------------------------------------------- | ------------------------------------------------------------------------------ | ------- |
| Cold start to the client running (median 3) | **1.45 s** (1406, 1450, 1475 ms: `am start` → the client's first console line) | ≤ 2 s   |
| Activity start (`am start -W` TotalTime)    | 535 ms                                                                         | —       |
| Debug APK                                   | **8.45 MB** (both ABIs)                                                        | ≤ 25 MB |
| Per ABI                                     | `libsqliteJni.so` 1.28 MB arm64-v8a, 1.19 MB x86_64, so ≈ 7.2 MB for one ABI   | —       |
| Of which                                    | client `web/` 2.5 MB, `shared/` 0.11 MB                                        | —       |
| Idle PSS, 10 s after start                  | 110.6 MB (most of it is the WebView)                                           | —       |
| `/api/anki/decks` (median of 10 via adb)    | 8.4 ms                                                                         | —       |

Unverified row "Ktor CIO on Android 8 (API 26)" is still open: only API 36.1 was tested.

### Phase D: anti-drift foundation (runs alongside Phase 0′ and MVP)

| id  | Task                                                                                      | Model  | Deps     | ∥       |
| --- | ----------------------------------------------------------------------------------------- | ------ | -------- | ------- |
| D1  | Fixture format, Python runner, `scripts/conformance.py` (`--write`/`--check`)             | sonnet | –        | ∥ K0.\* |
| D2  | Kotlin conformance runner + pending list                                                  | haiku  | D1, K0.2 | ∥ D3\*  |
| D3a | Fixtures: `headwords`, `known_check`                                                      | haiku  | D1       | ∥ D3b–g |
| D3b | Fixtures: `prompt_builder` (every builder)                                                | haiku  | D1       | ∥       |
| D3c | Fixtures: `card_extraction`, `note_types`, `_utils`                                       | haiku  | D1       | ∥       |
| D3d | Fixtures: `ai_circuit` timelines, `gateway.normalize_usage`, `models`                     | sonnet | D1, D4   | ∥       |
| D3e | Fixtures: settings, `request_guard`, `language_resolver`, `log_redaction`                 | haiku  | D1, D4   | ∥       |
| D3f | Fixtures: `graded_story`, `lemma_index`, `texts_store.auto_title`, `tts`, limits, helpers | haiku  | D1, D4   | ∥       |
| D3g | Fixtures: OpenRouter `build_payload`/`parse_response`                                     | haiku  | D1       | ∥       |
| D4  | Constants as data: `shared/data/limits.json`, `settings-fields.json`                      | sonnet | –        | ∥ D1    |
| D5  | Shared DDL `shared/schema/*.sql` + fresh-DB dump fixture                                  | sonnet | D1       | ∥ D3\*  |
| D6  | Route-scenario format + Python harness + first 6 scenarios                                | sonnet | D1       | ∥ D3\*  |
| D7  | Kotlin enforcement + route-parity tests                                                   | haiku  | K0.4     | ∥ D2    |
| D8  | `npm run check:android` + CI job (JVM tests, no emulator)                                 | haiku  | D2, D7   | –       |
| D9  | `port-map.json` + checks on both sides                                                    | haiku  | D1, K0.2 | ∥       |
| D10 | Python string semantics for Kotlin (`PyStr`: casefold, isspace, strip) + first port       | sonnet | D2       | ∥       |

**D1 Fixture format + Python runner + generator** (sonnet)

- Scope: `shared/conformance/` (new; one sample fixture: `headwords/normalize_word.json`),
  `shared/DOCS/conformance.md` (the format: errors, timelines, matchers for route scenarios),
  `scripts/conformance.py`, `python-server/tests/test_conformance.py`,
  `python-server/tests/conformance_registry.py`, root `package.json` (`check:py` gains
  `uv run python ../scripts/conformance.py --check`; coordinator merges).
- Do:
  - The registry maps `"module.function"` to a callable plus an input adapter. The runner
    enumerates every `*.json` under `shared/conformance/` except `routes/` and `schema/`.
  - Unknown function → fail.
  - Every case has a unique `name`.
  - Output is compared as parsed JSON. Floats compare with a tolerance of 1e-12. Sets serialize
    sorted.
  - `--write` rewrites only `expected`/`error` and keeps names and order.
- Accept:
  - `npm run check:py` passes.
  - Editing the sample's expected value by hand makes both `--check` and pytest fail (then revert).
  - An unknown function name fails pytest.
- Must not touch: `android/`, `client/`, any `anki_defs` module.
- **Status: done.** The runner is one module, `python-server/tests/conformance/runner.py`
  (load + validate, run, compare, rewrite), used by both `tests/test_conformance.py` and
  `scripts/conformance.py`; the registry is `tests/conformance/registry.py` (not
  `tests/conformance_registry.py`). Beyond the plan: a registry entry without a fixture fails, one
  file per function, unknown case keys are refused, `--write` runs Prettier on changed files.
  Sample `headwords/normalize_word.json` (8 cases: Bangla RRA composition exclusion, `ß`, final
  sigma, NBSP/ideographic space; the hand-written values all matched Python). Format:
  `shared/DOCS/conformance.md`.

**D2 Kotlin conformance runner** (haiku)

- Scope: `android/core/src/test/kotlin/.../conformance/{ConformanceTest,Registry,Json}.kt`,
  `android/core/src/test/resources/conformance-pending.json`.
- Do: read the repo's `shared/conformance` (path from a Gradle `systemProperty`). Same rules as
  D1. A function that is in the pending list is skipped and reported. A function that is in
  neither the registry nor the pending list fails. A function that is in both fails.
  `"frozen": true` makes any pending entry fail.
- Accept: `./gradlew :core:test` runs the sample (pending at first). Removing it from pending
  without a registry entry fails the build.
- **Status: done.** Files: `Fixtures.kt` (load + validate, the Python rules), `JsonCompare.kt`,
  `Registry.kt`, `Pending.kt`, `ConformanceTest.kt` (a JUnit dynamic test per case; pending ones
  are skipped), `FormatTest.kt` (the loader refuses what Python refuses). Beyond the plan: a
  pending or registered function without a fixture fails, as in Python. Verified: emptying the
  pending list fails the build, and so does `"frozen": true`.

**D10 Python string semantics for Kotlin** (sonnet; added 2026-11-30)

- Why: the JVM has no `str.casefold()`, its `trim()`/`isWhitespace` differ from `str.strip()`
  (`\u0085`), and an Android device's own Unicode data varies. Every port that compares words needs
  Python's exact answer.
- Do: `scripts/python-unicode-table.py` generates `android/core/src/main/resources/defs/
python-unicode.json` (every code point whose `casefold()` differs, every `isspace()` code
  point) from python-server's Python; `--check` runs in `check:py`. `core/text/PyStr.kt` reads it.
  First port: `Headwords.normalizeWord`, moving `headwords.normalize_word` off the pending list.
- **Status: done.** 1,530 fold entries + 29 spaces (Python 3.12, Unicode 15.0), 30 KB, shipped
  in the APK as a `:core` resource. All 8 `normalize_word` cases pass in Kotlin; `PyStrTest`
  covers `ẞ`, final sigma, `ﬁ`, dotless/dotted i, long s, a non-BMP letter and Python-only spaces.

**D3a–D3g Fixture sets** (haiku except D3d)

- Scope: `shared/conformance/<area>/*.json` and registry entries in
  `python-server/tests/conformance_registry.py`.
- Do: turn the cases of the existing pytest tests for that module into fixture cases (keep the
  pytest tests that test I/O). Add the **porting hazards** listed above that apply to the area.
  Fill `expected` with `--write`. Add every new function to the Kotlin pending list (D2 file) in
  the same commit.
- Coverage targets:
  - **D3a**: `tokenize` with Bangla/Tamil/Kurdish/Spanish, ZWJ/ZWNJ, digits, final sigma;
    `sentence_forms`; `normalize_word`; `escape_search_term`; `deck_scope`/`decks_scope`;
    `known_query`; `word_search_query`; `headword_fields`/`headword`; `field_text` (cloze, sound,
    HTML entities); `grapheme_count` (virama conjuncts); `Matcher.match` with the suffixes of each
    language; `classify`; `new_words`.
  - **D3b**: every public builder in `prompt_builder.py` × each `shared/languages/*.json` ×
    transliteration on/off, with exact strings.
  - **D3c**: `validate_card_responses`, `split_not_found`, `apply_spelling_correction`,
    `usable_shortening`, `build_card_previews`, `inject_textbook_definitions`,
    `render_note_type` (vocab/cloze/mcCloze × locales), `build_card_fields`, `cloze_text`,
    `extract_template_version`, `embed_audio_fields`, `price_tokens`, `UsageAccumulator`
    (timeline), `parse_json_response` (fenced, trailing text, broken).
  - **D3d** (sonnet: the timeline runner needs judgment):
    - each window tripping at limit+1;
    - cooldown expiry;
    - the long-window latch surviving time until `reset`;
    - a `work_plan` admitted, then the call over the plan refused as exhausted;
    - a plan refused when the allowance is short;
    - plan calls counting toward the hourly latch;
    - the TTS char budget;
    - `seed` from rows;
    - `status()` shape;
    - `to_notice()` payloads;
    - `normalize_usage` priced/unpriced;
    - `models` capability errors.
  - **D3e**:
    - `normalize_languages`, `normalize_updates`, `strip_masked_keys`, `mask_key`/`is_masked`,
      `clamp_story_pct`, `normalize_story_level`, `strip_server_owned`;
    - a `SettingsService.get_settings` merge-order case with a fake store and secrets (env
      empty);
    - `request_guard` `is_host_allowed`/`is_origin_allowed`/`check_request` for loopback hosts,
      foreign hosts and `Sec-Fetch-Site`;
    - `effective_peer`;
    - `language_resolver`;
    - `log_redaction` patterns.
  - **D3f**: `prompt_words`, `code_new_words`, `split_paragraph` (each language's sentence ends),
    `clean_story`, `auto_title`, `spoken_text`, `resolve_locale`, `select_provider_id`,
    `audio_filename`, `too_large`, `strip_article`, `require_confirmation`.
  - **D3g**: from `python-server/tests/fixtures/openrouter/*.json`: the payload for text, JSON
    and vision specs; `parse_response` for each recorded reply, including the usage fields.
- Accept: `npm run check:py`. Every new fixture file has ≥ 3 cases. `./gradlew :core:test` lists
  the new functions as pending.
- **Status:** D3a `headwords` done: 16 files, 103 cases (every public function plus
  `field_text`; `test_headwords.py` moved into fixtures and deleted). Hazards covered: casefold
  vs lower (`ſ`, `ß`, final sigma, `İ`), NFC and the U+09DC exclusion, ZWJ/ZWNJ, non-BMP case
  mapping, HTML5 entities with and without `;`. Recorded quirk: `ordered_unique_headwords`
  dedupes without NFC. `deck_skips_ascii` reads settings, so route scenarios cover it.
  D3a `known_check` done: 5 files, 41 cases (`grapheme_count`, `language_suffixes`,
  `Matcher.match` with the suffix order it tries, `classify`, `new_words`); matcher cases load the
  real `shared/languages` files. `studied_set` reads the lemma DB (route scenarios). The pure
  tests of `test_known_check.py` moved into fixtures. Porting note: Kotlin needs Python's
  combining class 9 (virama), so the `PyStr` table grows when `known_check` is ported. **D3a
  done.**
  **D3b done** (`prompt_builder`, 18 files, 52 cases, 376 KB). Instead of every builder × 4
  languages × transliteration (about 650 KB, mostly the same system prompts repeated, so every
  prompt edit would rewrite hundreds of KB): `render_prompt` on a synthetic template using every
  placeholder × 4 languages × transliteration (the full substitution spec), each builder with the
  real templates in bn-IN (assembly), and `get_system_prompts` end to end for bn-IN and es-MX.
  Hazards: the 30-character word test counts code points, `split()` splits on NBSP, the title cut
  is by code point, `json.dumps(indent=2, ensure_ascii=False)` in the scout prompt. Builders
  called without a language fall back to settings (`get_default_language`): route scenarios.
  **D3c done** (15 files, 92 cases: `card_extraction`, `note_types`, `_utils`). Hazards: Python
  `str()` of model values (`null` → `"None"`, `true` → `"True"`), `$` before a trailing newline,
  `\d` matching Bangla digits, NBSP in `split()`, duplicate JSON keys (last wins), float
  operation order in `price_tokens`; `embed_audio_fields` pins which texts reach TTS, in order.
  Two quirks recorded in `next-steps.md` (cloze blanking with a stray `*`, empty-word textbook
  match). Not pure, left to route scenarios: `parse_json_with_healing` (AI heal),
  `format_http_error` (httpx errors).
  **D3d done** (6 files, 44 cases): `ai_circuit.timeline` (14 timelines; format in
  `python-server/tests/conformance/timelines.py`: call, repeat (run-length encoded), declare,
  close, seed, reset, status), `padded`, `gateway.normalize_usage`, `models.parse_registry` /
  `price_per_million` (with live prices) / `check_capability` (a `capability_error` kind with the
  message). Each timeline starts from a fresh breaker (the adapter zeroes `trip_total`; Kotlin
  uses a new instance). The TTS character limit is 99,999 (`int(4.0 / 4e-5)`). Three breaker
  findings recorded in `next-steps.md`.
  **D3g done** (haiku subagent; 2 files, 27 cases: `providers.openrouter.build_payload` and
  `parse_response`, from the recorded replies plus edge cases). Quirks pinned: list-of-parts
  content and an error body in a 200 reply both read as empty text; usage without token counts
  reads as zeros (and the gateway then priced it as a silent $0, see next-steps). A non-dict reply
  raises `AttributeError` (not fixturable; report only).
  **D3e done** (haiku subagent; 26 files, 234 cases: `settings_base`, `request_guard`,
  `language_resolver` settings-only rules, `log_redaction`). Quirks in `next-steps.md`.
  **D3f done** (OpenCode `kimi-k3.1-pro`; 12 files, 123 cases: `graded_story`, `lemma_index`,
  `texts_store.auto_title`, `tts`, `_limits`, `_helpers.strip_article`). Found the
  closing-quote bug in `split_paragraph` (fixed, 85de1a2); other quirks in `next-steps.md`.
  **D3a–D3g done.**
- Must not touch: `anki_defs/` code. If a function is not reachable purely, report it rather than
  refactor. Exception: D3d may add an injectable `now` where one is missing, with a test.

**D4 Constants as data** (sonnet)

- Scope:
  - `shared/data/limits.json` (new) and `shared/data/settings-fields.json` (new);
  - `python-server/anki_defs/services/{ai_circuit,settings_base}.py`, `routes/_limits.py`,
    `routes/_helpers.py` (stream constants), `graded_story.py` (story limits);
  - `shared/types.ts` (`CONFIRM_ABOVE_CALLS` imported from the JSON if the client build allows,
    else a test that they match);
  - `shared/DOCS/types-reference.md`.
- Do: the Python constants keep their names and are loaded from the JSON at import. Env
  overrides (`ANKI_DEFS_AI_*`) still apply on top. The add-on picks the files up through its own
  `SHARED_DIR` (check `anki-addon` packaging copies `shared/data`).
- Accept:
  - `npm run check:py`, `npm run check`, add-on pytest, and `scripts/build-addon.sh` all succeed.
  - `unzip -l` of the add-on shows `limits.json`.
  - `grep -n "limit=400" python-server -r` finds nothing.
- Must not touch: `android/`.
- **Status: done.** `shared/data/limits.json` has sections `aiBreaker` (windows with
  `cooldownSeconds` or `latch: true`, plan window, TTS char budget, refusal visibility,
  `bulkWorkers`, `confirmAboveCalls`), `stream`, `input` (every `_limits.py` cap), `reader` (it
  absorbs `reader-limits.json`, now deleted) and `story` (lengths, bounds, known-% range, levels).
  `settings-fields.json` also holds the mask (`maskChar`, `maskPrefixLength`). One Python loader,
  `services/limits.py`; constant names and `ANKI_DEFS_AI_*` overrides unchanged. The client reads
  `CONFIRM_ABOVE_CALLS`, reader limits, the story known-% bounds and the target-word cap from the
  JSON (`PreferencesTab` and `StoryPanel` lost their copies); `STORY_LENGTHS`/`STORY_LEVELS` stay
  literal for their union types, guarded by `client/src/lib/sharedLimits.test.ts`.
  **Port map**: `services/limits.py` is new (D9 must list it; Kotlin reads the JSON directly).
- Found while verifying: running `scripts/build-addon.sh` in this checkout turns Ian's dev
  install into a release layout (copies instead of symlinks). Run `scripts/install-dev.sh`
  afterwards (done for D4). ESLint linted `android/app/build/` after an Android build (fixed,
  5c1cb3f).

**D5 Shared DDL + schema fixture** (sonnet)

- Scope: `shared/schema/{session,texts}.sql` (new), `session.py` and `texts_store.py` (run the
  files' DDL; the legacy ALTER/rename migrations stay in Python), `shared_files.py` or `config.py`
  (the path), `scripts/conformance.py` (`schema` target),
  `shared/conformance/schema/fresh-db.json`, a pytest, and add-on packaging if it does not ship
  `shared/schema`.
- Do: the dump format is a sorted list of tables with `PRAGMA table_info` rows and
  `sqlite_master` index SQL, whitespace-normalized. Also test that a **legacy** database migrated by
  Python dumps the same as a fresh one (this guards Python migrations, not just Kotlin).
- Accept: `npm run check:py` and add-on pytest pass. `scripts/build-addon.sh` packages
  `shared/schema`.
- Must not touch: `android/`.
- **Status: done** (aabd4f5, merged 2026-12-01). Columns sort by name in the dump (migrated
  tables have a different column order). The legacy rename now runs before the added columns.

**D6 Route scenarios: format + Python harness** (sonnet)

- Scope: `shared/conformance/routes/` (format in `shared/DOCS/conformance.md`),
  `python-server/tests/test_route_scenarios.py`, `python-server/tests/scenario_fakes.py`.
- Do:
  - A scenario has `settings`, `anki` (decks, models with fields/templates, notes), `ai` (a list
    of scripted replies `{text, usage}` or `{error: "http_500"}`) and `steps` (request: method,
    path, json or multipart; expect: status, body matcher or the SSE event list).
  - `expectAiRequests` lists `{purpose, capability, system, user}` with exact strings or
    `{"$fixture": "<prompt fixture case>"}`. `expectUsage` gives the rows by meter/purpose.
  - Matchers: `{"$any": "string"|"number"|"id"}` and `{"$ignore": true}`. Bodies compare as parsed
    JSON.
  - The fake provider replaces only the provider function the gateway calls; the breaker and usage
    stay real.
  - Each scenario gets a fresh tmp `DATA_DIR` and a reset breaker.
- First scenarios:
  1. chat stream, one word → `card_preview`, `usage` and `done`, with 1 AI request;
  2. chat stream with a tripped breaker → a `circuit_open` event and 0 provider calls;
  3. a plain route with a tripped breaker → 429 `{error, notice}`;
  4. add a note, then GET it; DELETE is not a route (404) and the other notes stay;
  5. settings PUT then GET: a masked key, and `apiToken` stripped;
  6. a photo extract with `estimateOnly` → an estimate and 0 provider calls.
- Accept: `npm run check:py`.
- Must not touch: `anki_defs/` code (a missing injection seam is reported).
- **Status: done** (928a9c1, merged 2026-12-01). Format in `shared/DOCS/conformance.md`. Scenario 6
  uses `POST /api/photo/generate` (`/api/photo/extract` has no `estimateOnly`).

**D7 Kotlin enforcement + route parity** (haiku)

- Scope: `android/core/src/test/kotlin/.../enforcement/*.kt`, `android/route-status.json` (new).
- Do:
  - Source scans over `android/core/src/main` and `android/app/src/main` for the rules in
    Anti-drift item 7.
  - Route parity per item 5. Normalize Ktor `{param}` to `:param`.
  - `route-status.json` starts with every route except health/platform and decks/status in
    `pending`, and `excluded`:
    - `GET`/`POST /api/auth/token` ("the host owns the token on Android");
      (`GET /api/anki/models` and `/api/anki/models/:name/fields` stay `pending`: Ian keeps them for
      the headword-field picker; see Questions 9).
- Accept: `./gradlew :core:test`. A temporary `import okhttp3.OkHttpClient` in
  `routes/Common.kt` fails the build, and so does a temporary extra route (revert both).
- **Status: done.** Ktor 3.6.1 has no `getAllRoutes()`: `RouteParityTest` walks the routing tree
  through its public selectors and fails on a selector it does not know. Kotlin path parameters
  use the Python names (`{text_id}` ↔ `:text_id`). `route-status.json`: 71 contract routes, 4
  ported, 2 excluded, 65 pending. The rules are pure functions in `enforcement/SourceRules.kt`
  over a small lexer (`KotlinSource.kt`: code with comments and strings blanked, string literals
  separately); `SourceRulesTest` shows each rule firing (it found a lookbehind bug that let
  `-is:new` through). Broad catches are banned in all main code, not only around gateway calls.
  Both live checks (an `okhttp3` import in `Common.kt`, an extra route) failed the build.

**D8 Scripts + CI** (haiku)

- Scope: root `package.json` (`"check:android": "cd android && ./gradlew :core:test --console=plain"`),
  `.github/workflows/ci.yml` (a job: JDK 21, Gradle cache, `:core:test`; no SDK needed for
  `:core`).
- Accept: `npm run check:android` passes locally. The workflow YAML parses
  (`npx prettier --check`). The coordinator merges.
- **Status: done.** CI job `android-core` (Temurin 21, `setup-gradle`, `:core:test`; verified
  locally that `:core:test` needs no Android SDK). The `python-server` CI job also runs
  `conformance.py --check` and `unicode-text-table.py --check`. `python-server/.python-version`
  pins **3.12**: the Unicode table depends on Python's Unicode data, so CI and local must run the
  same minor version (bump the pin and regenerate the table together).

**D9 Port map** (haiku)

- Scope: `shared/conformance/port-map.json`, a pytest in `test_conformance.py`, and a Kotlin test.
- Do: every `anki_defs/services/**/*.py` module → `{kotlin: [...], fixtures: [...], status}`.
  Statuses come from the tables in this plan.
- Accept: both test suites pass. A new empty `services/foo.py` fails pytest (then revert).
- **Status: done.** 57 modules. Statuses gained **`partial`** (some Kotlin files exist: honest
  for half-ported modules such as `headwords`). Kotlin paths use `$core/` and `$app/`.
  `python-server/tests/test_port_map.py`: every module mapped, no stale entry, excluded needs a
  reason, every fixture file owned by exactly one module. `PortMapTest`: `ported` = all files
  exist, `partial` = some, `pending` = none (so a landed port must update its status). Both
  guards verified. Found on the way: `:core:test` did not declare the files it reads as inputs,
  so Gradle skipped it after a fixture-only edit (fixed, a1109ad).

### Phase 1 (MVP): add a card from Chat on the phone

"Done" means: on the emulator, then on Ian's phone, with the desktop off:

1. set the OpenRouter key and a language with a Chat deck;
2. look up a word in Chat;
3. add the card (the note type is auto-created);
4. see the note in AnkiDroid;
5. delete it in AnkiDroid by hand (the app cannot delete);
6. see the usage on the dashboard and the breaker banner state.

| id  | Task                                                                               | Model  | Deps                | ∥             |
| --- | ---------------------------------------------------------------------------------- | ------ | ------------------- | ------------- |
| M1  | Shared data snapshot, model registry, typed language files                         | sonnet | K0.3, D2            | ∥ M2a, M3, M4 |
| M2a | Settings: typed model, merge, settings-only language rules, secret-store interface | sonnet | D2, D3e, D4         | ∥ M1, M3, M4  |
| M2c | Language resolution: deck or code → language definition                            | sonnet | M1, M2a             | ∥ M5, M7, M8  |
| M2b | `KeystoreSecretStore` (app)                                                        | sonnet | K0.2                | ∥ everything  |
| M3  | Database (bundled SQLite, shared DDL) + session store                              | sonnet | D5, K0.2            | ∥ M1, M2a, M4 |
| M4  | AI circuit breaker                                                                 | sonnet | D3d, D4             | ∥ M1, M2a, M3 |
| M5  | Gateway, OpenRouter provider, usage, chat AI calls                                 | sonnet | M1, M3, M4, D3g     | ∥ M6, M7      |
| M6  | Prompt building (all builders)                                                     | sonnet | M2c, D3b            | ∥ M5, M7      |
| M7  | Card extraction, note types, JSON healing                                          | sonnet | M1, D3c             | ∥ M5, M6      |
| M8  | Headwords, Anki engine, note-type sync, word cache (dup set)                       | sonnet | K0.6, D3a, M3       | ∥ M5–M7, M9\* |
| M9a | `AnkiDroidTransport` reads                                                         | sonnet | K0.6                | ∥ M9b, M9c    |
| M9b | `AnkiDroidTransport` note + media writes                                           | sonnet | K0.6                | ∥ M9a, M9c    |
| M9c | `AnkiDroidTransport` note types + sync                                             | sonnet | K0.6                | ∥ M9a, M9b    |
| M10 | Kotlin route-scenario harness (runs `shared/conformance/routes/`)                  | sonnet | D6, K0.4            | ∥ M5–M9       |
| M11 | Routes: settings, session, usage series, `/api/ai/circuit`, models/prices          | sonnet | M2a, M3, M4, M10    | ∥ M12         |
| M12 | Routes: anki (notes add/get, search, health-check, languages, templates, sync)     | sonnet | M8, M10             | ∥ M11         |
| M13 | `Sse.kt` + 429 handler + chat routes (stream, relemmatize, shorten, distractors)   | sonnet | M5, M6, M7, M8, M10 | –             |
| M14 | Android guard: token always, cookie, Host/Origin/fetch-site                        | sonnet | M2b, K0.5           | ∥ M11–M13     |
| M15 | Install script + phone run                                                         | haiku  | M14                 | ∥ M16         |
| M16 | End-to-end card on the emulator                                                    | sonnet | M9\*, M11–M14       | –             |
| M17 | Docs: `android/CLAUDE.md`, file maps, INDEX, api-contract, security-audit          | haiku  | M16                 | –             |

Shared acceptance for every `:core` port task:

- `./gradlew :core:test` passes, and the task's fixture functions **move from pending to the
  registry** (the pending list shrinks; `git diff` shows it).
- Each port is an **idiomatic Kotlin translation, not a transliteration** (Ian, 2026-12-01).
  The goal is equal or better behavior, never line-for-line matching. Where natural Kotlin would
  beat a Python quirk, fix the quirk in Python and the fixture in the same commit (one spec, no
  silent divergence). Kotlin naming conventions throughout, and code split the way that is
  natural for Kotlin. Behavior must match (the fixtures decide), but the code is what a Kotlin developer would
  write: data/sealed classes and enums instead of dicts and string tags, null safety instead of
  `.get(..., default)` chains, extension functions, `when`, immutable collections, a `Result` or
  sealed outcome where Python returns `None`-or-value, typed models parsed once at the edge
  (kotlinx.serialization) instead of passing `Map<String, Any?>` through the core. Don't keep
  Python's module layout, private-underscore helpers or names when a Kotlin shape is clearer.
  Only the fixture adapter speaks the JSON-dict language. A KDoc line points to the Python
  reference, so a reviewer can find the counterpart.
- **The worker decides the design; the reviewer checks it against the idiomatic rule.** Each
  task's "Reference" names the Python module to read for behavior and edge cases; it is a
  reference implementation, not a template. Task text states what must be achieved (behavior,
  fixtures, invariants, the I/O boundary). "Natural shape" hints are suggestions. A port that
  passes the fixtures but mirrors Python's structure fails review.
- Time comes from an injected `Clock`, never `System.currentTimeMillis()` in logic, and
  fixture timelines drive it.
- No `catch (e: Exception)`.
- Routes answer with `@Serializable` response models through `respondJson` (never a hand-built
  `JsonObject`), and logic lives in top-level functions, extensions and classes, not in
  module-named grab-bag `object`s (examples: `server/routes/Common.kt`, `anki/Headwords.kt`).
- Test registry adapters raise errors through `Registry.run`, which maps specific exception
  types; tests follow the same no-broad-catch rule.

**M1 Shared data, model registry, language resolution** (sonnet)

- Scope: `core/.../shared/*.kt`, tests.
- Reference: `shared_files.py`, `models.py`, `language_resolver.py`.
- Achieve:
  - Every shared file (prompts, languages, defaults, `shared/data/*`) is read through
    `AssetSource` once into an immutable snapshot that the rest of `:core` receives by injection.
    Android assets never change, so there is no per-request pinning and no reload.
  - The model registry (capabilities, limits, pricing, live-price override) is a typed model,
    with the capability guard (a vision route with a non-vision model is a 400-class error).
  - The built-in language files (`shared/languages/*.json`) load as typed language definitions,
    keyed by code. Settings-dependent resolution is M2a and M2c, not here.
- Natural shape: `@Serializable` data classes parsed once at load, a `ModelCapability` enum.
- Accept: the `models` fixtures leave pending.

**M2a Settings** (sonnet)

- Scope: `core/.../settings/*.kt`, tests.
- Reference: `settings_core.py`, `settings_base.py`.
- Achieve:
  - Settings merge in the order defaults < stored < secrets (no env on Android).
  - Masking, language and update normalization, stripping masked keys and clamping behave as the
    `settings_base` fixtures say. The server-owned and secret field sets come from
    `settings-fields.json`, never literals.
  - Every store read and write, and each save as a whole, runs under one lock. The file is
    written atomically (tmp + `ATOMIC_MOVE`). Secrets go only to `SecretStore`.
  - The settings-only language rules over `Settings` (a deck's language by its own mapping or
    nearest mapped ancestor, a custom language entry, the primary language code, a language's
    chat deck) as the `language_resolver` fixtures say. They need no language files.
  - The keyring "insecure consent" fallback is **excluded** (Keystore is always present): mark it
    in the port map.
  - The I/O boundary: a small store interface for the JSON file and the `SecretStore` interface.
- Natural shape: a typed `Settings` data class (a kotlinx.serialization model) with a pure merge
  function, a list of language configs, and updates as a typed patch. JSON maps appear only in
  the fixture adapter and for genuinely open fields.
- Accept: the `settings_base` and `language_resolver` fixtures leave pending, plus a test that a
  secret is never written to `settings.json`.

**M2c Language resolution** (sonnet; after M1 and M2a)

- Scope: `core/.../shared/` or a `language/` package (the worker picks), tests.
- Reference: `language_resolver.py` (`known_language`, `resolve_language`, `language_for_deck`,
  `default_language`; `get_available_languages`). The `get_*` wrappers only add `get_settings()`.
- Achieve: a deck or a language code resolves to one language definition: the built-in file
  (exact, then base code), a custom language from settings (the generated definition under its
  name), the primary-language fallback for an unmapped deck; an unknown code is `null` for a
  lookup and the generated definition for a resolution. Pure over M1's snapshot and M2a's
  `Settings`. (The TTS locale is `tts.resolve_locale`, not this task.)
- Fixtures (added 2026-12-01, Python-first): `language_resolver.default_language`,
  `known_language`, `resolve_language`, `language_for_deck`. The last three compare the resolved
  language's `{code, name}`; `default_language` pins the generated text in full.
- Accept: those fixtures leave pending.

**M2b KeystoreSecretStore** (sonnet)

- Scope: `app/.../KeystoreSecretStore.kt`.
- Do:
  - AES-256-GCM key in AndroidKeyStore (no user auth), with ciphertext and IV in private
    SharedPreferences.
  - A decryption failure (a key lost after a restore) returns `null` and logs the **field name
    only**.
- Accept:
  - On the emulator after M11: save the dummy key `sk-or-v1-TEST…` in Settings.
    `run-as … grep -c openRouterApiKey files/anki-defs/settings.json` returns 0.
  - After force-stop and relaunch, Settings shows `••••••••…TEST`.

**M3 Database + session store** (sonnet)

- Scope: `core/.../db/{Database,Session}.kt`, tests.
- Reference: `session.py`.
- Achieve:
  - Open `filesDir/anki-defs/session.db` with the bundled driver and run `shared/schema/*.sql`.
    One connection behind a Mutex; a multi-statement write holds the lock.
  - The same data operations as the Python session module: cards, pending, usage log (record a
    usage row, usage for the breaker's seed, totals, series, breakdown, reset marker), history
    search, word cache, language lemmas and names, app meta.
  - Legacy migrations are excluded.
- Natural shape: a `Database` wrapper with `suspend` `read`/`write` blocks, small repositories
  per concern, typed row classes (`UsageRow` using `cost/Meter.kt`), no raw `Map` rows. Times
  come from the injected `kotlin.time.Clock`. Does not import the breaker (M5 adapts usage rows
  to the breaker's seed input).
- Accept: the schema-dump test equals `shared/conformance/schema/fresh-db.json` (texts tables
  included, created but unused until P1). Session round-trip tests pass.

**M4 AI circuit breaker** (sonnet)

- Scope: `core/.../cost/AiCircuit.kt`, tests.
- Reference: `ai_circuit.py`.
- Achieve: the whole breaker behavior in "Cost safety port": storm windows and latches, work
  plans, TTS windows and the character budget, seeding from usage rows, status, reset and the
  notice payload. Constants come from `limits.json`. An injected `Clock`. Thread-safe.
- Natural shape: `cost/Meter.kt` (exists), a `Window` data class, a `sealed interface` check
  result, a seed input type of its own (meter, age seconds, cost USD; it does not import `db/`),
  and an `AiCircuitTripped` that carries the notice (kept outside the exception families routes
  catch; see "Cost safety port"). `kotlin.time.Clock` injected; the timeline fixtures' `at`
  drives a fake clock.
- Accept: every `ai_circuit` fixture passes.

**M5 Gateway, OpenRouter provider, usage, chat AI calls** (sonnet)

- Scope: `core/.../cost/{Gateway,Usage}.kt`, `ai/Ai.kt`, `ai/providers/OpenRouter.kt`, tests.
- Reference: `gateway.py`, `ai.py`, `providers/openrouter.py`, `_utils.py` (usage and pricing).
- Achieve:
  - The order and `NonCancellable` rules in "Cost safety port".
  - The OkHttp client is built in the OpenRouter provider only, with no retries.
  - The gateway takes a provider interface: the real one in production, a scripted one in
    tests. A started call is recorded exactly once, and usage is summed across calls, never
    overwritten.
  - Request payload and reply parsing follow the `providers.openrouter` fixtures; usage
    normalization follows the `gateway.normalize_usage` fixtures.
  - The stale-price refresh (free).
  - Typed AI calls for JSON and text completions plus the chat-feature calls. The rest come in
    the parity tasks.
- Natural shape: a `sealed interface` for the outcome of a call, a `Usage` data class,
  `suspend` functions, an `Ai` facade over the gateway.
- Tests:
  - a cancelled coroutine before the call → 0 provider calls and 0 usage rows;
  - cancellation during the call → the call completes and 1 usage row;
  - a tripped breaker → 0 provider calls;
  - an unknown price → `priced=false`, cost null.
- Accept: the enforcement test (D7) passes with the real provider.

**M6 Prompt building** (sonnet): every prompt the app sends is built from the shared templates.
Reference: `prompt_builder.py`. Achieve the substitution and per-feature assembly that the
`prompt_builder` fixtures pin. Natural shape: one function per feature over a typed language
definition. Accept: every `prompt_builder` fixture passes, with exact strings.

**M7 Card extraction, note types, JSON healing** (sonnet): validating card responses into
previews, rendering note types with their fields, templates and audio embedding, and parsing model
JSON with healing (at most one extra call, through the gateway, never a retry). Reference:
`card_extraction.py`, `note_types.py`, `_utils.parse_json_with_healing`. Natural shape: sealed
types for a validated or rejected response, `CardPreview` and note-type definitions as typed
models. Accept: fixtures.

**M8 Anki engine, headwords, note-type sync, word cache** (sonnet)

- Scope: `core/.../anki/*.kt`, plus a fake transport in tests (an in-memory Anki that implements
  the same search subset as the Python scenario fake).
- Reference: `headwords.py`, `anki_engine.py`, `note_type_sync.py`, `word_cache.py`.
- Achieve:
  - Headword and deck-scope rules, the duplicate-check and known queries, and all Anki search
    syntax live in one place (`Headwords.kt` while the enforcement rule names it).
  - The engine makes every decision (card creation, word search, known words, language note-type creation, template versions) over the
    transport and note-type store interfaces; transports only read and write.
  - Note-type create, migrate and template-check logic is shared by the engine through the
    note-type store interface.
  - The word cache keeps the whole-deck duplicate set with its TTL refresh and adding a word.
    (The studied set and the paid index build come in Phase 2.)
- Natural shape: a transport interface with typed `NoteInfo`/`CardTemplate` (already in
  place), `Clock` for the TTL.
- Accept: fixtures, plus Kotlin engine tests for the behavior that `test_note_type_sync.py` and
  the duplicate-set parts of `test_word_cache.py` check (the behavior, written as Kotlin tests).

**M9a/b/c AnkiDroidTransport** (sonnet ×3)

- Scope: `app/.../AnkiDroidTransport.kt` (each task owns its methods), `AnkiDroidContract.kt`,
  and, for M9b only, the FileProvider (`res/xml/file_paths.xml`, manifest `<provider>`).
- Do: implement the interface from K0.6 (read and write I/O only; the interface decides the
  method names). **No decisions and no search syntax** (enforced).
  - **M9a reads**:
    - `find_notes` (`notes` URI, `_id`, selection = the query as given);
    - `notes_info` (`notes_v2`, `id in (...)` in chunks of 500; the result shape is
      `{noteId, modelName, tags, fields:{name:{value, order}}}`, in input order, skipping missing
      ids);
    - `model_names`, `field_names` (split on `\x1f`), `read_model` (templates + CSS).
  - **M9b writes**:
    - `add_note` (deck name → id, fields ordered by the model's field order);
    - `store_media`: write to `cacheDir/media-out/`, grant read to `com.ichi2.anki`, insert
      `file_uri` + `preferred_name` without the extension, **fail on a rename**, delete the temp
      file.
  - **M9c note types**: `create_model` (insert, then write each template), `add_fields`,
    `write_templates_and_css`, and `sync` (`DO_SYNC` Activity, `FLAG_ACTIVITY_NEW_TASK`).
- Accept (each): a debug-only instrumented smoke or curl, once M12 lands.
  - M9a: `/api/anki/search` returns notes after M9b adds one.
  - M9b: add one note in "Default".
  - M9c: the card add creates `<prefix>-<lang>-vocab`, and the template check reports it current.

**M10 Kotlin scenario harness** (sonnet)

- Scope: `core/src/test/.../scenarios/*.kt`.
- Reference: `python-server/tests/test_route_scenarios.py` and `scenario_fakes.py` for the
  fakes' behavior; the format is `shared/DOCS/conformance.md`.
- Do: run every `shared/conformance/routes/*.json` through `testApplication` with `FakeTransport`,
  the scripted provider, a temp data dir and a fresh breaker. Same matchers as D6. A scenario whose
  routes are all `pending` is skipped and reported; a scenario that touches a ported route must
  pass.
- Accept: the harness runs; no scenario passes yet beyond health/decks.

**M11 Settings/session/usage routes** (sonnet): the HTTP behavior of the settings, session and
usage routes and `/api/models/prices` (request and response shapes of `shared/api-routes.json` and
`shared/types.ts`; masking; server-owned fields stripped). Reference: `routes/settings.py`,
`session.py`, `usage.py`. Routes are thin over the typed services. Accept: scenarios 5 and the usage/session scenarios pass
(add one session and one usage scenario in this task, generated through the Python harness first).
`route-status.json` shrinks.

**M12 Anki routes** (sonnet): the HTTP behavior of the anki routes except `comprehensibility`
(parity area 2). Reference: `routes/anki.py`. Routes reach Anki only through the engine. Accept: scenario 4 passes, plus a duplicate-check scenario (add it, Python first).

**M13 SSE + chat** (sonnet)

- Scope: SSE support (`server/Sse.kt` while the enforcement rule names it), the `StatusPages` 429
  handler, and the chat routes.
- Reference: `routes/_helpers.py` (`sse_event`, `sse_stream`), `routes/common.py`, `routes/chat.py`.
- Achieve: the wire format and events of `shared/events.ts`; heartbeat 10 s and cap 10 min from
  `limits.json`; cancel on disconnect (checked before each paid call); the `circuit_open`,
  `error` and capability mappings; the breaker trip reported only here and in the 429 handler.
- Natural shape: a `Flow` of typed server events (a `sealed interface` matching
  `shared/events.ts`) collected into the byte writer, with the breaker mapping at the collector.
- Accept:
  - Scenarios 1–3 pass.
  - A Kotlin test: the client disconnects before the AI step → 0 provider calls.
  - A heartbeat test with a virtual clock.

**M14 Android guard** (sonnet)

- Scope: `server/RequestGuard.kt`, `app/.../DefsApp.kt`, `MainActivity.kt` (the cookie only).
- Do:
  - The host, origin and fetch-site decisions follow the `request_guard` fixtures for loopback
    names (reference: `request_guard.py`; the DNS and Tailscale rules do not apply).
  - **Every `/api/*` request needs the token** (cookie or bearer, constant-time compare). The token
    is 32 random bytes, stored in `SecretStore` and created on first run.
  - In debug builds only, write it to `files/anki-defs/debug-token` for adb tests.
  - `MainActivity` sets the cookie `anki_defs_token=<t>; Path=/; HttpOnly; SameSite=Strict` for
    `http://127.0.0.1:28737` and calls `flush()` before `loadUrl`.
  - The SPA and static files need no token, so the page can load.
- Accept:
  - `curl -s -o /dev/null -w '%{http_code}' localhost:28737/api/settings` → **401**.
  - With `-H "Authorization: Bearer $(run-as … cat …/debug-token)"` → 200.
  - A wrong cookie → 401.
  - The WebView loads Settings (screenshot).
  - `logcat -d | grep -c <last 8 chars of token>` → 0.

**M15 Install script + phone run** (haiku)

- Scope: `scripts/android-install.sh`, `android/DOCS/emulator.md` (phone section).
- Do: `./gradlew :app:assembleDebug`, then `adb -s <serial> install -r`, then print the device ABI.
- Accept: installs on the emulator. Ian runs it on the Pixel (USB or wireless debugging) and the
  cold start is recorded here.
- **Status: emulator done** (2026-12-01): `scripts/android-install.sh --launch` installs the 9.6 MB
  APK on `emulator-5554` (x86_64), cold start 630 ms to the first frame. Waiting on Ian's Pixel run.

**M16 End-to-end card on the emulator** (sonnet)

- Scope: none (a test pass). Fixes go back as follow-up tasks to the owning scope.
- Precondition: Ian has entered a **low-limit** OpenRouter key in the emulator's Settings. Card
  audio is **off**.
- Do:
  1. Settings → Languages: add Bangla with Chat deck "Default".
  2. In Chat, look up one word: **exactly 1 paid call**.
  3. Add the vocab card.
  4. Check: `/api/anki/search` shows the note, and a screenshot of AnkiDroid's Browse shows it.
  5. Delete it in AnkiDroid by hand (the app cannot delete).
  6. The Usage dashboard and `/api/session/usage` show exactly 1 call with a cost.
- Cost: **≤ 3 paid calls in total** (1 + at most 1 heal + 1 spare). On any failure, stop and
  report; never re-run a paid step.
- Accept: screenshots and numbers in "MVP results" in this file.

**M17 Docs** (haiku): `android/CLAUDE.md` (module rules, build/test commands, the drift rule
pointer), `android/DOCS/file-map.md`, `DOCS/api-contract.md` (platform `android`; Android guard
mode), `PLANNING/security-audit.md` (the loopback finding and its fix), and the INDEX row. Accept:
`npx prettier --check` on the changed Markdown.

- **Status: done** (2026-12-01, by the coordinator, before M16 since M16 waits on Ian's key):
  install command in `android/CLAUDE.md`, file map brought up to date, api-contract "Android"
  section (guard mode, excluded token routes, settings storage), security-audit "Update
  2026-12-01" (the NanoHTTPd findings are historical), INDEX row. Add "MVP results" after M16.

### Phase 2: parity (outline; the coordinator refines each area into tasks when it gets there)

Each area below has a goal and an acceptance bar. It is not yet a task list: break it into
≤ ~1 h tasks, in the style of the MVP, when you reach it. Python modules named here are the
reference implementation for behavior; each area's Kotlin is designed per the idiomatic rule. The order is a recommendation (guidance).

The acceptance bar for every area:

- The area's routes leave `pending` in `android/route-status.json`, and its functions leave the
  Kotlin pending list.
- Route scenarios for those routes are written through the **Python harness first**, and then pass
  in Kotlin.
- No paid call beyond the area's stated budget. Paid calls on the emulator happen only after Ian has
  entered the low-limit key.

1. **Reader Texts** (free).
   - Goal: the Texts store and its files (content-addressed, saved together with the rows that
     name them so no file goes missing), recordings, marks, the texts routes (all except `/read`)
     and the names route. Reference: `texts_store.py`, `text_files.py`, `routes/texts.py`,
     `routes/names.py`.
   - Acceptance: the Reader library, pages, marks and recordings work in the WebView.
   - Budget: 0 paid calls.
   - Tasks (2026-12-04):
     - **R1 Texts store and files**: done (2026-12-04, 1ae3d5b, merged 9dda5f6).
     - **R2 Texts and names routes**: done (2026-12-04, d94160e, merged 3050a31). 18 routes, 9
       scenarios; the scenario format gained `PATCH`, step `capture` + `{{var}}`, and
       `contentType`/`bodyBase64`. `Range` requests on stored files are Kotlin-tested only (the
       format has no request headers).
     - **Quality pass** after Phase 1 + area 1 (2026-12-04): Q1 (5e670e5, 77e82e3) fixed
       review findings (paid-call error mapping, storage errors, Keystore/start-up robustness,
       WebView origin check, settings off the request thread) and cleanups; the merge pass moved
       `tooLarge` out of `server/` (the store used it), gave the Reader enums one wire spelling and
       one set of JSON-value helpers. **Q2** done: `Limits` parses `limits.json` once (`SharedFiles.limits`) and the five section
       parsers are gone; the constants written in both languages (token defaults, price refresh ages,
       single-word limit, parallel lookups, provider timeouts, word-cache TTL, session page bounds)
       are in new `limits.json` sections `ai`, `chat`, `wordCache`, `session`. `DEFAULT_LANGUAGE_CODE`
       stays in both (not a limit; no shared home).
     - **R3** done (2026-12-05, coordinator, 0 paid calls; usage stayed at 2 requests). On the
       emulator, in the WebView: paste text → Read saves a Text and opens it; the library lists
       it (with its recording count) and reopens it after an app restart on the last page; Pages
       sheet: add text page, move up, delete; marks (`lookedUp` underline, `added` dotted) and an
       uploaded recording (PUT/POST through the API) show on reopen, and it plays; a Bengali Text
       renders; deleting a Text removes its stored audio file. **Found:** the host set no
       `WebChromeClient`, so every `window.confirm` answered false and silently did nothing (page
       and Text delete, bulk add, the leave guard, the paid estimate confirms of PDF/photo/story
       audio). `MainActivity.HostChromeClient.onJsConfirm` shows a native dialog (Back = cancel);
       verified Cancel keeps and OK deletes. Not covered here: the AudioBar's Record (area 8) and
       Upload (needs `onShowFileChooser`, area 3).
2. **Known words and comprehensibility.**
   - Goal: the known-word check (reference `known_check.py`), the studied set (`WordCache.studiedWords`, sentence forms),
     `lemma_index` (cache first, backoff, `work_plan`), and `/api/anki/comprehensibility` with
     `indexBuildCalls`/`confirmIndexBuild`.
   - Acceptance: an unconfirmed build makes 0 provider calls (scenario). The paid build is tested
     only with the scripted provider. On the emulator, estimate only.
   - Budget: 0 paid calls.
   - Tasks (2026-12-05):
     - **Spec** (coordinator): scenarios `comprehensibility-free-from-cache` (studied, suffix,
       deck-but-unstudied and name words with no call), `comprehensibility-lemmatize-once` (one
       call, then the language cache answers) and `comprehensibility-deck-index-build` (the small
       opt-in build, one call, attempted once per deck), Python first. The size gate (an
       unconfirmed build of more than `confirmAboveCalls` calls makes none) needs > 750 uncached
       headwords, too large for a scenario file: it is a `:core` unit test against the real
       gateway with a scripted provider, as in Python (`test_comprehensibility.py`).
     - **K1** classify, new words, language code (pure; sonnet): done 2026-12-05 (ecf936e).
     - **K2** lemma index service, `Ai.lemmatizeBatch`, the studied set and index build in
       `WordCache`, and the route: done 2026-12-05 (coordinator). The chunk size and failure
       backoff moved to `limits.json` (`lemmaIndex`) for both backends. Kotlin reads a language's
       lemmas and names from SQLite per request (no in-memory copy to go stale; the names route
       writes the same table). The index build is a `DeckIndexer` only the comprehensibility route
       passes to `WordCache.refresh` (when `aiDeckLemmatization` is on). `LemmaIndexTest` covers
       the size gate, backoff, the too-large passage and a malformed reply; the three scenarios
       pass in Kotlin.
     - **Emulator** (0 paid calls): passed 2026-12-05. On AnkiDroid's collection a Text with a
       studied word, an unstudied deck word and a word marked as a name: Highlight unknown showed
       50%, the name unmarked, the new word underlined; the route answered `cache_check`
       {3,3,0} and `done` with usage null, and 400 for empty `forms`. Usage stayed at 2 requests.
       **Area 2 done.**
3. **Photos and Reader page reading.**
   - Goal:
     - the WebView file chooser and camera (`onShowFileChooser`, TakePicture + FileProvider; no
       client change);
     - the photo routes (upload sniffing and caps as in `read_photos`; extract, generate and the two cloze
       routes);
     - `POST /api/reader/texts/:id/read` (`estimateOnly`, `require_confirmation`, `work_plan`,
       ≤ 50 pages, skip pages another job is reading).
   - Budget: ≤ 3 paid calls in total, each confirmed by Ian in the UI.
   - **K3 done 2026-12-05 (code and 0 paid calls).** Spec first: scenarios `photo-extract-pairs`,
     `photo-extract-malformed`, `photo-refused-before-call` (missing, surplus and non-image upload,
     non-vision model, empty transcription and pairs), `photo-cloze-pipeline`,
     `photo-cloze-extract-malformed`, `photo-generate-cards`, `reader-read-pages` (estimateOnly,
     the 409 gate, a two-page read = two calls, a read page is not read again) and
     `reader-read-refused`. Fixed in Python and the spec together: a reply that is not JSON is a
     500 with a fixed message (was the parser's text); pairs are cleaned by one rule (a non-blank
     string `word`, a string `definition` else empty; null used to become `"None"`); cloze items
     are lists or none; `split_title_line` shares `_clean_title` with the title suggestion; the
     photo `deck`/`instructions` fields are stripped; a generate pair without a word is a 400
     (was a `KeyError` 500); the chunk size is `limits.json` `photo.generateChunkSize`.
     Kotlin: `Photo.kt`, `PhotoCards`/`CardStream` (the card steps PDF extraction shares),
     `PageReading` (claims pages so another job's page is skipped), `PhotoCalls.kt`,
     `Particles.kt` (`strip_article`, fixture now run), `readPhotos` shared with the Reader's
     uploads. `:app`: `onShowFileChooser` (system picker, or the camera for `capture`, one chooser
     at a time, always answered once) with a cache file lent through the app's one FileProvider (`<id>.files`). It uses
     `startActivityForResult` because `MainActivity` is a plain `Activity`
     (`ActivityResultContracts` needs a `ComponentActivity`). Emulator 2026-12-05 (free): the picker
     opens, cancels and reopens; the camera's photo reaches the crop step. Two bugs found on the way:
     two FileProviders of the same class made the camera crash on save (`SecurityException`; one
     provider now, `CacheFiles.kt`), and the client's image compression ran in a worker that loads
     its library from a CDN, which the CSP blocks, so in the WebView the photo never arrived
     (`useWebWorker: false`; no third-party fetch on any backend). **Paid emulator check done
     2026-12-05 (cf3d328, 3 calls):** a rendered Bengali word list → `/api/photo/extract` gave the
     three pairs (1 call); `/api/photo/generate` for one pair streamed `usage`, one preview, `done`
     (1 call); a one-photo Text: `estimateOnly` 1, the read filled the page with the exact text
     (1 call), a second estimate 0. Left: the camera on the Pixel.
4. **PDF** (scout, extract; the client parses the PDF with pdfjs).
   - Budget: 0 paid calls (`estimateOnly` + scenarios).
   - Tasks:
     - **Spec**: done 2026-12-05. Python first: the batch size and scout token formula moved to
       `limits.json` (`pdf`); `planned_calls` (the confirmation gate's estimate) is public with a
       fixture whose cases fail on a wrong line split (Python `splitlines`/`strip`); a section
       without an id is a 400 instead of a `KeyError` 500; the exercise refusal no longer probes
       the filesystem for a prompt that does not exist. The scenarios found that every SSE route's
       early 400 went out as `text/html` (Kotlin already sends `text/event-stream`): one
       `_helpers.sse_refusal` now serves all six. Scenarios `pdf-scout`, `pdf-extract-gate`
       (free), `pdf-extract-passage`.
     - **K4**: done 2026-12-05 (sonnet worker, 34b3572). Shared on the way: `Ai.cardsFromReply`
       (parse, one repair, validate; Chat and PDF), `AnkiEngine.searchWords`, `requireConfirmation`
       (the 409 gate, ready for photo and `/read`), `respondSseRefusal`, `PyStr.splitlines`.
       **Area 4 done** (0 paid calls). `log_redaction` was ported alongside (f682983).
     - **Follow-ups found by the port** (both backends, spec first):
       - Cost: decided and done 2026-12-05: a declared plan is a ceiling (`PlanExhausted`);
         `padded` is the job's whole repair allowance.
       - Done: a non-extractable type (`prose`) streams `skipped` and then `done` (scenario step);
         every passage batch, a short glossary included, gets its glossary as non-blank lines.
       - Kept: a card reply that fails validation reaches the PDF client as the validator's
         message, while Chat says "Failed to parse AI response as JSON". Wording only; the
         validator's message is the more accurate one.
5. **TTS and card audio.**
   - Goal: TTS (reference `tts.py`), the OpenRouter and Google providers (KurdishTTS not now, question 8),
     `/api/tts/*`, `Gateway.synthesizeSpeech`, `embed_audio_fields`, `store_media` (mp3), and
     WebView autoplay.
   - AnkiDroid 2.25.3 stores every media insert as `<name>_<random>.<ext>`: resolved
     (2026-12-04), `store_media`/`storeMedia` return the stored name in both backends and the
     `[sound:…]` reference uses it.
   - Acceptance: the chat speaker plays, and a card's audio plays in AnkiDroid.
   - Budget: ≤ 2 paid calls.
   - **K5 done 2026-12-05** (0 real paid calls; scripted speech only). Spec first: scenarios
     `tts-speak`, `tts-speak-refused`, `tts-speak-no-key`, `tts-speak-failure`,
     `tts-speak-breaker-open`, `tts-providers-check-voices`, `tts-card-audio`; both harnesses gained
     `tts` (scripted clips), `expectTtsRequests` and `breaker.meter`. Pure fixtures `tts.*` are
     wired. `Gateway.synthesizeSpeech` (tts meter, units = code points, cost = characters x model
     price, unpriced for Google), `Speech` (dispatcher, clip cache, one lock per clip),
     `HttpSpeech` (OpenRouter and Google), `/api/tts/*`, `_ttsEffective`, and card audio through
     `AudioClips` on `AnkiEngine` (the `[sound:…]` reference uses the stored name).
     Spec changes made on the way (Python and fixtures together): `limits.json` `tts`
     (`maxSpeakChars`, `cacheMaxBytes`: no literal 500 in two languages); the provider metadata is
     `shared/data/tts-providers.json` (a Python test checks the provider classes against it);
     messages use plain quotes instead of Python `repr` (`Unknown TTS provider: 'x'`, no
     `language None`); `tts.language_entry` fixtures use real entry fields, and the unreachable
     "integer `ttsLocale`" case is gone (save-time normalization drops it). `resolve_locale` in
     Kotlin now falls back to the base-code entry like Python.
   - KurdishTTS and MMS are listed but unavailable on Android, so a language set to them speaks
     with the browser voice (`available: false` in `/api/tts/providers`).
   - **Paid emulator check done 2026-12-05 (cf3d328, 2 calls):** a voice's speaker in Settings
     (sarah, ElevenLabs via OpenRouter) played in the WebView (one tts row; `AudioTrack` delivered
     ~2.6 s); a vocab note with TTS on and no example got `WordAudio`
     `[sound:anki-defs-<hash>_<random>.mp3]`, the name AnkiDroid stored, and that file is in
     `collection.media` (1 tts row; `ExampleAudio` empty, no call). Not looked at: the card
     playing inside AnkiDroid's reviewer.
6. **Graded story** (reference `graded_story.py`; `/api/reader/story`).
   - Budget: ≤ 2 paid calls (1 + at most 1 heal).
   - **K6 done 2026-12-05** (0 paid calls so far). Spec: scenarios `reader-story-generate`
     (saved Text, code-decided and glossed new words), `reader-story-heal` (one repair; still
     malformed is 2 paid calls and an error; JSON without paragraphs is 1 call and an error) and
     `reader-story-refused` (every 400, before any call), plus a prompt case for the scenarios.
     `limits.json` gained `story.maxOutputTokens` and `tts.maxSpeakChars` (Python's literals
     `STORY_MAX_OUTPUT_TOKENS` and `MAX_SPEAK_CHARS` read them). Kotlin: `reader/GradedStory.kt`,
     `ai/GradedStory.kt`, `server/routes/Story.kt`; `StoryRouteTest` proves at most 2 calls when
     every reply is malformed. **Paid emulator check done 2026-12-05 (cf3d328, 1 call):** with
     32 studied notes (added through the app, then Set due date in AnkiDroid), an 80-word A2
     story was one call with no repair, saved as a Text and shown in the Reader with its new-word
     chips. Code-decided new words the model did not gloss (inflected forms such as `আমার`) show
     without a gloss, as the spec says. Opening it ran the Reader's "Highlight unknown" check
     (on from an earlier session): one lemmatize call, by design (`useComprehensibility`, one
     attempt per passage). Idle 2 min afterward: no further usage, breaker closed.
     Known difference: a body that is not valid JSON is a 400 `error` event in Kotlin; bottle
     answers its own JSON 400 in Python.
7. **The rest of the routes**: translate passage, title suggestion, prompts preview.
   - Budget: 0 paid calls (scenarios).
   - Tasks:
     - **Spec**: done 2026-12-05. The translate sentence cap and the 60-char title cap moved to
       `limits.json` (`input.translateSentences`, `reader.suggestedTitleChars`); Python's
       "keep in sync" copy is gone. Scenarios `prompts-preview`, `translate-passage`,
       `reader-title-suggestion` (Python harness; skipped in Kotlin until the routes exist).
     - **K7**: the three routes, `Ai.suggestTextTitle` and `Ai.translatePassage` in Kotlin: done
       2026-12-05 (sonnet worker, f03b2eb). A missing or unknown language falls back to the
       primary one (`LanguageResolver.knownOrPrimary`); the preview always renders in the primary
       language, as Python does. **Area 7 done** (0 paid calls; the scenarios run in Kotlin).
8. **Recording**: `RECORD_AUDIO` + `onPermissionRequest` for `getUserMedia`.
   - Acceptance: the Reader AudioBar records 3 s. A denied permission shows the client's own error.
   - Done 2026-12-05 (emulator). `onPermissionRequest` grants only `RESOURCE_AUDIO_CAPTURE`, only
     to our origin, asking for `RECORD_AUDIO` on the first recording (one pending request). Deny
     showed the client's "Permission denied"; allow recorded 8.7 s, saved as `audio/webm` on the
     page. Found on the way: without `MODIFY_AUDIO_SETTINGS` the WebView refuses the device
     ("Could not start audio source"; logcat `cr_media: Requires MODIFY_AUDIO_SETTINGS`).
9. **Background work.**
   - Goal: measure whether a 1–2-page read survives 60 s in the background. If Android kills it,
     add a foreground service for the duration of every SSE job (question 5). Usage is still
     recorded for every call that ran.
   - **Code done 2026-12-05 (0 paid calls):** every `respondEventStream` is one job, entered before
     its first event and left on completion, failure or client cancellation; refusals are not jobs.
     `ActiveJobs` is thread-safe and reports only 0 → 1 and 1 → 0 to the app. Those transitions start
     and stop a `dataSync` foreground service with a low-importance, ongoing "Defs is working…"
     notification; tapping it opens `MainActivity`. Android 13+ asks for `POST_NOTIFICATIONS` once,
     on the first job that starts while the activity is visible; denial hides the drawer notification
     but does not stop the service. A background start refusal is caught and logged with `AnkiDefs`,
     and the job continues. The API 35 `dataSync` timeout stops only the service, never the job.
     The service starts no work and calls no routes. It stops itself only after `startForeground`
     (Android kills an app whose foreground-service start is stopped first, and a stream can end in
     milliseconds): `stop()` reaches only a service already foreground, and a later-starting one
     finds no jobs and stops in `onStartCommand`.
   - Budget: ≤ 2 paid calls (used 2 to measure, 3 to verify; Ian allowed the paid checks).
   - **Measured 2026-12-05 (cf3d328, 2 calls):** "Read all" on a two-page Text, then Home at once:
     both reads finished within 16 s in the background, but about 70 s after Home Android froze
     the process (`ActivityManager: freezing … com.ianhuntisaak.defs`) and the server stopped
     answering until the app was reopened (it recovered). A job longer than about a minute
     would stall, so the foreground service is needed.
   - **Verified 2026-12-05 (emulator, 3 calls + 2 by-design lemmatize):** five back-to-back free
     comprehensibility streams of a few ms each: no crash, the service left nothing running. With
     the freezer debounce set to 2 s and the app made an ordinary cached app (Home, open Settings,
     Home), a two-page read kept the service foreground for its 8 s, finished both pages, and the
     process froze about 3 s after the service stopped (the control). Android defers a foreground
     service's notification up to 10 s, so a short job shows none; a long one does. **Area 9 done.**
     Note: the notification permission is asked once; if that dialog is dismissed (or the app is
     closed while it shows), it is not asked again.
10. **Client platform branches** (client scope).
    - Goal: hide the API-token and Tailscale preferences on Android. This makes the client the
      first caller of `/api/platform`.
    - Code done 2026-12-05: `usePlatform()` (`GET /api/platform`, cached for the session) hides
      the token section (its Tailscale note with it) on Android, and `ankiConnectionHint` names
      AnkiDroid instead of AnkiConnect in the header tooltip and Help. The 401 banner keeps its
      wording: on a phone without a token `/api/platform` is refused too, so the platform is
      unknown there (and a 401 on Android is a host bug, not a user setup step).
    - Emulator 2026-12-05: Preferences ends at "Translation prefix" (no token section). **Done.**
11. **Release and CI.**
    - Goal: a signed release build (keystore outside the repo, R8 keep rules for Ktor and
      serialization, versionCode from git) and `assembleDebug` in CI.
    - CI (2026-12-05): the `android-app` job builds the debug APK. CI runs on pushes to `main`
      and `android/**`, so the port branch is checked without pushing `main` (which also
      deploys the docs site). First run: `android-app` green; it also caught a guard test that
      sent this machine's hostname (fixed: the test asks for the runner's own).
    - **Release build done 2026-12-05.** `cd android && ./gradlew :app:assembleRelease`: R8 and
      resource shrinking; `versionCode` = `git rev-list --count HEAD`, `versionName` =
      `0.1.<code>-<hash>`. Four `defs.release.*` Gradle properties or `DEFS_RELEASE_*` variables
      name a keystore outside the repo; without them the build is `app-release-unsigned.apk` (with
      a warning). The libraries' consumer rules sufficed; only two Ktor JVM-debugger types are
      `-dontwarn`. Ian's one-time `keytool` setup: `android/DOCS/release.md`.
      **Emulator check (releaseCheck, 0 paid calls):** the minified app started, served the
      client, saved settings to the Keystore, loaded the model registry and languages, connected
      to AnkiDroid and listed its decks; no crash or serialization error in logcat.
      **Decision for Ian before M15:** the Pixel's first install fixes the signing key; moving it
      from the debug key to the release key later means an uninstall, which drops the app's data
      (Texts, settings, the key). Installing the release build on the Pixel from the start avoids
      that.
      **First-run fix found by the check:** on a fresh install the page asked for the decks before
      the AnkiDroid permission was granted and showed an empty deck list until a restart. Granting
      it reloads the page (`MainActivity.onRequestPermissionsResult`); checked on the emulator by
      revoking the permission: Allow reloaded the page connected, usage unchanged.
12. **Dev loop**: **Done 2026-12-05.** `npm run dev:android` (add `-- -s <serial>` to choose a
    device) runs `scripts/android-dev.sh`: it checks the running debug app, sets up `adb forward`,
    reads the debug token without printing it, and starts Vite. The proxy's Android mode supplies
    the bearer header and the app's loopback Origin; SSE stays streamed and the unset-token proxy
    behavior is unchanged. Open http://localhost:5173 for frontend hot reload. See
    `android/DOCS/emulator.md` "Dev loop".
13. **Parity close-out**: `route-status.json` and the Kotlin pending list are empty except for
    `excluded`, and `"frozen": true` is set in both. **Done 2026-12-05**: the last route
    (`merge-templates`) is ported; the seven request-guard functions that need Tailscale, a
    token-free loopback peer or `X-Forwarded-For` moved to `excluded` with that reason.
    Quality pass after it (2026-12-05): `merge-templates` no longer copies Python truthiness
    (`not value`); in both backends a missing, null or empty field is "required" and any other
    non-string is "must be strings" (two scenario steps pin it).

**Code-quality pass after every area** (Ian, 2026-12-04: "make sure we do regular code quality
passes"). The coordinator, after each area merges (or every ~3 merged tasks): read the area's
Kotlin and Python diff as a whole for duplication across files, non-idiomatic ports, dead code,
helpers that belong in `shared/` or a common Kotlin file, stale docs (port map, file map, this
file's counts); run `/simplify` on the area diff; remove merged agent worktrees and branches;
commit the cleanup as its own `refactor:`/`chore:` commit with both checks green.

### Phase 2 task texts

**R1 Texts store and files** (sonnet)

- Scope: `android/core/.../db/` (new `TextsStore.kt`, `TextFiles.kt`, or the split a Kotlin
  developer would pick; a `reader/` package for the typed Text model is fine), their tests,
  `Registry.kt`, the pending list, `port-map.json` (`texts_store.py`, `text_files.py`).
- Reference: `texts_store.py`, `text_files.py`; rules in `shared/data/text-kinds.json`; schema
  `shared/schema/texts.sql` (already applied by `Database.open`).
- Do:
  - A typed Text model (head, pages with stable ids and fractional `ord`, translation, marks,
    recordings with their page segments, kind `notes`/`pdf`/`story` with its meta) and a store
    with every public operation of `texts_store` except the legacy migrations (`_migrate_*`,
    `_convert_*`, `_add_columns`, the `pre-texts` backup: excluded on Android, no old data).
    That includes the ones the later paid routes use (`save_read_content`,
    `unread_image_pages`, `find_pdf_text`, `adopt_pdf_text`).
  - Content-addressed files under `<dataDir>/files/` (sha256 name + extension from the sniffed
    mime; the sniffers for PDF, JPEG/PNG/WebP and audio). The Python guarantee holds: an upload
    is saved together with the rows that name it (Python's `with new_files() as save:`), so a
    failure rolls back both and no row names a missing file; a file no row names any more is
    removed. Design the Kotlin shape for that (e.g. a `suspend` block on `Database.write` that
    receives a `save` function), not a copy of the context manager.
  - Register `texts_store.auto_title` (the one pure fixture; 1 function leaves pending).
  - Kotlin unit tests for what can lose data: a failed write leaves no orphan file and no row
    naming a missing file; deleting a page/recording/Text removes only files no other row names
    (two Texts sharing one photo); page moves keep ids and order; marks upsert/clear.
- Accept: `check:android` and `check:py` green; pending shrinks by exactly `texts_store.auto_title`;
  port map `texts_store.py`/`text_files.py` → `ported` (migrations noted as excluded in the reason
  field if the map supports it, else in the KDoc).

**R2 Texts and names routes** (sonnet, after R1)

- Scope: `android/core/.../server/routes/Texts.kt`, `Names.kt` (and wiring in `WebApp.kt`),
  the scenario harnesses (Python `tests/scenario*`, Kotlin `routes` test harness),
  `shared/conformance/routes/` (new scenarios), `shared/DOCS/conformance.md`,
  `android/route-status.json`, `port-map.json`.
- Reference: `routes/texts.py` (all except `POST .../read` and `.../title-suggestion`, which are
  paid: areas 3 and 7), `routes/names.py`, `routes/_helpers.read_upload`/`read_photos` (size caps
  from `shared/data/limits.json`).
- Do:
  - Extend the scenario format, Python first, then Kotlin, with what these routes need:
    `PATCH`; and for a non-JSON response `expect.contentType` plus `expect.bodyBase64` (exact
    bytes). Document both in `shared/DOCS/conformance.md`.
  - Scenarios (Python harness first, then green in Kotlin): Text library CRUD (create notes
    Text, list, get, patch title, delete); pages (add photo pages, move, update content, delete,
    put image, get image bytes, translation); marks put/clear; recordings (upload audio, get bytes,
    patch page segments, delete); names; a non-image upload is 400 and stores nothing; the PDF
    `file` route. Draw cases from `tests/test_routes/test_texts_{library,pages,recordings}.py`.
  - The routes, idiomatic Ktor, over R1's store.
- Accept: those routes leave `pending` in `route-status.json` (the two paid ones stay); all
  scenarios pass on both sides; `check:android`, `check:py` green.
  **Deferred or dropped on Android:**

- **Dropped** (in the port map as `excluded`):
  - `settings_migration.py` (legacy desktop settings);
  - `secure_files.py` (app-private storage);
  - the keyring insecure-consent fallback;
  - `request_guard` DNS/Tailscale/`ANKI_DEFS_ALLOWED_HOSTS`;
  - `api_token.py` and `/api/auth/token`;
  - `ANKI_DEFS_DEV` hot reload;
  - Python's legacy DB migrations;
  - `anki_connect.py`.
- **Deferred until Ian asks**:
  - a share target / `PROCESS_TEXT` entry;
  - Android `TextToSpeech` as a free voice (WebView has no `speechSynthesis`; `client/src/lib/tts.ts`
    already guards for it);
  - backup/restore of `session.db` and Texts;
  - desktop ↔ phone data sync (a long-term want, not a need; question 10).

## MVP results

**M16, 2026-12-05, emulator (API 36, x86_64) with AnkiDroid and Ian's low-limit test key.**
Commit `cd3c379` plus the vocab CSS v2.

- One lookup (`জল`, chat deck Default) over `/api/chat/stream`: **1 paid call**,
  `google/gemini-3.8-flash`, 1448 in / 67 out tokens, **$0.00134**, priced. `/api/session/usage`
  went from 1 request to 2 (the first was Ian's own lookup), no retry.
- Add card: `anki-defs-bn-IN` created on first use, note tagged `auto-generated`, fields as sent
  (`**জল**` stored as `<b>জল</b>`); read back through `/api/anki/notes/{id}` and
  `/api/anki/search`; visible in AnkiDroid's browser (Recognition + Listening cards, Production
  off by default).
- Card preview in AnkiDroid, light and dark: the v1 CSS was unreadable in light mode (light-gray
  sentence on white, a default blue-link "Translation" hint). v2 uses theme variables for both
  modes; `update-templates` rewrote the note type in place.
- The test note stays in the emulator's collection; the app cannot delete it (by design).

## Size estimate

| Phase               | Tasks   | haiku   | sonnet  |
| ------------------- | ------- | ------- | ------- |
| 0′ smoke test       | 7       | 3       | 4       |
| D anti-drift        | 15      | 10      | 5       |
| 1 MVP               | 19      | 2       | 17      |
| 2 parity (estimate) | ~20     | ~5      | ~15     |
| **Total**           | **~61** | **~20** | **~41** |

The Python services to port come to about 12k lines: about 9k after the excluded modules, and
likely 8–11k lines of Kotlin. Phase 0′ + D are 2–3 coordinator sessions (D runs alongside K0),
MVP 4–5 sessions, and parity 5–7 sessions. That is **about 12–15 sessions** at 3–4 parallel
agents. The fixtures (D3) are cheap haiku work and pay for themselves in M1–M13.

## Decision log

Append new entries at the bottom: date, decision, why. Changes to "guidance" go here. Changes to
"fixed" items need Ian, and record that he agreed.

| Date       | Decision                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         | Why                                                                                                                                                                                                                                                                                                    |
| ---------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 2026-11-30 | Pixel 7a; app id `com.ianhuntisaak.defs`; label "Defs"; minSdk 26; ABIs arm64-v8a + x86_64                                                                                                                                                                                                                                                                                                                                                                                                       | Ian's phone and the emulator; no "Anki" in the name                                                                                                                                                                                                                                                    |
| 2026-11-30 | **Native Kotlin backend, Android-first; Chaquopy dropped** (Ian)                                                                                                                                                                                                                                                                                                                                                                                                                                 | A phone-first app without an embedded CPython. Two backends accepted; drift is fought mechanically (fixtures, scenarios, parity, port map)                                                                                                                                                             |
| 2026-11-30 | A0.2 skeleton converted, not discarded; A0.3 reverted                                                                                                                                                                                                                                                                                                                                                                                                                                            | The Gradle/AGP/wrapper setup is proven; the env overrides have no reader                                                                                                                                                                                                                               |
| 2026-11-30 | Ktor CIO + OkHttp + bundled SQLite (no Room) + kotlinx.serialization; KGP pinned to 2.4.21 (guidance)                                                                                                                                                                                                                                                                                                                                                                                            | SSE + coroutine cancellation; schema identical to Python's; JSON1 on every device; the libraries need a Kotlin ≥ 2.3/2.4 compiler                                                                                                                                                                      |
| 2026-11-30 | Pure-JVM `:core` module holds all logic; `:app` is thin I/O (guidance)                                                                                                                                                                                                                                                                                                                                                                                                                           | Every rule is tested in seconds without an emulator                                                                                                                                                                                                                                                    |
| 2026-11-30 | A started paid call runs under `NonCancellable` and is recorded                                                                                                                                                                                                                                                                                                                                                                                                                                  | Same semantics as Python (cancel is checked only before a call); cancelling mid-flight would still bill but lose the usage row                                                                                                                                                                         |
| 2026-11-30 | CLAUDE.md rule "Two backends, one spec" applied (Ian approved)                                                                                                                                                                                                                                                                                                                                                                                                                                   | The second implementation needs a written rule every agent reads                                                                                                                                                                                                                                       |
| 2026-11-30 | Merge `android/phase0` to `main` after Phase 0′; Phase D branches from `main` (guidance)                                                                                                                                                                                                                                                                                                                                                                                                         | Ian keeps using the desktop on `main`; a long-lived branch with Python changes would diverge                                                                                                                                                                                                           |
| 2026-11-30 | OkHttp 5.4.0 instead of 5.5.1 (guidance)                                                                                                                                                                                                                                                                                                                                                                                                                                                         | 5.5.x needs compileSdk 37; move up when platform 37 is installed                                                                                                                                                                                                                                       |
| 2026-11-30 | Port-map status `partial`; Python string semantics from a generated table (`PyStr`, D10); `python-server` pinned to 3.12 (guidance)                                                                                                                                                                                                                                                                                                                                                              | Half-ported modules are common during the MVP; the JVM lacks `casefold` and Android's Unicode data varies; the table follows Python's Unicode version                                                                                                                                                  |
| 2026-12-01 | **Kotlin ports are idiomatic translations, not transliterations** (Ian)                                                                                                                                                                                                                                                                                                                                                                                                                          | Equal or better behavior is the goal, never line-for-line matching; Kotlin naming and code split; a Python quirk Kotlin would beat is fixed in Python and the fixture together                                                                                                                         |
| 2026-12-01 | `Backend.open(Platform)` is the one composition root; `ServerDeps` carries the `Backend` (guidance)                                                                                                                                                                                                                                                                                                                                                                                              | One copy of each service (breaker, usage log, settings lock); the app and the scenario harness run the same wiring; route tasks never widen a shared constructor                                                                                                                                       |
| 2026-12-01 | Spec fixes from the ports, Python and fixtures together: unknown bare language code is unknown; `null` in a settings update means unchanged; a non-string field in a model reply reads as absent; `-mc-cloze` before `-cloze`                                                                                                                                                                                                                                                                    | Each was a Python quirk the Kotlin port would otherwise copy or silently differ on                                                                                                                                                                                                                     |
| 2026-12-05 | **Consistent behavior is the rule, not Python's semantics** (Ian). The "Python string semantics" invariant is removed; `PyStr`/`PySpace` become spec-named text rules, and arbitrary Python rules are simplified in both backends                                                                                                                                                                                                                                                                | The Python semantics were incidental to the first implementation; what matters is that the app behaves the same on every backend                                                                                                                                                                       |
| 2026-12-05 | Text rules kept as they are (whitespace incl. U+001C–U+001F, `splitLines` breaks, full case folding, HTML5 entity unescaping); helpers renamed for the spec (`TextRules.kt`, `RegexClasses.kt`, ac4fd75)                                                                                                                                                                                                                                                                                         | Each rule is what the Python standard library gives for free; a "simpler" rule would add custom code to Python to change behavior on characters real text never holds. Kotlin implements them from the generated table                                                                                 |
| 2026-12-01 | No regex shorthand classes in Kotlin main sources; Python's classes spelled out in `text/PySpace.kt` (guidance, enforced)                                                                                                                                                                                                                                                                                                                                                                        | Android's ICU regex rejects `UNICODE_CHARACTER_CLASS` and reads `\s`/`\d`/`\w`/`\b` unlike the JVM the tests run on, so a JVM-green pattern can fail or drift on the phone                                                                                                                             |
| 2026-12-05 | `:core` never names `SQLiteException`; `Database` turns driver errors into `StorageError` through the host's `DriverErrors` (enforced)                                                                                                                                                                                                                                                                                                                                                           | Q1's storage-error handler crashed the app at start: `androidx.sqlite.SQLiteException` is a class on the JVM (tests green) but only an alias of `android.database.SQLException` on Android. Lesson: a change to startup or error handling is installed on the emulator before merge (review checklist) |
| 2026-12-04 | A settings save moves an unparseable settings file aside (`settings.json.unreadable-<n>`) before writing, both backends                                                                                                                                                                                                                                                                                                                                                                          | Kotlin's typed parse reads a file with one wrong-typed field as empty, and the next save would have replaced the user's settings with only the change                                                                                                                                                  |
| 2026-12-05 | **The app never deletes notes** (Ian): `DELETE /api/anki/notes/<id>`, `deleteNote`, the transport's `deleteNotes` and the client's Undo are removed on both backends; tests and `SourceRules.noteDeletion` keep them out                                                                                                                                                                                                                                                                         | A delete that reaches a user's collection cannot be undone; the app only adds.                                                                                                                                                                                                                         |
| 2026-12-12 | The phone voice is Android TextToSpeech behind an `androidx.webkit` message listener scoped to our origin, not `addJavascriptInterface`; the device voice is the default for every speaker and Play all when no server voice is set (guidance)                                                                                                                                                                                                                                                   | Every app on the phone can load pages in a WebView, but only our origin gets the channel; the free voice needs no setting, the paid AI voice stays opt-in (`ttsEnabled`)                                                                                                                               |
| 2026-12-12 | The select-text popup (`LookupActivity`, `/popup`): Android passes only the selection, so the sentence comes from selecting it; a sentence is looked up whole on open (Ian), only with the host's `run=1` (first load of an intent); Back or Close ends the window and stops a running lookup; a tap outside does nothing. The popup page never writes localStorage (`sharedStateStorage`); its selection cap lives in `android-host.json` (`popupSelectionChars`), not `limits.json` (guidance) | Choosing "Defs" is the tap; a renderer restart or recreation must not pay again. The popup is a glance, so leaving cancels; a stray tap must not lose a card. A second WebView shares the origin's storage and would overwrite the main window's Chat and Reader state. Only the host reads the cap    |

## Questions for Ian

All answered 2026-11-30:

1. **Phone**: Pixel 7a (arm64-v8a).
2. **App id / name**: `com.ianhuntisaak.defs`, label "Defs" (no "Anki"); a debug build is enough
   for the MVP. Native Kotlin backend, Android-first (this document).
3. **Emulator key**: yes. Ian creates a **separate low-limit OpenRouter key** and types it into
   the emulator's Settings himself when M16 asks. Agents never type, read or log a key.
4. **Sync**: yes. The app's Sync button triggers AnkiDroid's sync (M9c, `DO_SYNC`).
5. **Background**: yes. Show a foreground-service notification while a long paid job runs
   (parity area 9), only for the job's duration.
6. **Backup**: no. `android:allowBackup="false"` for now.
7. **Drift rule**: strict. After parity, a backend change merges only when both backends pass.
   (Ian asked whether every change needs tests: no. Frontend changes and pure refactors need
   nothing extra; a behavior change updates the existing fixture, usually by `--write`; a new
   backend function gets a fixture file.)
8. **Kurdish TTS**: not now. `kurdishtts` is `pending` in the port map; port it if Ian asks.
9. **`GET /api/anki/models` and `/api/anki/models/:name/fields`**: **keep** (Ian). They have no
   caller today (verified 2026-11-30), but they are the building blocks for a planned feature: the
   existing-word search only knows the headword fields `Word`, `Front` and the root-deck name
   (`headwords.headword_fields`), so a custom note type with another headword field is invisible
   to duplicate checks and known words. A settings picker (headword field per note type) would use
   these routes. Android lists them as `pending`, not `excluded`. See `PLANNING/next-steps.md`.
10. **Separate data**: yes, separate. Desktop ↔ phone sync is a **long-term want, not a need**
    (Ian): never let it shape or delay this plan. Noted in `PLANNING/next-steps.md`.

## Worker brief for fixture tasks

Give this to each D3 worker, after a paragraph naming its areas, functions and registry part
file (see the D3e/D3f/D3g rows above for examples).

### How fixture tasks work in this repo (read all of it)

You are adding **conformance fixtures**: language-neutral JSON cases (input -> expected output)
that specify pure Python backend functions, so a Kotlin port can be checked against the exact
same cases. The fixtures are the spec. Python's current behavior is where a fixture starts; a case
whose answer looks arbitrary or surprising is reported to the coordinator, not encoded.

**First**, check your base: `git log --oneline -1` must show the current `main` or a later commit that
contains it (`git merge-base --is-ancestor main HEAD`); if not, `git merge --ff-only main`.
Then read: root `CLAUDE.md`, `shared/DOCS/conformance.md` (the format, and the "Porting hazards"
list), `python-server/tests/conformance/registry.py` (existing adapters to copy the style of),
and two finished examples: `shared/conformance/known_check/matcher.json` and
`shared/conformance/card_extraction/validate_card_responses.json`.

**What to produce**

1. One JSON file per function: `shared/conformance/<area>/<function>.json` with exactly
   `function` ("module.function", the real Python name), `description`, `cases`. Each case:
   unique `name` (says what the case shows), `input` (JSON), and `"expected": null` at first.
   At least 3 cases per file, more where the function has many branches. Cover every branch
   you can see in the code, plus each porting hazard that applies (Unicode case folding vs
   lowercasing, code-point vs UTF-16 lengths, Unicode whitespace in str.split()/strip(), regex
   `\d`/`\w`/`\s`, `$` before a trailing newline, Python `str()` of non-strings, float formatting,
   dict ordering, `round()` banker's rounding).
2. ONE new registry part: `python-server/tests/conformance/parts/<area>.py` exporting
   `FUNCTIONS: dict[str, Function]` (import `Function`, `Json` from `..runner`; use
   `..support.language(code)` to load a `shared/languages/<code>.json`). Adapters convert the
   JSON input into the call and the result into plain JSON (tuples/NamedTuples -> objects with
   named keys, sets are sorted automatically). Never put rules in an adapter.
   Errors: a raised `ValueError`, `ClientError` or `ModelCapabilityError` becomes the case's
   `error` automatically (`{"kind": "value_error"}` etc.). Other exception types crash the case:
   if a function raises one on purpose, report it instead of catching it.
3. Fill the expected values: `cd python-server && uv run python ../scripts/conformance.py --write`.
   Then READ every filled value and check it against the code by hand. A filled value becomes
   the spec. If a value looks like a Python bug, keep it (do not change Python code), rename the
   case to start with `quirk: ` describing what happens, and list it in your report.

**Only pure functions.** A function that reads settings, the keyring, the database, the network,
the clock (without an injectable `now`) or global state is NOT pure: skip it and list it in your
report. Do not monkeypatch modules to make something testable, and do not change any
`python-server/anki_defs/` code.

**Do not touch** (the coordinator updates them when merging): `registry.py`,
`android/core/src/test/resources/conformance-pending.json`, `shared/conformance/port-map.json`,
any `PLANNING/` file, anything under `android/`, `client/`, `anki-addon/`. Do not delete or edit
existing pytest tests; instead list which existing tests your fixtures fully cover.

**Expected failure you must leave alone:** `tests/test_port_map.py::test_every_fixture_belongs_to_exactly_one_module`
fails while your new fixture files are not in the port map. Everything else must pass.

**Checks before you commit** (from `python-server/`):
`uv run python ../scripts/conformance.py --check`, `uv run pytest tests/test_conformance.py -q`,
`uv run ruff check tests && uv run ruff format tests`, `uv run pyright tests/conformance`,
and from the repo root `npx prettier --write shared/conformance/<area>` on your files.

**Cost**: you make zero paid AI calls (the test suite cannot reach the network anyway). Never
run the dev server.

**Commit** once at the end: `git add` your specific files (never `git add -A`), message
`test(conformance): <area> fixtures (<task id>)` with a short body listing functions and case
counts. Do not push.

**Report** (your final message): files and case counts, each quirk found (function, input, what
happens, why you think it is a bug), functions skipped as not pure and why, existing pytest
tests your fixtures fully cover, anything you were unsure about.

## Worker brief for port tasks

Give this to each Phase 1 (and later) `:core`/`:app` worker, after its task text from "Phase 1"
copied verbatim and a line naming the packages it owns. Fill in `<task>`.

### How port tasks work in this repo (read all of it)

You are writing part of the **Kotlin backend** of the Android app (`android/core` pure JVM,
`android/app` Android). It is a second implementation of the Python services in
`python-server/anki_defs/services/`, serving the same HTTP API to the same React client. The
two are kept equal by shared JSON fixtures, not by matching code.

**First**, check your base: `git log --oneline -1` must contain the current `main`
(`git merge-base --is-ancestor main HEAD`); if not, `git merge --ff-only main`. Make sure
`android/local.properties` exists (`sdk.dir=/home/ian/Android/Sdk`; it is gitignored). Then read:
root `CLAUDE.md`, `android/CLAUDE.md`, `PLANNING/android-app.md` sections "Fixed vs guidance",
"Library choices", "Cost safety port", "Shared acceptance for every `:core` port task" and your
task, and `shared/DOCS/conformance.md` (format and "Porting hazards").

**The rule that decides review: idiomatic Kotlin, not a transliteration** (Ian, 2026-12-01).

- The goal is **equal or better behavior**. The fixtures decide behavior; nothing decides code
  shape except good Kotlin. Read the task's "Reference" Python module for behavior and edge
  cases, then design the Kotlin a Kotlin developer would write.
- Typed models (`@Serializable` data classes, enums, `sealed interface` results), parsed once at
  the edge. No `Map<String, Any?>` or `JsonObject` passed through `:core`; only the fixture
  adapter speaks JSON. Null safety instead of `get(..., default)` chains. Immutable collections,
  `when`, extensions, top-level functions; no module-named grab-bag `object`. Kotlin names
  (`decks()`, not `getDecks()`; no snake_case concepts).
- Split the code the way that is natural for Kotlin; Python's module layout and private helpers
  are not a template. `shared/conformance/port-map.json` lists whichever Kotlin files cover each
  Python module: update its `kotlin` list (and `status`) for what you create.
- If natural Kotlin would beat a Python quirk, **stop and report it**; the coordinator fixes
  Python and the fixture together. Never make one side differ silently, and never edit a
  fixture's `expected` to make Kotlin pass.
- Time from an injected `kotlin.time.Clock`; `cost/Meter.kt` is the one meter enum.
- No `catch (e: Exception)`, `Throwable` or `runCatching` (enforced). A KDoc line names the
  Python reference (“Matches `module.function`”).

**Fixtures.** Wire each ported function into
`android/core/src/test/kotlin/com/ianhuntisaak/defs/core/conformance/Registry.kt`: an adapter
that turns the case's JSON `input` into a typed call and the typed result back into JSON (see
`headwords.normalize_word`). Errors map through `Registry.run` (specific exception types →
`{"kind": ...}`). Remove each function you register from
`android/core/src/test/resources/conformance-pending.json`: the list only shrinks, by exactly
your task's functions. All its cases must pass.

**Invariants you must not weaken:** cost safety (only `Gateway.kt` reaches a provider; nothing
auto-retries; the breaker is checked before every paid call; `AiCircuitTripped` is never caught
except where the enforcement rules allow), the request guard, secrets only in `SecretStore`.
The enforcement tests in `core/src/test/.../enforcement/` encode these; if your design renames a
file they name, update the rule in the same commit with the same meaning.

**Scope.** Touch only the packages your task owns, its tests, `Registry.kt`, the pending list and
`port-map.json`. Not `PLANNING/`, not Python, not `shared/` data or fixtures (if a fixture is
missing or wrong, report it). Do not start or stop the emulator; `:app` tasks may install and
launch only `com.ianhuntisaak.defs` on the running one. Leave Gradle daemons running (never
`./gradlew --stop`).

**Cost.** You make zero paid AI calls. Tests use scripted providers only.

**Checks before you commit:** `cd android && ./gradlew :core:test --console=plain` (and
`:app:compileDebugKotlin` if you touched `:app`), and from `python-server/`
`uv run pytest tests/test_port_map.py -q`.

**Commit** once at the end: `git add` specific files (never `-A`/`.`), never `--no-verify`.
Message `feat(android): <what> (<task>)` with a body listing the fixture functions now
registered and the main types you introduced. No `Co-Authored-By` or other attribution trailer
(Ian). Do not push.

**Report** (your final message): commit hash and branch; the functions that left pending (and
their case counts); the main types and files, one line each, and why that shape; any Python
quirk you'd rather fix than copy; anything you were unsure about; checks you ran.
