# android/ file map

| Path                                                     | Purpose                                                                                       |
| -------------------------------------------------------- | --------------------------------------------------------------------------------------------- |
| `settings.gradle.kts`, `build.gradle.kts`                | Gradle project (`:app`), plugin aliases only                                                  |
| `gradle/libs.versions.toml`                              | Version catalog: AGP, Chaquopy                                                                |
| `gradle/wrapper/`, `gradlew`, `gradlew.bat`              | Gradle 9.6.0 wrapper                                                                          |
| `gradle.properties`                                      | Daemon heap caps (`-Xmx2g`, Kotlin `-Xmx1g`)                                                  |
| `local.properties` (untracked)                           | `sdk.dir`, `buildPython`                                                                      |
| `app/build.gradle.kts`                                   | Android + Chaquopy config; reads `buildPython` from `local.properties`                        |
| `app/src/main/AndroidManifest.xml`                       | Single launcher activity, label "Defs"                                                        |
| `app/src/main/kotlin/com/ianhuntisaak/defs/MainActivity.kt` | Starts Python and calls `hello.log_version()` (skeleton)                                   |
| `app/src/main/python/hello.py`                           | Prints Python version and `sys.platform` to logcat (`python.stdout`)                          |
