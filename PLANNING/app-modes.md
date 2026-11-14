# App modes: Chat and Reader

Status: **phases 1-4 and "One data type: Text" implemented (2026-11-14), needs QA on a phone; phase 5 docs done; see "Remaining"**. Decided by Ian: Bulk stops being a mode. Photo and
PDF become sources in the Reader, and after picking a source you choose to read it or make cards
from it. This replaces the `Chat | Reader | Bulk` design of 2026-10-17 (phase 1 of that design
shipped and is what this plan reworks).

## Idea

**Overriding rule (Ian, 2026-10-17): uniform, consistent interaction, with no unexpected behavior.**
The standing rules are in `client/DOCS/interaction-guidelines.md`. This plan applies them to the
modes, and every change here must follow them.

Ian (2026-11-14), on PDF living only in Bulk and photo living in both: "shouldn't that and
pictures just be an input into the same mode? seems like these should not really be separate
things". The old split was by input (Reader had paste/photo/story, Bulk had photo/PDF), so a PDF
could not be read and a page could not be read and then turned into cards. The new split is by
**what you want to do** with a source:

| Mode       | What it is for                                       | Sources                                              |
| ---------- | ---------------------------------------------------- | ---------------------------------------------------- |
| **Chat**   | Look up a word or sentence you met somewhere         | Typed text                                           |
| **Reader** | Work with a text: read it, or make cards from it all | Paste text, Photo, PDF, Write me a story (+ library) |

After a source is picked, two actions:

- **Read it**: tap-to-define, one card per tapped word (today's Reader).
- **Make cards from it**: today's Bulk flows. A photo becomes cards from a word list or from
  exercises (cloze); a PDF chapter becomes cards from its vocabulary (scout, then extract).

Not every source offers both. Paste text and a story are read only (no bulk flow takes plain text
today; "make cards from pasted text" is a later idea, not in this plan).

## One data type: Text (Ian, 2026-11-14) -- built

**Built (2026-11-14).** Differences from the first draft below: a Text names its **`language`** (code,
resolved from the deck in use when it is created), not a deck (Ian: where cards go is a separate
follow-up); the library lists every language; a PDF's `pdf.hasFile` says whether the file is stored. Pasted
and photographed Texts can be edited in place (`PATCH content`). Not built: cards from a scanned PDF.

Ian: "pictures, pdfs, pasted text, AI writing are all sources for the same basic datatype ... with
optional fields for different sources." So the Reader has **one** saved thing, a **Text**, and
**one** library. No per-source tables, routes, stores or library sections.

```ts
interface Text {
  id: string;
  language: string; // language code, e.g. 'bn-IN'; never a deck
  title: string;
  source: 'paste' | 'photo' | 'pdf' | 'story';
  pageCount: number;
  position: number; // last page shown (0-based), so reopening resumes there
  createdAt: number;
  updatedAt: number;
  // optional, per source
  titleTranslation?: string; // story
  story?: { lengthWords; targetKnownPct; level; topic?; targetWords?; newWords };
  pdf?: { fileName: string; fileHash: string; textLayer: boolean; hasFile: boolean }; // file kept on the server
}
interface TextPage {
  index: number;
  content: string | null;
} // null = not read yet (a scan)
```

- **Pages are the one unit for every source.** Paste, photo and story are one page; a PDF has one
  page per PDF page. A page is what the Reader shows, with Previous/Next when there is more than
  one. This also settles the length trap: a page is always small enough for comprehensibility
  and translation. Chapter-by-section reading goes away; for a text PDF the chapter list just
  jumps to the chapter's first page.
- **Content per source.** Paste: typed text. Photo: one transcribe call. Story: generated (its
  paragraphs stay as `\n\n`-separated text so per-paragraph audio is unchanged). PDF with text:
  the embedded page text, filled when the PDF is first opened (free). Scanned PDF: `null` until
  read from the page image (1 call per page, on a tap, or "Read all (N AI calls)" as one bulk job).
- **Saved when it exists.** A story is saved when generated (as today); a pasted or photographed
  text when you tap Read; a PDF when you open it (with its file, so a scan can be reopened and its
  unread pages rendered later without picking the file again).
- **One library** on the Reader home: every Text, newest-updated first, row = title + a few words
  ("Story · A2", "PDF · 3/12 pages", "Photo"). Tap reopens at `position`; delete removes the Text,
  its pages and any file.
- **Server:** tables `texts` (`language` + common columns + a `meta` JSON column for the optional fields) and
  `text_pages (textId, idx, content)`; PDF files under the backend's data dir (`<dir>/files/<sha256>.pdf`).
  One route family `/api/reader/texts` (list, get with pages, create, patch title/position,
  delete, file download, page transcribe, transcribe-all). `POST /api/reader/story` creates a
  Text. The `stories` and `pdf_pages` tables, `/api/reader/stories*`, `/api/reader/pdf-pages`
  and the `pdfHash`/`page` fields on `/api/reader/transcribe` are migrated and deleted (no shims).
  Migration runs once at startup, after a backup of `session.db`: each story becomes a story
  Text (its deck replaced by the deck's language code); saved `pdf_pages` become a PDF Text per hash, titled "PDF" with no file (opening the same
  file again finds it by hash and attaches the file).
- **Client:** `readerStore` holds the open Text id and page, not a free-floating passage. One API
  module, `lib/api/texts.ts`; `StoryLibrary` becomes the library of Texts.

## Proposal

1. **Header: `Chat | Reader`.** The segmented `ModeSwitch` keeps its look with two segments.
   History, help and settings stay as utility icons.
2. **Reader home: four tiles plus the library.** "Paste text", "Photo", "PDF", "Write me a story",
   then the saved stories. Tiles use `OptionTiles` at fixed height.
3. **Photo** (`/reader/photo`): pick or take a photo (free, compressed on the device), then three
   buttons with their cost:
   - "Read this page": 1 vision call (`reader-transcribe`), opens it in the reader.
   - "Cards from a word list": today's vocab extract (`photo-extract`), then the generate step.
   - "Cards from exercises": today's cloze flow (`photo-cloze-transcribe`, then review).
     The two OCR prompts stay separate on purpose: reading keeps running text, exercises keep blanks
     and headings. The button picks the prompt, so the user never sees two kinds of photo.
4. **PDF** (`/reader/pdf`): pick a PDF, then pick a chapter (text pulled out on the device with
   pdfjs, free). Then two buttons:
   - "Read this chapter": free for a PDF with real text. Opens the chapter's text in the reader
     one section at a time (see the length trap below), with next/previous section.
   - "Make cards": today's scout → pick sections → extract, with its estimate and confirm.
5. **Back goes up one level** through the new chain: Reader home ← source (photo/PDF picked) ←
   the action's screens. The URL paths change (see Handoff); the old `/bulk/*` paths are deleted,
   not redirected (no shims), and an unknown stored path already lands on Chat.
6. **One image picker.** `PhotoPassage` and `PhotoCapture`'s `UploadStep` each pick and compress
   an image today; the shared photo screen uses one picker (`useImageInput` +
   `lib/imageCompression.ts`). This absorbs the old phase 3.
7. **Help page, file map, interaction guidelines and docs site** describe two modes and the
   source → action shape, in these words.

## Cost

No new paid routes. Every paid call stays behind its existing button and estimate (reader
transcribe, photo extract, cloze transcribe, PDF scout and extract, story). Reading a text PDF is
free to open; the Reader's existing paid runs (comprehensibility, translation when on) then apply
to the section shown, exactly as for pasted text. The page-image fallback (phase 4) is the one
new paid use of an existing route: `reader-transcribe`, 1 vision call per page, on a tap, with an
estimate for more than one page.

## Questions for Ian

1. ~~Real text or scans?~~ **Answered: a mix.** Some PDFs have real text; some are scans whose
   embedded text layer exists but is often unreliable for Bangla (bad OCR, or legacy fonts mapped
   to the wrong characters). Hence the page-image fallback, phase 4.
2. Settled: Bulk goes; two modes, `Chat | Reader`; a source first, then Read or Make cards.

## Phases

1. ~~PDF steps start paid work only from a tap~~ **Done (2026-11-14).** `PdfScoutStep` shows the
   section count and "Start scout (1 AI call)"; `PdfExtractStep` counts the calls on open (free,
   `estimateOnly`) and shows "Start extract (N AI calls)", confirming above 5. A ref guard stops a
   double tap; leaving still aborts.
2. ~~Sources in the Reader~~ **Done (2026-11-14).** Two-segment header `Chat | Reader`; Reader home
   with four tiles (Paste text, Photo, PDF, Write me a story) + library; `/reader/photo` (one
   picker; "Read this page (1 AI call)", "Cards from a word list", "Cards from exercises" at
   `/reader/photo/{words,exercises}`); `/reader/pdf` (picker, chapters or pages; "Make cards" goes
   to `/reader/pdf/cards`); `BulkHome`, the `/bulk*` paths and the Bulk name are gone (dev example
   loader of the old upload step too). In-memory sources in `reader/sourceStore.ts`.
3. ~~Read a PDF chapter~~ **Done (2026-11-14).** "Read this chapter" opens section 1 in the Reader;
   `PdfReadingNav` moves a section at a time (free). The source is in memory only.
4. ~~Page-image fallback for PDFs~~ **Done (2026-11-14), page by page instead of with an estimate.**
   A PDF with no text layer (`hasTextLayer`: under half the pages carry 20+ characters) is read page by
   page: "Read page N (1 AI call)" renders that page with pdfjs and sends it through
   `/api/reader/transcribe` with `pdfHash` + `page`; the server saves it (`pdf_pages`), so a page is never
   paid for twice. Opening or moving between pages never calls; there is no "read all". A text PDF can
   also be read by page ("Read by page instead"); a page whose embedded text is in the wrong script for the
   deck shows "Read page N from the image (1 AI call)". The checked test PDF has 0 characters on all 12
   pages and no outline, so it opens in pages mode.
5. ~~Docs~~ **Done (2026-11-14).** Help page, `client/DOCS/file-map.md`, interaction guidelines (two modes), docs site.

Phase 1 was its own agent (small, safety). Then phases 2-4 together: Ian's first real PDF
needs phase 4 (see "Ian's test PDF").

**Ian's test PDF (2026-11-14):** Satyajit Ray, "Shibu ar Rakkhosher Katha"
(`https://jyotirjagat.wordpress.com/wp-content/uploads/2016/10/satyajit-ray-shibu-ar-rakkhosh-er-katha.pdf`).
12 pages, "Microsoft: Print To PDF" of grayscale scans (~180 dpi, one image per page), **no text
layer at all** (`pdftotext` returns nothing), and no outline. Clean print, some pages carry a
watermark stamp over a few lines. Consequences:

- The chapter picker has nothing to work with: a PDF without text offers **pages** (all, or a
  range), not chapters.
- Reading it means the page-image path: 12 vision calls for the whole story, estimated at about
  $0.01 a page (≈$0.10-0.15 total, Gemini 3.8 Flash list price; unmeasured).
- **Transcribed pages must be kept** (per PDF, keyed by a hash of the file, per page), so opening
  the same PDF again never pays twice. Store them with the story library (server session DB), not
  only in browser storage.

## Handoff notes (for the implementing agent)

**Start here**

- Worktrees branch from a stale `origin/main` (main is unpushed). Before anything else run
  `git reset --hard <current local main sha>` and confirm `client/src/lib/router.ts` exists.
- Ownership: `client/` only. No server or contract change is needed: every route used here exists.

**Where things live** (checked at `2b17f62`)

- Screens are URL paths in `lib/router.ts` (`KNOWN_PATHS`, `normalizePath`, `parentOf`); the
  history always holds the parent chain, so Back is one level. Today: `/`, `/reader`,
  `/reader/{paste,photo,story,read}`, `/bulk`, `/bulk/{words,exercises,pdf}`. `normalizePath`
  sends `/bulk/*` to `/bulk` on reload because Bulk work lives only in memory; keep that rule
  for the new photo-cards and PDF screens (reload → their source screen or the Reader home).
- `App.tsx` picks the screen from the path (`modeOf(path)`; `/bulk/*` branches render `PdfPage`,
  `PhotoCapture mode=…`, `BulkHome`). `components/ModeSwitch.tsx` is the segmented header.
- Reader: `components/Reader.tsx`, `reader/ReaderHome.tsx` (tiles), `reader/PhotoPassage.tsx`
  (pick photo → "Read this page" → `readerApi.transcribe` → `loadTranscription` → `/reader/paste`),
  `reader/readerStore.ts` (persisted passage; the view is in the URL).
- Photo cards: `components/photo/PhotoCapture.tsx` (`mode: 'vocab' | 'cloze'`), steps `UploadStep`,
  `ExtractStep`, `GenerateStep`, `ClozeTranscribeStep`, `ClozeReviewStep`; `useImageInput.ts`.
- PDF: `components/pdf/PdfPage.tsx` (`Step = 'upload' | 'chapters' | 'scout' | 'extract'`),
  `PdfUploadStep`, `PdfChapterStep`, `PdfScoutStep`, `PdfExtractStep`; text extraction in
  `lib/pdf.ts` (`loadPdf`, `extractOutline`, `getSectionText`).
- Leave guard: `lib/leaveGuard.ts` (`useLeaveWarning`, `confirmLeave`); `router.navigate` asks
  through it.

**Traps**

- **A whole chapter is too long to read in one go.** The Reader runs comprehensibility on the
  passage (`reader/useComprehensibility.ts`, braked auto-run) and the server refuses a text with
  more than `CONFIRM_ABOVE_CALLS` (5) lemmatize chunks of 150 new words
  (`lemma_index.lemmatize`); translation is capped at 40,000 characters
  (`MAX_TRANSLATE_CHARS`). So "Read this chapter" shows one section (from `getSectionText`) at a
  time, never the whole chapter as one passage. Verify against a real chapter's sizes.
- **Leaving with unsaved cards asks first.** Keep the existing `useLeaveWarning` behavior on the
  photo-cards and PDF-cards screens when they move.
- **Two OCR prompts, on purpose.** Don't merge `photo-cloze-transcribe` and `reader-transcribe`.

**Constraints**

- Phone first, and no layout shift (Ian strongly dislikes it). Reserve space for status lines and
  keep tile and button heights fixed.
- No new paid paths. Every paid button shows its cost.
- Tests: few and useful (root CLAUDE.md "Tests"). Worth one each: re-opening a PDF step makes no
  paid call until its button is tapped; the router's parent chain for the new paths (Back is one
  level; `/bulk*` paths land on Chat). Delete tests for screens that no longer exist. No tests of
  layout or markup.
- Run `npm run check` and `cd client && npx vitest run`.
- Docs in the same commit: this plan's status, `PLANNING/INDEX.md`, `client/DOCS/file-map.md`,
  `client/DOCS/interaction-guidelines.md` (two modes; the known violation about PDF steps goes when
  fixed), `components/HelpPage.tsx`.

## Remaining

- **Make cards from a scanned PDF**: not offered (no chapter list without text). Scout/extract take
  text, so it needs the transcribed pages fed in as sections, with the estimate and confirm.
- **Text follow-ups:** phases 3-4 above (section-by-section reading, `pdf_pages`, "no read all") are
  superseded by the Text section: pages are the one unit, "Read all (N AI calls)" exists. Translation and
  "highlight unknown" still auto-run on the page shown when switched on (their existing brakes apply), so
  moving to another page runs them again for that page. Not run on a phone yet; no page was transcribed.
- **Card results are still in component state** (the leave guard asks first).
- The photo exercise screen asks before leaving from the moment it opens (its results live in child steps).
- Page rendering (`renderPageToBlob`) and the text-layer check were verified only by reasoning and a node
  pdfjs text-extraction run on the test PDF; no page was transcribed (no paid calls were made).
