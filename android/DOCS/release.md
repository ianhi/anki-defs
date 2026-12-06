# Release build

Build from the repository checkout:

```bash
cd android
./gradlew :app:assembleRelease
```

Release builds enable R8 code shrinking and resource shrinking. With all four signing settings
present, the APK is `android/app/build/outputs/apk/release/app-release.apk`. Without them, the same
command deliberately succeeds with an unsigned `app-release-unsigned.apk` and names the missing
settings in the build log. Signing is all-or-nothing; empty values count as missing.

No keystore, password or APK belongs in the repository.

## One-time signing key

Ian creates the long-lived key once, outside the repository:

```bash
mkdir -p ~/.config/anki-defs
keytool -genkeypair -v \
  -keystore "$HOME/.config/anki-defs/release.jks" \
  -alias anki-defs \
  -keyalg RSA \
  -keysize 4096 \
  -validity 10000
```

**Back up `release.jks` and its passwords securely.** Losing the key means losing the ability to
update an app signed with it; a differently signed APK cannot be installed as an update.

## Signing configuration

Put the values in the user-level `~/.gradle/gradle.properties` (not the project's
`android/gradle.properties`), or use the corresponding environment variables. A Gradle property
takes precedence over its environment variable.

| Gradle property              | Environment variable          | Meaning                       |
| ---------------------------- | ----------------------------- | ----------------------------- |
| `defs.release.storeFile`     | `DEFS_RELEASE_STORE_FILE`     | Absolute path to the keystore |
| `defs.release.storePassword` | `DEFS_RELEASE_STORE_PASSWORD` | Keystore password             |
| `defs.release.keyAlias`      | `DEFS_RELEASE_KEY_ALIAS`      | Key alias (`anki-defs` above) |
| `defs.release.keyPassword`   | `DEFS_RELEASE_KEY_PASSWORD`   | Private-key password          |

For example, `~/.gradle/gradle.properties` can contain:

```properties
defs.release.storeFile=/home/ian/.config/anki-defs/release.jks
defs.release.storePassword=<keystore password>
defs.release.keyAlias=anki-defs
defs.release.keyPassword=<private-key password>
```

Keep that file private (`chmod 600 ~/.gradle/gradle.properties`). Do not copy real values into
shell history, documentation or any file under the repository.

Verify a signed result without installing it:

```bash
~/Android/Sdk/build-tools/36.1.0/apksigner verify --verbose --print-certs \
  android/app/build/outputs/apk/release/app-release.apk
```

## Versioning

Both debug and release use the same git-derived version values, obtained through Gradle providers
when the build is configured:

- `versionCode`: `git rev-list --count HEAD`. Outside a git checkout it falls back to `1` with a
  warning.
- `versionName`: `0.1.<versionCode>-<short commit hash>` (`0.1.<versionCode>` outside git). The
  `releaseCheck` build adds `-check`.

Debug does not use a fixed code: keeping one versioning path makes the source revision visible in
every APK. A new commit intentionally changes the manifest inputs and their build-cache keys.

## R8 rules

`app/proguard-rules.pro` contains only app-specific rules. The merged R8 configuration already
includes consumer rules from Ktor, kotlinx.serialization (serializable companions and generated
serializers), coroutines, OkHttp, AndroidX Startup and bundled SQLite. The server starts Ktor CIO
directly through `embeddedServer(CIO, ...)`; it neither uses Netty nor loads module class names from
configuration, so it needs no broad Ktor keeps.

The only warning suppressions are for `java.lang.management.ManagementFactory` and
`java.lang.management.RuntimeMXBean`. Both are absent from Android. Ktor's JVM-only IDE debugger
probe catches their linkage failure and reports no debugger, so those code paths do not require the
classes on Android.

R8 writes its merged configuration, mapping and seeds to
`android/app/build/outputs/mapping/release/`.

## Install

`scripts/android-install.sh --release [-s <serial>] [--launch]` builds and installs the release
variant with the same device-selection behavior as the debug script. All four signing settings are
required; the script refuses an unsigned or stale release output. It does not uninstall or clear the
app. Android refuses an update if the existing app's signature differs; changing between debug and
release signing therefore needs a deliberate coordinator decision, not an automatic uninstall.

## Checking the minified build on the emulator

`scripts/android-install.sh --release-check [--launch]` builds `releaseCheck`: the release build
(R8, resource shrinking) signed with the debug key, as `com.ianhuntisaak.defs.check`. It installs
next to the debug app, which keeps its data, and `--launch` stops the debug app first (both serve on
port 28737). It is not debuggable and writes no debug token, so check it through the UI: grant the
AnkiDroid permission, go through onboarding (with a fake key, never a real one), open the deck list,
Settings and the Reader, and read `adb logcat` for crashes and serialization errors. Uninstall it
afterward with `adb uninstall com.ianhuntisaak.defs.check` (its own data only).
