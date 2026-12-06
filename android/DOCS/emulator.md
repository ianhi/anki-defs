# Android emulator runbook

Used by the Android app work (Phase 0 smoke test). The script is `scripts/android-emulator.sh`.

## Safety rules

- **Always headless.** The emulator starts with `-no-window`. A windowed emulator froze the
  desktop. To look at the screen, use `--view` (scrcpy, a native Wayland window) instead.
- **Stop with `adb emu kill`.** Never `pkill -f qemu`: the pattern matches the calling script.
- **Starting is idempotent.** The script does nothing if an emulator is already attached.
- No paid AI calls are made from the emulator tooling.

## Script

```bash
scripts/android-emulator.sh            # start headless, wait for sys.boot_completed
scripts/android-emulator.sh --view     # also open a scrcpy window
scripts/android-emulator.sh --status   # devices and boot state
scripts/android-emulator.sh --stop     # adb emu kill
```

The emulator is started as:

```bash
setsid nohup ~/Android/Sdk/emulator/emulator -avd Medium_Phone_API_36.1 -no-window \
  -gpu host -no-audio -no-boot-anim -no-snapshot -cores 4 -memory 3072 \
  >log 2>&1 </dev/null &
```

Boots in about 18 s on Ian's machine (AMD GPU). If the GPU misbehaves, use
`-gpu swiftshader_indirect`; set it by editing the script's `emulator` call.

Environment overrides: `ADB`, `EMULATOR`, `SCRCPY`, `AVD`, `SERIAL` (default `emulator-5554`),
`LOG_DIR` (default `~/.local/state/anki-defs`), `BOOT_TIMEOUT` (seconds, default 300).

`--view` runs:

```bash
ADB=$ADB SDL_VIDEODRIVER=wayland ~/.local/opt/scrcpy-linux-x86_64-v5.0.1/scrcpy \
  --no-audio --max-size 1200 --window-title "Android emulator"
```

## Recipes

Set `ADB=~/Android/Sdk/platform-tools/adb` and `S=-s emulator-5554` (or the serial you use).

- **Screenshot:** `$ADB $S exec-out screencap -p > /path/shot.png`
  (`adb pull` works for files already on the device.)
- **Tap / type / key:**
  `$ADB $S shell input tap X Y`, `input text 'word'` (spaces as `%s`),
  `input keyevent 4` (Back), `3` (Home).
- **Find a button's bounds:**
  `$ADB $S shell uiautomator dump /sdcard/ui.xml`, then
  `$ADB $S exec-out cat /sdcard/ui.xml | grep -o 'text="Continue"[^>]*'` and read `bounds="[x1,y1][x2,y2]"`.
  Tap the centre. The screenshot may be 1080x2400 while the viewer shows it scaled; use the
  device coordinates from `bounds`, not the picture.
- **Logcat for the app:** `$ADB $S logcat -s python.stdout python.stderr AnkiDefs`
- **Grant a permission:** `$ADB $S shell pm grant com.ichi2.anki com.ichi2.anki.permission.READ_WRITE_DATABASE`
  (the package name is the app's; replace it for the app under test).
- **Forward a port to the app:** `$ADB $S forward tcp:28737 tcp:28737`
- **Call the API from the host:** every `/api` request needs the token, which a debug build also
  writes to `files/anki-defs/debug-token`:
  `T=$($ADB $S shell run-as com.ianhuntisaak.defs cat files/anki-defs/debug-token)` then
  `curl -H "Authorization: Bearer $T" localhost:28737/api/settings` (without the header: 401).
- **Chrome DevTools for a WebView:** find the app's pid with `$ADB $S shell pidof <package>`, then
  `$ADB $S forward tcp:9222 localabstract:webview_devtools_remote_<pid>` and
  `curl localhost:9222/json` to list the pages.
- **Package check:** `$ADB $S shell pm list packages | grep -x package:com.ichi2.anki`
- **Build and install in one step:** `scripts/android-install.sh [-s <serial>] [--launch]` (see "Phone").

## Dev loop

Run the Vite dev server against the API of a debug app that is already running on a device or
emulator. This gives frontend work hot reload without starting the local python-server:

```bash
npm run dev:android                       # the only attached device
npm run dev:android -- -s emulator-5554   # choose a device
```

The equivalent direct command is `scripts/android-dev.sh [-s <serial>]`. It checks that the app is
running, sets up `adb forward` for port 28737, and reads the debug token with `run-as` without
printing it. Open http://localhost:5173 in a browser. The server-side proxy sends the bearer token
and rewrites Host and Origin to the app's loopback origin, so the Android request guard stays
unchanged. API responses, including SSE, stream through the proxy without response buffering.
In this mode Vite listens on loopback only (the proxy holds the token, so it must not be
reachable from the LAN or tailnet). Without `ANDROID_API_TOKEN`, the Vite proxy keeps its usual
python-server behavior.

Ctrl-C stops Vite only; it does not stop the app or emulator. Kotlin changes still need the normal
debug build, install and launch steps. Frontend changes reload in the browser, not in the app's
already-loaded WebView.

## AnkiDroid

- Release used for the smoke test: **AnkiDroid 2.25.3** (`v2.25.3`), the
  `variant-abi-AnkiDroid-2.25.3-x86_64.apk` asset (the emulator is x86_64).
  GitHub publishes a sha256 digest for each asset; it was checked before install:
  `gh api repos/ankidroid/Anki-Android/releases/latest --jq '.assets[] | select(.name|test("x86_64.apk$")) | .digest'`
- Download into an empty scratch directory, verify the sha256, then
  `$ADB $S install -r <apk>`.
- First launch: Get started, then the permissions screen. "All files access" opens a system
  settings page; turn on "Allow access to manage all files", press Back, then Continue.
- Onboarding taps by text: dump the UI, find the node, tap its centre.
- A fresh collection has no visible "Default" deck until it contains cards. The home screen
  shows "Collection is empty" instead.

### AnkiDroid provider facts (2.25.3, verified by `AnkiDroidTransport`)

- `notes` with a search as the selection returns **no cursor (null)** when nothing matches, not an
  empty one; the transport treats null as "no notes". `decks` and `models` always return a cursor.
- `notes_v2` accepts `id in (...)` as the selection; tags come space-separated.
- `models/<id>/templates` columns are `card_template_name`, `question_format`, `answer_format`
  (plus `_id`, `model_id`, `ord`). The model URI's own template columns differ from the
  `FlashCardsContract` constants of other versions, and **an update with an unknown column
  succeeds silently without writing**, so re-read after a write when probing.
- Exercise the transport from the host through the app's own API (token recipe above):
  `POST /api/anki/search {"query":"deck:Default"}`, `GET /api/anki/models`,
  `GET /api/anki/models/<name>/fields`.
- `media` insert: AnkiDroid stores every file as `<preferred_name>_<random>.<ext>` (checked with
  and without an extension in `preferred_name`, with a name that did not exist), so a caller cannot
  choose the stored name. `storeMedia` returns the stored name (the insert's URI's last segment),
  and the engine writes that name into the `[sound:…]` field. `notes` insert puts a note in the current deck; the transport moves the new
  cards with `cards/<ord>` and `deck_id`. A model insert takes `field_names` joined by `\x1f`,
  `num_cards`, `css` and `type`, and a cloze `type=1` insert works before its templates are written.
- Note-type writes: an update of `models/<id>/templates/<ord>` with the three template columns
  writes a template; an update of `models/<id>` takes `css`. `field_names` is **refused** on
  update ("Field names cannot be changed via provider"); a field is added by inserting
  `field_name` into `models/<id>/fields` (one insert per field, appended). `sync` starts
  AnkiDroid's `IntentHandler` through the `com.ichi2.anki.DO_SYNC` action.

## Phone (Ian's Pixel 7a)

`scripts/android-install.sh` builds the debug APK and installs it on one attached device
(`-s <serial>` when several are attached); `--launch` also starts the app and prints the cold
start (`am start -W` TotalTime). `--release` selects the release variant (signing and signature
compatibility: [Release build](release.md)); `--release-check` installs the minified build next to
the debug app, for R8 checks on the emulator. Reinstalling keeps the app's data when the signatures
match.

1. On the phone: Settings → About phone → tap Build number 7 times; then Developer options →
   USB debugging (or Wireless debugging).
2. Connect:
   - USB: plug in, accept the "Allow USB debugging" prompt; `adb devices` lists the serial.
   - Wireless: Developer options → Wireless debugging → Pair device with pairing code, then on
     the computer `adb pair <ip>:<pair-port>` (enter the code) and `adb connect <ip>:<port>`.
3. `scripts/android-install.sh -s <serial> --launch`.
4. AnkiDroid must be installed; the app asks for its database permission on first start.

Paid calls from the phone use whatever key is entered in its Settings; the same cost rules apply.
