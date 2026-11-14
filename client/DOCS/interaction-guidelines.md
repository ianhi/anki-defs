# Interaction guidelines

**The overriding rule: no unexpected behavior.** The same gesture does the same thing everywhere.
Nothing happens that the user didn't ask for, and nothing they did is silently lost. When a
screen would need an exception to these rules, change the screen, not the rule.

Ian set these on 2026-10-17. Every UI change follows them; a reviewer can reject a change for
breaking one.

## Navigation

- **Chat is home.** The app opens on Chat when nothing else is remembered. Every Back chain
  ends at Chat.
- **Two peer modes: Chat, Reader.** The header switches between them. A mode's
  button shows it is active; tapping the active mode's button returns to Chat.
- **The Reader has a home** (Paste text, Photo, PDF, Write me a story, then the library of saved texts):
  equal-weight options built with the shared `OptionTiles`. A source (photo, PDF) is picked
  first; then you choose what to do with it (read it, or make cards from it).
- **Back goes up exactly one level.** From an option inside a mode, Back goes to that mode's
  home. From the mode's home, Back goes to Chat. Back never jumps sideways into another mode,
  and never skips a level.
- **Back is always in the same place** on every screen but Chat: the top-left of the screen bar
  under the header (`ScreenBar`, "← Back" plus the screen's name). Screens never add their own.
  (Ian, 2026-10-26; it was bottom-left, which put it below long content or among controls.)
- **The browser's and the phone's Back are the same Back.** Every screen is a URL
  (`lib/router.ts`) and the history holds exactly its chain of parents, so the system Back goes
  up one level too, and Forward works. Settings, Help and History are one entry on top: Back
  closes them first.
- **The app remembers where you were.** Reloading restores the URL; opening the app at `/`
  restores the last screen. Content is restored too (as the Reader does with `readerStore`). If
  a screen can't be restored (the card screens keep their work in memory), it opens at its source
  screen, never in a different mode.

## Paid actions (AI and TTS)

- **Only a tap starts a paid call.** It never starts on mount, on navigation, on typing, or as
  a retry. Every paid button shows its cost next to it ("1 AI call", or an estimate).
- **More than ~5 calls asks first**, showing the estimate, and so does anything long (Play all).
- **Leaving never wastes money silently.** Leaving a screen with a running job either cancels
  it (and stops spending) or asks first. Leaving a screen with results the user paid for but
  hasn't saved asks first, or keeps the results for when they come back.
- **No automatic retry.** After an error, a Retry button is the only way to try again.

## Feedback and errors

- **Every tap answers right away** (button state, spinner, or a status line). A button that
  can't act right now is disabled, not silent.
- **Errors show the server's message verbatim**, where the action happened, in a reserved status
  row. A cost-breaker trip always goes to the breaker banner.
- **"Nothing found" is a message, not an error and not a retry.**

## Layout

- **Phone first, no layout shift.** Reserve space for status lines, progress and results before
  they arrive. Content never jumps when something loads, fails or finishes.
- **Same building blocks everywhere:** `components/ui/` primitives, `OptionTiles` for mode homes,
  the same chip style for choices (length, %, level), and the same status-row pattern.

## Wording

- One name per thing across the header, the homes, the help page and the docs: Chat, Reader,
  Photo, PDF, "Write me a story".
- **Labels, not sentences** (Ian, 2026-11-14: "i hate sentences in the UI"). Status lines,
  placeholders and hints are a few words: "Not read yet", "Reading page 3…", "No text found".
  No explanations of how the app works, no "this takes a few seconds". The cost goes on the
  button ("1 AI call"), not in a sentence.
- Buttons say what they do ("Read this page", "Write me a story"), not "Submit" or "OK".

## Known violations to fix

Track them here until fixed:

- **Card results live only in component state.** Leaving the photo or PDF card screens asks
  first (`window.confirm`) while a job runs or results are unsaved, and canceling stays put. The
  photo exercise screen asks from the moment it opens (its results live in child steps).
  Persisting them is open in `PLANNING/app-modes.md`.
