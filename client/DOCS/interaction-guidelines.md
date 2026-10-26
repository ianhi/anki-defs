# Interaction guidelines

**The overriding rule: no unexpected behavior.** The same gesture does the same thing everywhere.
Nothing happens that the user didn't ask for, and nothing they did is silently lost. When a
screen would need an exception to these rules, change the screen, not the rule.

Ian set these on 2026-10-17. Every UI change follows them; a reviewer can reject a change for
breaking one.

## Navigation

- **Chat is home.** The app opens on Chat when nothing else is remembered. Every Back chain
  ends at Chat.
- **Three peer modes: Chat, Reader, Bulk.** The header switches between them. A mode's
  button shows it is active; tapping the active mode's button returns to Chat.
- **Each non-Chat mode has its own home** (Reader home, Bulk home): equal-weight options built
  with the shared `OptionTiles`.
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
  a screen can't be restored (Bulk sources keep their work in memory), it opens at its mode's
  home, never in a different mode.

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
  Bulk, "Photo of a page", "Write me a story".
- Buttons say what they do ("Read this page", "Write me a story"), not "Submit" or "OK".

## Known violations to fix

Track them here until fixed:

- **Bulk drops results when you leave (now asks first).** Switching modes or pressing Back to the
  Bulk home asks with a `window.confirm` while a job runs or results are unsaved, and canceling
  stays put. The results still live only in component state; persisting them is phase 2 of
  `PLANNING/app-modes.md`.
- **PDF scout and extract start on open.** `PdfScoutStep` and `PdfExtractStep` start paid calls
  when the step mounts, not from a button. Safe only while the previous step's tap is the sole
  way to open them; must change before Bulk's place is persisted or kept mounted.
