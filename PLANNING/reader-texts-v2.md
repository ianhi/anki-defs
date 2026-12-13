# Reader Texts v2: one central Text you can grow

Status: **built** (2026-11-29, branch `reader-texts-v2`), except the paid `speak` job (AI speech
for chosen pages). Needs Ian's phone try-out: several photos in a row, Pages sheet, marks, a
recording over HTTPS. The API as built is `DOCS/api-contract.md` ("Texts"); this doc is the design
and its reasons.

### What changed after Ian's phone try-out (2026-12-12)

- **Adding pages was hard to find** (Ian: "super unintuitive"): it hid behind a plain-text
  "Page 1 of N · Pages" link. The end of a notes Text's last page now offers "Add photos" /
  "Add text" (`AddPagesButtons`), and the page control is an outlined button.
- **Back from adding or editing went to the Library**, then a second Back to Chat. Add and edit
  now open `/reader/read/paste` and `/reader/read/photo`, children of the reading, so Back
  returns to it (a reload reopens the reading).

### What changed from the design while building

- **Photos are kept** (Ian, 2026-11-29), so every unread page has its image on the server and
  the read job takes only page ids (`POST .../read`), no images. A PDF scan page is rendered on
  the device and uploaded as the page's image first (free), so photos and scans share one path.
- `page_read` carries the page as saved (its new `revision` included), not just the content.
- Storage lives in its own module, `services/texts_store.py`, not `session.py`.
- Marks are `PUT .../marks` with `{surface, state}` in the body (no surface in the URL).
- The Text remembers `lastPageId`, not a page index, so moving pages never changes the page
  reopened.
- A recording keeps going while pages turn, and by default covers the pages turned through.
- The camera cannot reopen by itself after a shot (browsers need a tap per capture); the strip's
  Photo tile is one tap per page, and Gallery takes several at once.
- UI hints are labels, not sentences (`client/DOCS/interaction-guidelines.md` "Wording").

### After Ian's first try (2026-11-29)

- Translation never starts on open or a page turn: the mode only sets how it shows; "Translate
  page (1 AI call)" is the tap.
- Translation is saved with each page on the server (free revisits, any device). Picking a
  mode or tapping "Translate page" translates that page and every page turned to after it in
  this visit; opening a Text never does.
- Titles are editable (tap the title); "Suggest (1 AI call)" uses the registry's `cheap` model.
- Titles: the photo reader suggests one (`Title:` first line, same call, no extra cost; a few
  words naming the page when it has no heading); pasted text gets its heading or first few
  words. Existing auto-titles were shortened once.

### Remaining

- The `speak` job: AI speech for chosen pages as `tts` recordings (estimate, confirm,
  `work_plan`, one clip per page through `gateway.synthesize_speech`).
- Retake of a page that is already read (today: only unread photo pages show Retake).

## Why

Ian's feedback from reading on the phone:

1. A photo always makes a new one-page Text. A chapter is several photos, and there is no way
   to add page 2. After reading, the Photo screen still holds the old photo and offers only
   "Change photo". Taking several photos in a row should be easy.
2. Looking up a word, or adding it to Anki, does not change how it is marked. It keeps the red
   "new" underline. A looked-up word should look different for the rest of that Text.
3. Audio: several clips per Text (my recording, a native speaker's recording, an uploaded file,
   AI speech). A clip can cover some pages only, and pages added later must not be treated as
   recorded.

The server already stores `texts` + `text_pages`, but pages are keyed by position, the Text's
`source` decides everything, and editing is hard-wired to page 0. v2 makes the Text the one
datatype that pages, word marks and recordings hang off.

## The datatype (`shared/types.ts`)

```ts
type TextKind = 'notes' | 'pdf' | 'story';
//  notes: pasted and photographed pages; pages can be added, edited, moved, deleted.
//  pdf:   the file's pages in fixed order; unread pages are read one by one.
//  story: generated, read-only.

interface TextPage {
  id: string; // stable: survives moves; recordings point at it
  content: string | null; // null = not read yet (a PDF scan page, or a photo still being read)
  origin: 'paste' | 'photo' | 'pdf' | 'story';
  revision: number; // +1 on every edit, so a recording can tell it is stale
}

interface WordMark {
  surface: string; // lowercased, as it appears in the text
  state: 'lookedUp' | 'added'; // only ever upgrades
}

interface Recording {
  id: string;
  kind: 'self' | 'native' | 'upload' | 'tts';
  label: string; // "Me", "Rina", "Teacher's CD"…
  mime: string;
  durationMs: number;
  segments: RecordingSegment[]; // the pages this clip covers, in the clip's order
  createdAt: number;
}

interface RecordingSegment {
  pageId: string;
  pageRevision: number; // the page's revision when recorded
  startMs: number | null; // null until someone marks where the page starts in the clip
}

interface Text {
  id: string;
  language: string;
  title: string;
  kind: TextKind;
  pages: TextPage[]; // in reading order
  position: number; // index of the page shown last
  marks: WordMark[]; // per Text: a word marked on p.1 is marked on p.3
  recordings: Recording[];
  story?: StoryMeta;
  pdf?: PdfMeta;
  createdAt: number;
  updatedAt: number;
}
```

What each kind allows is ONE table (`TEXT_KIND_RULES` in `shared/`). The server reads it to
refuse requests, and the client reads it to show or hide buttons:

| kind  | add page | edit page | move | delete page            | recordings |
| ----- | -------- | --------- | ---- | ---------------------- | ---------- |
| notes | yes      | yes       | yes  | yes (not the last one) | yes        |
| pdf   | no       | no        | no   | no                     | yes        |
| story | no       | no        | no   | no                     | yes        |

### How recordings and pages relate

- **Many clips per Text, many clips per page.** A page can have my clip and a native
  speaker's clip. The player shows each one by its label and kind.
- **A clip lists its pages explicitly.** A clip never means "the whole Text". Record pages 1–5,
  then add pages 6–8: the clip still covers 1–5, and pages 6–8 show "no recording yet" with a
  Record button. A clip made later can cover only 6–8.
- **One long clip, several pages.** A speaker reads 5 pages in one go. The clip has 5
  segments, and `startMs` per segment lets the player jump to page 3 and follow along. Until
  someone sets the marks ("page starts here" taps while listening, free), the clip just plays
  from the start.
- **Edits.** Editing a page bumps its `revision`. A segment recorded at an older revision shows
  "recorded before the page was edited", but is kept.
- **Moves and deletes.** Moving a page changes nothing in a recording, because segments point at
  page ids. Deleting a page drops its segments, and a clip left with no segments stays in a
  "Not linked to a page" list until relinked or deleted. Audio is never deleted as a side
  effect.

## Storage (`services/texts_store.py`)

- `texts`: `source` becomes `kind` (`paste`/`photo` → `notes`). Startup migration with the
  usual backup (`pre-texts-v2`).
- `text_pages(id TEXT PK, textId, ord REAL, content, origin, revision)`. `ord` is a fractional
  sort key, so moving one page updates one row. The migration gives every page a uuid and
  copies `idx` → `ord`. The `pageCount` column goes away.
- `text_marks(textId, surface, state, PK (textId, surface))`.
- `recordings(id, textId, kind, label, mime, durationMs, fileHash, createdAt)` and
  `recording_segments(recordingId, pageId, ord, pageRevision, startMs)`. Audio files live at
  `<data dir>/files/<sha256>.<ext>`, next to the PDFs (`text_files.py`).
- Everything cascades from `texts`.

## API: small, each call returns only what it changed

**The rule.** `GET` returns the whole Text once, when it is opened. A change returns only the
thing it changed (a page, a mark, a recording), and the client patches that into its one
cached Text. Returning the whole Text every time would be simpler to code, but a mark is
written on every word tap. Sending a 300-page PDF back for each tap is wasteful on a phone over
Tailscale. It would also tempt each screen to keep its own copy.

Four resources and the two existing paid jobs. Every route except the two jobs is free:

| Route                                                  | Returns                    | Use                                                                                                                                                                             |
| ------------------------------------------------------ | -------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GET /reader/texts`                                    | summaries                  | library                                                                                                                                                                         |
| `POST /reader/texts`                                   | `Text`                     | new Text: paste content, a PDF, or `{kind: notes, photoPages: n}`                                                                                                               |
| `GET/PATCH/DELETE /reader/texts/<id>`                  | `Text` / `ok`              | open; title and position                                                                                                                                                        |
| `POST /reader/texts/<id>/pages`                        | `TextPage[]`               | add pages: `{pages: [{content} or {photo: true}], after?}`; a photo page starts unread                                                                                          |
| `PATCH /reader/texts/<id>/pages/<pageId>`              | `TextPage`                 | `{content?, after?}`: edit and/or move (`after: null` = first)                                                                                                                  |
| `DELETE /reader/texts/<id>/pages/<pageId>`             | `ok`                       | refuses the last page                                                                                                                                                           |
| `PUT /reader/texts/<id>/marks/<surface>`               | `WordMark`                 | `{state}`, upgrade only                                                                                                                                                         |
| `POST /reader/texts/<id>/recordings`                   | `Recording`                | multipart `audio`, `kind`, `label`, `pageIds`                                                                                                                                   |
| `GET/PATCH/DELETE /reader/texts/<id>/recordings/<rid>` | audio / `Recording` / `ok` | play; relabel, set `segments` (pages, start marks)                                                                                                                              |
| `POST /reader/texts/<id>/read` (paid job)              | SSE                        | today's `transcribe-all`, keyed by page id: read unread pages from their photos (`estimateOnly`, confirm above 5, `work_plan`, cancel passed in, batches of ≤10, never retried) |
| `POST /reader/texts/<id>/speak` (paid job, phase 3)    | SSE                        | AI speech for chosen pages: one TTS clip per page, the same estimate, confirm and `work_plan` rules; each clip lands as a `tts` Recording                                       |

What this drops: the single-page transcribe route (the read job with one photo replaces it),
the photo-specific create path, and editing content through the Text `PATCH`.

**Photo pages cost the same as today.** Adding photos is free and makes unread pages. Reading
them is the one paid job, the same code path the PDF scans use, so there is one place to
guard. The client sends the photos it holds. A page whose read failed stays unread with
"Retake photo".

## Client

### Taking several photos (the input)

The Photo screen becomes a **page strip**, not a single preview:

```
┌──────┐ ┌──────┐ ┌──────┐ ┌ ─ ─ ─ ┐
│  1   │ │  2   │ │  3   │   + Add
│  ✕   │ │  ✕   │ │  ✕   │   photo
└──────┘ └──────┘ └──────┘ └ ─ ─ ─ ┘
[ Read 3 pages (3 AI calls) ]
```

- "+ Add photo" opens the camera straight away. Each shot lands in the strip and the camera
  button is ready for the next one, with no confirmation between shots. "From gallery" allows
  picking several photos at once (`multiple`).
- Tap a thumbnail to see it large. ✕ removes it, and dragging reorders. All free and on the
  device, with photos compressed as they land.
- One button reads them all: "Read N pages (N AI calls)". Above 5 pages it asks to confirm
  first, as every bulk job does. Pages open as they arrive: page 1 is readable while 2 and 3
  are still being read.
- The card options (vocabulary list, fill-in-the-blanks) stay, but only with exactly one
  photo in the strip.
- With a target Text (`/reader/photo?into=<textId>`, from "Add pages" on a Text) the button
  says "Add N pages to <title>".
- After reading, the strip is cleared. Back goes from the Text to the library.

### Reading a Text

- A `notes` Text has a "Pages" sheet: the page list with origin icons and audio dots. Tap a
  page to open it, drag to move it, swipe to delete. The sheet also has **Add photos** and
  **Add text**.
- Edit edits the page shown.
- Audio bar (phase 3): it lists the clips covering this page. Play jumps to the page's start
  mark when there is one. The bar also offers Record and Upload.

### Word marks

The lookup hook writes `lookedUp` when a tap starts a lookup (once per surface; free, never
retried, a failure only logs). Adding a card from the lookup panel writes `added`.

Marker order (one per token, the first that applies):

1. active (open lookup): yellow background
2. added (this Text's mark, or a card added this session): green dotted underline
3. looked up: blue solid underline
4. new (comprehension check on): red wavy underline
5. name, known: nothing

Marks only change how a word looks. The known-share number still comes from Anki's studied
set. A legend under the toggles explains the colors.

## Decided

- **Keep the photos** (Ian, 2026-11-29), stored like the PDFs.

## Order of work

1. Storage, migration, kind rules, and the page and mark routes, with tests: the migration keeps
   every page; delete refuses the last page; a move changes one row; adding photo pages costs
   nothing; the read job makes exactly N calls and none on a 400; marks only upgrade.
2. Client: the page strip and a multi-photo read, Add pages to a Text, the Pages sheet, edit
   any page.
3. Client: word marks and the legend.
4. Audio: recordings and segments, then the `speak` job.
