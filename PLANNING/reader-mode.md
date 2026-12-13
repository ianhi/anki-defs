---
status: v1-shipped
owner: coordinator
---

# Reader Mode (tap-to-define)

## Goal

Paste a passage of target-language text, render it as tappable tokens, tap any
word to get a streaming definition + "Add to Anki" without leaving the reader.

V1 scope is **pasted text only** — image/PDF input feeds the same reader UI in
later phases.

## User flow (v1)

1. User opens Reader, picks deck (uses current deck if set), pastes text into
   a textarea.
2. "Read" button tokenizes the text and renders it.
3. User taps a single token → definition panel streams in.
4. User hits "Add to Anki" → existing `CardPreview` flow runs.
5. Tokens whose word already has a session card get a subtle visual marker so
   the user can see progress through the passage.

## Layout

**Desktop**: two-pane. Text on the left (scrollable, reading-optimized
typography), sticky definition panel on the right (~360px wide). Panel is
**always mounted** — empty state when nothing is selected — so tapping a word
never causes a layout shift.

**Mobile**: single column. Text fills the viewport. Definition appears in a
**fixed-height bottom sheet** (not the header — keeps tapped word visible
above, reachable by thumb). Sheet stays mounted at fixed height; empty state
shows a hint. No layout shift on tap.

No existing primitive covers the bottom sheet — build it with the same
`fixed inset-x-0 bottom-0` + `bg-card` + `border-t` Tailwind tokens used
elsewhere in the app. **Do not pull in a third-party sheet library.**

## Tokenization

Two-pass with `Intl.Segmenter(language, ...)`:

1. `granularity: 'sentence'` — split passage into sentences, store each
   sentence's text + char range.
2. `granularity: 'word'` per sentence — produce tokens, each tagged with the
   index of its containing sentence. Filter out non-word-like segments
   (punctuation, whitespace) via the `isWordLike` flag.

Tap → look up the token's sentence → send that sentence as `newMessage`.

Handles Bangla conjuncts, Spanish/Kurdish whitespace, and CJK correctly with
no per-language code.

Language tag comes from `useSettingsStore.resolveDeckLanguage(deck)`
(`client/src/hooks/useSettings.ts:14,45-46`) — returns BCP-47 like `bn-IN`,
`es-MX`, `kmr`. Same call `CardPreview` and `MessageInput` use today. **Do
not** look up a `language` field on a deck model — there isn't one;
deck→language lives in the settings `deckLanguages` map.

Each token renders as a real `<button type="button">` (not `<span onClick>`)
so focus rings and Enter/Space activation work for free. Style modeled on the
`MessageInput` badge buttons (`MessageInput.tsx:247-263`).

## Definition lookup

Each tap fires a **fresh** API call — never cache. Rationale: homonyms
(e.g. "banco" = bank/bench) need disambiguation by surrounding context, and a
cache keyed on the word alone would return the wrong sense.

Endpoint: reuse `chatApi.stream(message, deck, highlightedWords, ...)`
(`client/src/lib/api.ts:216-228`) the same way Chat does. Pass the **full
sentence containing the tapped word** as `newMessage`, with
`highlightedWords: [word]`. The existing prompt handles sentence context;
sense disambiguation comes free with no backend changes.

If the passage has no detectable sentence boundary, send the whole passage as
the sentence — same as pasting a fragment into the main chat today. **Apply
a length cap** (e.g. truncate to ~500 chars around the tapped word) so a
giant unpunctuated passage doesn't blow up prompt cost.

**Tap-while-streaming**: if a new tap arrives while a previous stream is
in-flight, **abort** the previous stream (same `AbortController` pattern as
`useChat.ts:85`) and start the new one. Do not queue.

**Multi-card streams**: a single response can yield multiple `card_preview`
events. Render **all of them stacked** in the panel, same as `MessageList`
does — do not silently drop after the first.

**Streaming render** mirrors `MessageList`: show the assistant's streaming
`text` (markdown preamble) above the `cardPreviews[]`, not just the cards.
Pass `onRetryWithContext` through to `CardPreview` so the "Not right? Add
context…" affordance Chat users expect still works
(`CardPreview.tsx:38,676-722`).

**Errors**: render `assistantMessage.error` in the panel with the existing
destructive-block convention used in `MessageList` / `CardPreview.tsx:672-674`.

## Persistence

Persist the pasted passage to **localStorage**, matching how Chat persists
`inputDraft` and `messages` via Zustand `persist` (`useChat.ts:37-63`). Add a
new key to `client/src/lib/storage-keys.ts` (e.g. `READER_STORAGE_KEY`).
Losing a 500-word paste on reload would be surprising given Chat's behavior.

The earlier "server-side SQLite" idea is dropped — localStorage matches
existing conventions and avoids new backend surface.

## Added-word marker

Derive the "already added" token set from the existing `useSessionCards`
store (the same source `CardPreview.tsx:94-107` uses), not from local Reader
state. Free cross-passage memory, single source of truth.

## Other conventions to honor

- **`leftHanded` setting**: if Reader builds custom controls around the
  panel, honor `useSettingsStore(s => s.settings.leftHanded)` — see
  `CardPreview.tsx:494` for the flip pattern.
- **Banners**: `<NoteTypeHealth />` is rendered in `App.tsx:184` above the
  active screen, so Reader inherits it automatically. `KeyringWarning` lives
  only in Settings; Reader does not need it.
- **Routing**: add Reader as a sibling branch in the
  `showPhoto/showPdf/Chat` conditional at `App.tsx:186-197`, with a header
  button next to Camera/FileText.

## Phases

### v1 — Pasted text, tap-to-define (this plan)

- New: `client/src/components/Reader.tsx`, `client/src/lib/tokenize.ts`.
- Add `READER_STORAGE_KEY` in `storage-keys.ts`.
- Add header button + branch in `App.tsx`.
- Textarea → tokenized view toggle.
- Desktop sidebar / mobile bottom sheet for definitions.
- Streaming text + multi-card stack + error block + retry-with-context.
- Abort-on-new-tap.
- Derive added-token markers from `useSessionCards`.
- No backend changes.

### v2 — Phrase selection

- Long-press (mobile) or drag-select (desktop) for multi-token phrases.
- Sends phrase as a single `newMessage`.
- Real UI rabbit hole on touch — explicitly deferred from v1.

### v3 — OCR / image input feeds reader

- Reuse photo pipeline to extract text, then drop user into Reader with the
  text pre-populated.
- Image-vocab and Reader collapse into one screen with different ingestion
  methods.

## Open questions (defer past v1)

- "Next unknown word" navigation (skip to tokens without a session card)?
- Relationship with planned **unmarked sentence mode** — may collapse into
  one feature.

## Files to touch (v1)

- `client/src/components/Reader.tsx` (new)
- `client/src/lib/tokenize.ts` (new — thin two-pass `Intl.Segmenter` wrapper)
- `client/src/lib/storage-keys.ts` — add `READER_STORAGE_KEY`
- `client/src/App.tsx` — header button + screen branch
- No backend, no shared types, no Python changes

## Out of scope (v1)

- Multi-token phrase selection
- Image/PDF input
- Per-passage progress tracking beyond the global session-cards marker

## Cost safety (landed)

A client SSE reconnect loop in the comprehensibility check once produced
thousands of unintended Gemini calls. Fixed structurally (commit
`feat(cost-safety)`):

- **Circuit breaker** (`services/ai_circuit.py`) at the single AI dispatch
  chokepoint — short/medium/long sliding windows, hourly latch, env-tunable,
  with an actionable `to_notice()` payload. Proven by offline storm-replay tests.
- **Storm fix**: `useStreamingFetch` returns a stable memoized object; the
  comprehensibility effect has an attempt-key brake (no auto-retry on error).
- **Key-logging redaction** + httpx silencing.
- **Deck-side lemmatization is now opt-in** (`settings.aiDeckLemmatization`,
  default off). For decks that already store dictionary forms it was redundant
  paid work; passage words are still lemmatized regardless.
- **A page is checked only on a tap** (Ian, 2026-12-12): switching Highlight unknown on checks
  the page shown; any other page shows "Highlight unknown on this page" instead of checking by
  itself. "Every new page by itself" (`autoCheckPages`, off by default) restores the automatic
  check; a story's check stays automatic (it comes with the story).

### Follow-ups (remaining)

- **Tripped-breaker banner UI** + global `/api/ai/circuit` poll.
- **>5–10 request confirmation gate** before a first-time deck index build.
- **Usage dashboard page** (`/api/usage/series`, CSS bar charts) — requests /
  cost / tokens by time bucket.
- **Rule-based (code) lemmatization** for Bangla as a free alternative to AI
  lemmatization. Bangla inflectional morphology (case/number/postposition
  suffixes, hasanta conjuncts) is regular enough to strip with a suffix-rule
  table or a library, eliminating AI cost for the deck side entirely. Investigate
  available Bangla lemmatizers / stemmers before hand-rolling.
