# Android: look up selected text from any app (the popup)

Status: **built 2026-12-12; on the Pixel since `0.1.884-650f6bf`.** Branch `android/phase-d`.

**Paid check on the emulator (fresh key, debug build of `515f918`, 2026-12-12):** a sentence
opened with no call; two chosen words → one call, two cards (sentence marked); Add wrote the
note to AnkiDroid (`সকাল` "morning", tag `auto-generated`, seen through `/api/anki/search`); a
single word reopened in the open popup (`onNewIntent`) → one call; closing while the answer was
streaming ended the popup with no further call (the call already sent was billed and recorded).
Usage 17 → 20 for exactly those three calls; unchanged over 2 idle minutes; breaker closed. Ian's
first lookups on the Pixel worked.

**Changed after Ian tried it (2026-12-12): a sentence is no longer looked up on open.** Ian
wants to choose words, not get the sentence breakdown. A selected sentence opens with no call:
tapping a word chooses it (yellow; a second tap unchooses it, free), and "Look up N words · 1 AI
call" sends the sentences that hold them with every chosen word marked (`markChosen`): one call
for all of them, Chat's highlighted-words lookup. "Whole sentence · 1 AI call" stays as a
second button, once. A word already looked up is underlined and can't be chosen again. A single
word is still looked up on open. This supersedes the "whole sentence by default" decision
below. Also asked: making "Defs" more prominent in the selection menu. An intent-filter
`android:priority` is clamped to 0 for apps that aren't part of the system (tried on the
emulator: still 0), so an app can't move itself up; the menu's order is the system's. Share → Defs
(`ACTION_SEND`) opens the same popup (Ian, 2026-12-12): for apps whose first menu row has Share,
or that only share; Chrome's share adds quotes and a link, which `sharedText` strips (checked on
the emulator; in Chrome Share is itself under ⋮). Latin-script
(romanized) Bangla isn't supported anywhere yet (the popup says none of the languages is written
in Latin script; Chat treats Latin text as English to translate): open.

## Status (2026-12-12)

Done: `WebHostActivity` (the shared host, its own commit), `LookupActivity`, the `/popup` page
(`client/src/components/Popup.tsx`, `lib/popupPage.ts`), Help ("Look up text from any app"),
tests (`Popup.test.tsx`: one call on open, none on remount, one per word tap, Close aborts,
Chat's saved messages untouched; each checked to fail on the bug).

Choices made where the plan left one open:

- **Leaving cancels.** Back and the ✕ close the window and end a running lookup; a tap outside
  does nothing (`setFinishOnTouchOutside(false)`), so a finished card is never lost to a stray tap.
- The page renders lookups with Chat's own `MessageList` (answer, cards, Add, retry, "did you
  mean") and `useChat`, whose store is in memory on the popup page; the sentence above it is a
  `SentenceView`. `ReaderPanel` (a bottom sheet) did not fit a small window.
- The popup page never writes localStorage: every persisted store and the router's remembered
  path go through `sharedStateStorage` (writes dropped on `/popup`; Chat's messages not read).
- The selection cap is `android-host.json` `popupSelectionChars` (500 code points), not
  `limits.json`: only the host reads it. A longer selection reaches the page as its length only,
  and the page says to select one sentence.
- A word already looked up in the sentence is not looked up again on a second tap (also after a
  failed lookup: close and choose Defs again to retry).
- Language: the studied languages written in the selection's script (`detectScript` with one
  letter enough), the active one first; none matching shows a message and makes no call.

Checked on the emulator (debug build): `am start` with the sentence → floating window, one lookup
on open; a word tap → one more, with the sentence and the word marked; rotation, Home and the
same text again → no call (the breaker's hourly count stayed 2 → 2); Back and ✕ finish the
Activity (Chrome back on top); Chat in the main window kept its own message. In Chrome, "Defs" is
in the selection menu under ⋮ and the popup floats over Chrome (single-word layout). Every lookup
returned **HTTP 401 "API key expired"** (the emulator's low-limit key), shown verbatim, no retry,
nothing spent. **Not yet seen:** a successful lookup in the popup (cards, Add to AnkiDroid), and a
close during a real stream stopping on the server. Both need a fresh key on the emulator (Ian).

Left: those two checks, then step 5 below (Pixel pre-flight and install).

## What Ian wants

> When I am on a website or somewhere else (e.g. Chrome looking at Reddit) and I see Bangla text,
> I'd like to highlight-select a word and have it pass into the app and be integrated into Anki,
> maybe as a popup floating window. If it's in a sentence I will probably want the sentence if
> possible.

So: select text in any app → pick **Defs** in the selection menu (next to Copy, Share,
Translate) → a small window floats over that app with the lookup and the card preview →
"Add to Anki" → back to what he was reading. The card carries the sentence when there is one.

## The one hard fact: Android passes only the selection

`ACTION_PROCESS_TEXT` hands the app exactly the selected characters
(`Intent.EXTRA_PROCESS_TEXT`), never the text around them. An app cannot read the surrounding
sentence from Chrome. (An accessibility service could, but it reads every screen, is a privacy
and Play-policy problem, and is out of the question.)

So the sentence comes from **what Ian selects**:

- **He selects a sentence (or more)** → **the whole sentence is looked up at once, by default**
  (Ian, 2026-12-12): Chat's sentence lookup (`chatApi.stream(sentence, deck)` with no highlighted
  words), the same as typing the sentence into Chat: the translation plus a card for each new
  word, each card carrying the sentence. One paid call (the JSON pipeline in
  `routes/chat.py`, then the free duplicate check), started on open because choosing "Defs" was
  the tap. Under the result the sentence is shown with every word tappable, like the Reader: a
  tap looks up that one word _with the sentence as context_ (`chatApi.stream(sentence, deck,
[word])`), for a word the sentence lookup did not make a card for. That is a second paid call,
  only on that tap, and shows "1 AI call".
- **He selects one word** → the popup looks up the word alone (Chat's single-word lookup), and
  offers a field to paste the sentence if he wants it on the card (pasting is free; the
  lookup with the sentence is a second tap).

"Sentence or word" is decided the way Chat decides it for typed text (`prompt_builder.select_prompt`
on the server; the client sends the text as typed), so the popup adds no rule of its own. Tell Ian
in the first report: "select the sentence, choose Defs: you get the sentence's cards; tap any
other word for its own card."

## Rules this must keep (read `client/DOCS/interaction-guidelines.md` first)

- **Only a tap starts a paid call.** Choosing "Defs" in the selection menu _is_ a tap, so a
  selection (a word or a sentence) may start its **one** lookup on open; any further lookup (a
  word tapped in the sentence) needs its own tap. Never on mount from an effect without a brake: the open-time lookup runs once per
  intent, guarded by an attempt key (the intent's text + a per-intent id), so rotation, a
  renderer restart, `onNewIntent` with the same text, or reopening from Recents never re-runs
  it. Show "1 AI call" next to whatever will spend.
- **Leaving never wastes money silently.** Back or a tap outside the window while a lookup
  streams: either cancel it (abort, stops spending) or ask. Recommended: cancel, since the
  popup is a glance, and say so in Help. With a finished, unsaved card preview, a tap outside
  must not lose it silently: ask, or keep `setFinishOnTouchOutside(false)` and close only by Back
  or an explicit Close. Pick one, state it, test it.
- **No auto-retry**; errors verbatim in the window; a breaker trip goes to the breaker banner
  (render it in the popup too).
- **No duplicate code.** Reuse `useReaderLookup`, `SentenceView`, `ReaderPanel`/`CardPreview`,
  `tokenize`, `detectScript`. The popup is a new _route component_, not a copy of Reader.
- **Two WebViews share one origin's `localStorage`.** `useChat` and `readerStore` persist there
  (zustand `persist`). If the popup page mounts those stores, its writes can overwrite Chat's
  messages in the main window (last write wins). The popup route must not mount the persisted
  stores, or must only read them. Check this on the emulator with Chat holding messages.

## Design

### Android (`:app`)

- **`LookupActivity`** (new): `exported`, an `intent-filter` for
  `android.intent.action.PROCESS_TEXT` with `mimeType="text/plain"`, label **"Defs"** (no "Anki"
  in the label). Floating: a dialog-like theme (`Theme.DeviceDefault.Dialog.NoActionBar` or a
  translucent theme with a sized window, about 90% width and 60–70% height, rounded), plus
  `excludeFromRecents`, `taskAffinity=""` and `launchMode="singleTask"` (or handle
  `onNewIntent`) so it floats over Chrome in its own task and never brings the main window up.
- It reads `EXTRA_PROCESS_TEXT` (a `CharSequence`), trims it, caps the length (put the cap in
  `shared/data/limits.json`; a few hundred characters; longer selections get the first sentence or
  a "selection too long" message), and loads the client at a popup path from
  `shared/data/android-host.json` (e.g. `"popupPath": "/popup"`), passing the text in the URL
  **fragment** (`#text=…`, never sent to the server, never logged). It never returns text
  (`EXTRA_PROCESS_TEXT_READONLY` is irrelevant: we don't set a result).
- **Extract before copying.** `MainActivity` already has: waiting for `/api/health`, the token
  cookie, `newWebView()` settings, `onJsConfirm`, the own-origin check, renderer recovery, insets
  and the `PhoneSpeech` bridge. Move what both Activities need into one shared helper (e.g.
  `WebHost.kt`) first, in its own commit, then build `LookupActivity` on it. Never copy those
  functions.
- The server is started by `DefsApp` (process-wide), so a cold start from the selection menu
  works: the popup shows "Starting…" until health answers, like the main window.
- AnkiDroid permission: the popup never prompts for it. Without it, the existing queue applies
  ("Cards will be queued"); show that line.
- A long-running lookup needs no foreground service (one call, seconds); if the popup is closed
  the call is aborted (above).

### Client

- A **`/popup` route** (`KNOWN_PATHS` in `lib/router.ts`), rendered without the app chrome (no
  tabs, no header, no Settings), Android only. Back closes the Activity (the host handles Back at
  the root with `finish()`, unlike the main window, which backgrounds).
- Parse the fragment; `detectScript` → language → deck (the same resolution Chat uses for typed
  text; the selected deck in settings for that language). A non-target-language selection shows
  a short message, no call.
- One word: run the lookup once (attempt-key brake), show `ReaderPanel`-style result and
  `CardPreview` with Add. Sentence: the same once-on-open lookup, rendered like a Chat answer
  (translation + card previews, reusing Chat's message and `CardPreview` components, not
  copies), then `SentenceView` over the tokenized sentence; a word tap → `useReaderLookup` with the
  sentence.
- After "Add to Anki" succeeds, show "Added", and close on the next Back (don't auto-close: Ian
  may want a second word from the same sentence).

## Tests (only what using it would not show)

- Opening with a sentence or a word makes exactly one call, and a re-render / remount with the
  same intent id makes none (the brake).
- A word tap in the sentence makes exactly one more call; showing the tappable sentence makes
  none.
- Closing during a stream aborts it (the `AbortSignal` fires).
- The popup route does not write the persisted Chat store (render with Chat messages present,
  assert they are unchanged in `localStorage`).

No tests for the window size, theme or layout.

## Verify on the emulator (it has Chrome)

1. `adb shell am start -a android.intent.action.PROCESS_TEXT -t text/plain --es
android.intent.extra.PROCESS_TEXT "শিবুর ইস্কুল যাবার পথে ফটিকদা তাকে প্রায়ই এইভাবে ডাকে।"
-n com.ianhuntisaak.defs/.LookupActivity` → the popup runs the sentence lookup (one paid call on
   the emulator key: `/api/session/usage` +1) and shows the cards and the tappable sentence.
2. In Chrome on the emulator, open a page with Bengali text, long-press, check "Defs" is in the
   selection menu (it may be under the ⋮ overflow), and that the popup floats over Chrome.
3. One budgeted paid lookup (Ian's low-limit emulator key; the emulator rules in `android/CLAUDE.md`
   allow it): tap one word in the sentence, Add, check the card in AnkiDroid and
   `/api/session/usage` +1 call.
4. Rotate, background, reopen from the menu: no second call. Chat in the main window keeps its
   messages.
5. Then the Pixel pre-flight in `android-app.md` ("Before anything goes on Ian's phone") and
   `scripts/android-install.sh --release -s 3B161JEHN05294`; Ian does the first real lookup.

## Docs to update with the code

`android/DOCS/file-map.md` (LookupActivity, the shared host helper), `client/DOCS/file-map.md`
(the popup route), `shared/data/android-host.json` and `limits.json`, Help (how to use it:
"select the sentence, choose Defs, tap the word"), `PLANNING/android-app.md` Start here and
decision log (the selection-only fact and the close-cancels choice).
