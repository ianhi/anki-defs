# android/ file map

| Path                                                        | Purpose                                                                    |
| ----------------------------------------------------------- | -------------------------------------------------------------------------- |
| `settings.gradle.kts`, `build.gradle.kts`                   | Gradle project (`:app`, `:core`), plugin aliases only                      |
| `route-status.json` | Contract routes Kotlin does not register: `excluded` (reason) and `pending` (only shrinks; `frozen` at parity) |
| `gradle/libs.versions.toml`                                 | Version catalog: AGP, Kotlin, Ktor, OkHttp, serialization, SQLite, JUnit   |
| `gradle/wrapper/`, `gradlew`, `gradlew.bat`                 | Gradle 9.6.0 wrapper                                                       |
| `gradle.properties`                                         | Daemon heap caps (`-Xmx2g`, Kotlin `-Xmx1g`)                               |
| `local.properties` (untracked)                              | `sdk.dir`                                                                  |
| `core/build.gradle.kts`                                     | Pure-JVM backend module; tests get `defs.sharedDir` / `defs.repoRoot`      |
| `core/src/main/kotlin/com/ianhuntisaak/defs/core/`          | Backend logic (package layout in `PLANNING/android-app.md`)                |
| `core/.../core/shared/AssetSource.kt` | Read-only bundled files (`shared/…`, `web/…`); directory-backed sources for tests |
| `core/.../core/server/WebApp.kt` | `buildServer(ServerDeps)`: the one app builder (errors, routes, SPA last) |
| `core/.../core/server/Errors.kt` | `ClientError(status, message)`, `respondJson`, `respondError` |
| `core/.../core/server/routes/Common.kt` | `/api/health`, `/api/platform` |
| `core/.../core/server/routes/Anki.kt` | `/api/anki/decks`, `/api/anki/status` (more as ported) |
| `core/.../core/anki/AnkiTransport.kt` | `AnkiTransport` interface (port of the Python protocol), `AnkiUnavailable` |
| `core/.../core/anki/NoteTypeStore.kt` | `NoteTypeStore`, `ModelSnapshot`, `TemplateTexts` |
| `core/.../core/anki/AnkiEngine.kt` | `AnkiEngine` (port of `anki_engine.py`; `getDecks`, `getStatus` so far) |
| `core/src/test/kotlin/com/ianhuntisaak/defs/core/` | JVM tests (`server/WebAppTest`, `server/AnkiRoutesTest`, `anki/FakeTransport`) |
| `core/src/test/kotlin/.../core/conformance/` | Conformance runner: every `shared/conformance` fixture against the Kotlin ports (`shared/DOCS/conformance.md`) |
| `core/src/test/resources/conformance-pending.json` | Functions with fixtures but no port yet; only shrinks, `frozen` at parity |
| `core/src/test/kotlin/.../core/enforcement/` | `RouteParityTest` (routes = contract − `route-status.json`), `EnforcementTest` + `SourceRules` (gateway-only providers, okhttp only in providers, no broad catch, breaker caught only in `Sse.kt`/`WebApp.kt`, search syntax only in `Headwords.kt`) |
| `app/build.gradle.kts` | Android app; depends on `:core`; `buildClient` (npm, incremental) + `stageAssets` copy `shared/{prompts,languages,defaults,data,schema}` → `assets/shared/`, `client/dist` → `assets/web/` (generated, nothing in `src/`) |
| `app/src/main/AndroidManifest.xml` | `INTERNET`, `DefsApp`, one launcher activity, label "Defs" |
| `app/src/main/kotlin/com/ianhuntisaak/defs/DefsApp.kt` | Application: starts Ktor CIO on `127.0.0.1:28737` (fixed port; error state on bind failure) |
| `app/src/main/kotlin/com/ianhuntisaak/defs/MainActivity.kt` | WebView host: splash until `/api/health` (≤15 s), insets, Back (`goBack`/`moveTaskToBack`), renderer recovery ≤1/min |
| `app/src/main/kotlin/com/ianhuntisaak/defs/AndroidAssetSource.kt` | `AssetSource` over APK assets |
| `app/src/main/kotlin/com/ianhuntisaak/defs/AnkiDroidContract.kt` | AnkiDroid provider authority, permission, URIs, columns |
| `app/src/main/kotlin/com/ianhuntisaak/defs/AnkiDroidTransport.kt` | `AnkiTransport` over the provider (`deckNames`, `isConnected`; the rest in M9) |
| `app/src/main/res/xml/network_security_config.xml` | Cleartext only to `127.0.0.1` |
