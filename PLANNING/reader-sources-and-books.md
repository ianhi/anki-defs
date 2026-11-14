# Reader: more sources, books, and phone reading controls

Status: **§1 built (2026-10-26, needs a real-phone try-out); §2–3 decided, not built** (usage notes 2026-10-25; Ian answered the open questions the same
day). Build order: (1) phone controls, (2) books, (3) link import, then PDF import.

## 1. Phone reading controls — BUILT 2026-10-26 (client only, no API change)

Built, then revised after Ian's first phone try (2026-10-26): Hold reveals **all** English
while holding anywhere in the passage (a finger on one line covered it; long-press selection
is off in Hold); Side mode is a finger-following pager over one grid, a row per sentence, so
both sides share heights (no scroll re-anchoring needed); English on phones is full size and
contrast. The design notes below are the first version.

### 1a. "Hold" translation mode (Ian: "the below holds its space, but the English isn't always visible; I have to hold down on it to reveal it")

A fourth option in the English selector, a self-test variant of "Below":

- `readerStore.ts`: `TranslationMode = 'off' | 'inline' | 'hidden' | 'parallel'`, with a doc
  comment. No store migration is needed (a new value; the persisted `'inline'` and the others
  stay valid).
- `ReaderControls.tsx` `TranslationModeToggle`: add `{ value: 'hidden', icon: Hand, short:
'Hold', long: 'English under each sentence, hidden until you press and hold it' }` between
  Below and Side (import `Hand` from lucide-react). Picking it is a tap, so it may start the
  translation exactly like Below (`useReaderTranslation` only special-cases `'off'`; check that
  nothing else compares modes — `Reader.tsx:149` only checks `'parallel'` for width).
- `SentenceView.tsx`: render `'hidden'` like `'inline'`, but the `TranslationCell` takes a
  `concealed` prop. Concealed: keep the text in the DOM so the line keeps its height, but make
  it `text-transparent` on a `bg-muted rounded` bar (shows something is there). Reveal while
  pressed: `onPointerDown` → shown; `onPointerUp` / `onPointerLeave` / `onPointerCancel` →
  hidden. Add `select-none`, `onContextMenu={e => e.preventDefault()}` and
  `style={{ WebkitTouchCallout: 'none' }}` so a long press on the phone does not open the text
  selection or callout menu. Keyboard: `tabIndex={0}`, reveal on Space/Enter keydown, hide on
  keyup; `aria-label="Hold to show the English"`. "Translating…" and the "—" placeholder are
  not concealed.

### 1b. Swipe to switch sides in parallel mode on phones

`SentenceView.tsx` `ParallelView` already shows one side at a time below `md` with
`MobileParallelToggle` (Target / English), and each row pairs a sentence with its translation.

- A horizontal swipe on the view flips the side: on `touchstart` record x/y; on `touchend`,
  if `|dx| > 60px` and `|dx| > 2·|dy|`, swipe left → English, swipe right → Target. Ignore it
  at `md` and up (both columns visible). Vertical scrolling must stay untouched (no
  `preventDefault` on `touchmove`).
- **Keep the reading position** (Ian: "they need to scroll together"): the two sides have
  different heights, so before switching, find the first row of the visible side whose bottom
  is below the top of the scroll container, and record its `getBoundingClientRect().top`.
  After the switch (`useLayoutEffect` on the side), find the same row index on the other side
  and scroll the nearest scrollable ancestor (walk up for `overflow-y: auto|scroll`) by
  `newTop - oldTop`. Give each cell `data-row={idx}`. The toggle buttons use the same
  anchored switch.

### Tests (vitest, `components/reader/`)

- Hold: concealed text is present but not visible; pointerdown reveals, pointerup hides; the
  mode is selectable from the toggle.
- Swipe: a left swipe switches to English, a right swipe back, and a mostly-vertical gesture
  does nothing.
- Verify on a real phone width: the headless-Chrome window has a ~500px minimum, so render the
  app inside a 360px `<iframe>` for screenshots (that is how the phone header was checked on
  2026-10-25).

Docs: `client/DOCS/file-map.md` only if files are added; note the new mode in
`reader-translation-mode.md`.

## 2. Books: page photos that build up over time

**Today.** A page photo in the Reader (`POST /api/reader/texts` with an image, 1 vision call per tap)
becomes Reader text and is then gone: nothing is stored, nothing is tied to a book. The only
library is the Text library (`session.texts`: pasted text, photos, PDFs and generated stories).

**Phone → desktop.** Both are clients of the same server (the add-on or python-server on the
desktop; the phone reaches it over Tailscale), so anything the server stores is already shared.
The work is storing it.

**Decided: text only per page** (no images kept).

- `books(id, title, deck, createdAt)` and `book_pages(id, bookId, position, text, createdAt)`
  in `session.db` (`services/session.py`, next to the story library); one library list showing
  stories and books.
- After a transcription: "Add page to book…" (pick a book or create one). Reading a book opens
  its pages in order; pages can be reordered and deleted; a page can also be added from pasted
  text.
- Routes in a shared route module (both servers get them automatically through
  `web_app.build_app`); run `scripts/export-api-contract.py`; update `DOCS/api-contract.md`
  and `shared/types.ts`.
- No new paid calls: one vision call per page photo, as today. Re-reading a saved page is free.

## 3. Reader input from a link or a PDF

- **Link**: the server fetches the page and extracts the readable text (no AI, free). Needs an
  SSRF guard (public http(s) only; no loopback, private or Tailscale addresses; size and time
  caps) and a readability extractor (a small dependency, which must also be vendored into the
  add-on like httpx).
- **PDF**: the client already extracts PDF text with pdfjs for the Bulk PDF flow
  (`components/pdf/`). Extract that extractor into a shared module first (CLAUDE.md "Extract
  before copying"), add a page-range picker and hand the text to the Reader. Free. Scanned PDFs
  (no text layer) would need a vision call per page, under the >5-call estimate-and-confirm
  rule.
- Either source can be saved as a book (section 2).
