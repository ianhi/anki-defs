# Reader: more sources, books, and phone reading controls

Status: **design, open questions for Ian** (from usage notes, 2026-10-25). Nothing built yet.

## 1. Books: page photos that build up over time

**Today.** A page photo in the Reader (`POST /api/reader/transcribe`, 1 vision call per tap)
becomes Reader text and is then gone: nothing is stored, nothing is tied to a book, and the
desktop never sees it. The only library is the story library (`session.stories`, generated
stories).

**Ask.** Photos taken on the phone show up on the desktop, grouped under a book, with pages
added at different times.

**Note on "phone → desktop".** Both are clients of the same server (the add-on or
python-server on the desktop; the phone reaches it over Tailscale). Anything the server stores
is already shared; the work is storing it.

**Proposed shape** (pending answers below):

- `books(id, title, deck, createdAt)` and `book_pages(id, bookId, position, text, createdAt,
imageFile?)` in `session.db`; one library list for stories and books.
- Reader → "Add page to book…" after a transcription (pick or create a book); the page is
  saved with its transcription. Reading a book opens its pages in order; pages can be
  reordered and deleted.
- No new paid calls: one vision call per page photo, as today. Re-reading a saved page is
  free.

Open: keep the photo too (disk use, lets you re-transcribe), or text only?

## 2. Reader input from a link or a PDF

**Ask.** The Reader should also take a web link or an uploaded PDF.

- **Link**: the server fetches the page and extracts the readable text (no AI, free).
  Needs: SSRF guard (public http(s) only, size and time caps), readability extraction
  (a small dependency, also vendored into the add-on).
- **PDF**: the client already extracts PDF text with pdfjs for the Bulk PDF flow
  (`components/pdf/`); reuse that extractor (shared, not copied) and add a page-range
  picker, then hand the text to the Reader. Free. Scanned PDFs (no text layer) would need
  the vision call per page, with the >5-call estimate-and-confirm rule.
- Either source can be saved as a book (section 1).

## 3. Phone reading controls

- **Swipe to switch sides** in parallel mode on phones: a horizontal swipe flips
  source ↔ translation (`SentenceView` `ParallelView` already shows one side at a time with a
  toggle; rows keep each sentence paired, so the reading position holds). Buildable now.
- **Gloss pop-ups**: in a story, the new words' English glosses are listed below the text.
  Ask: tap a glossed word in the text to see its gloss in place (a small pop-over), plus a
  control to show/hide all glosses inline. Open: is that the intent?

## Order (proposed)

1. Swipe + gloss pop-ups (small, client only).
2. Books with saved page transcriptions.
3. Link import, then PDF import.
