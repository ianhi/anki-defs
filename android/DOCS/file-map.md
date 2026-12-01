# android/ file map

| Path                                                        | Purpose                                                                    |
| ----------------------------------------------------------- | -------------------------------------------------------------------------- |
| `settings.gradle.kts`, `build.gradle.kts`                   | Gradle project (`:app`, `:core`), plugin aliases only                      |
| `gradle/libs.versions.toml`                                 | Version catalog: AGP, Kotlin, Ktor, OkHttp, serialization, SQLite, JUnit   |
| `gradle/wrapper/`, `gradlew`, `gradlew.bat`                 | Gradle 9.6.0 wrapper                                                       |
| `gradle.properties`                                         | Daemon heap caps (`-Xmx2g`, Kotlin `-Xmx1g`)                               |
| `local.properties` (untracked)                              | `sdk.dir`                                                                  |
| `core/build.gradle.kts`                                     | Pure-JVM backend module; tests get `defs.sharedDir` / `defs.repoRoot`      |
| `core/src/main/kotlin/com/ianhuntisaak/defs/core/`          | Backend logic (package layout in `PLANNING/android-app.md`)                |
| `core/src/test/kotlin/com/ianhuntisaak/defs/core/`          | JVM tests (`SmokeTest`: shared/ is readable)                               |
| `app/build.gradle.kts` | Android app; depends on `:core`; `buildClient` (npm, incremental) + `stageAssets` copy `shared/{prompts,languages,defaults,data,schema}` → `assets/shared/`, `client/dist` → `assets/web/` (generated, nothing in `src/`) |
| `app/src/main/AndroidManifest.xml`                          | Single launcher activity, label "Defs"                                     |
| `app/src/main/kotlin/com/ianhuntisaak/defs/MainActivity.kt` | Logs "Defs started" (skeleton; the WebView host comes in K0.5)             |
