# Reader Texts v2: one central Text you can grow

Status: **design, awaiting Ian's OK** (2026-11-29). Nothing below is built yet except the
relabeled photo options.

## Why

Ian's feedback from reading on the phone:

1. A photo always makes a new one-page Text. A book chapter is several photos, and there is no
   way to add page 2. After reading, the Photo screen still holds the old photo and offers only
   "Change photo".
2. Looking up a word, or adding it to Anki, does not change how it is marked. It keeps the red
   "new" underline. A word you looked up should look different for the rest of that Text.
3. Later: audio for a Text (my own recording, a native speaker's recording or an uploaded file,
   or AI speech for the whole Text).

The server already stores `texts` + `text_pages`, but pages are keyed by position, the Text's
`source` decides everything, and editing is hard-wired to page 0. v2 makes the Text the one
datatype that pages, word marks and (later) recordings hang off.

## The datatype (`shared/types.ts`)

```ts
type TextKind = 'notes' | 'pdf' | 'story';
//  notes: built by the user from pasted and photographed pages; pages can be added,
//         edited, reordered and deleted.
//  pdf:   pages are the file's pages, fixed order; unread pages get read one by one.
//  story: generated; one or more paragraphs pages, read-only.

type PageOrigin = 'paste' | 'photo' | 'pdf' | 'story';

interface TextPage {
  id: string; // stable: survives reorder; marks and recordings point at it
  content: string | null; // null = not read yet (PDF scan page)
  origin: PageOrigin;
  createdAt: number;
}

type WordMarkState = 'lookedUp' | 'added';

interface WordMark {
  surface: string; // lowercased form as it appears in the text
  state: WordMarkState; // 'added' wins over 'lookedUp'; never goes back
  updatedAt: number;
}

interface Text {
  id: string;
  language: string;
  title: string;
  kind: TextKind;
  pages: TextPage[]; // in reading order
  position: number; // index of the page shown last
  marks: WordMark[]; // per Text, not per page: a word marked on p.1 is marked on p.3
  recordings: Recording[]; // phase 3, empty until then
  story?: StoryMeta;
  pdf?: PdfMeta;
  createdAt: number;
  updatedAt: number;
}
```

What each kind allows is ONE table (`TEXT_KIND_RULES` in `shared/`), read by the server to
refuse and by the client to show or hide buttons:

| kind  | add page | edit page | reorder | delete page            |
| ----- | -------- | --------- | ------- | ---------------------- |
| notes | yes      | yes       | yes     | yes (not the last one) |
| pdf   | no       | no        | no      | no                     |
| story | no       | no        | no      | no                     |

## Storage (`services/session.py`)

- `texts`: `source` becomes `kind` (`paste`/`photo` → `notes`). Startup migration with the
  usual backup (`pre-texts-v2`).
- `text_pages(id TEXT PK, textId, ord INTEGER, content, origin, createdAt)`, unique
  `(textId, ord)`. Migration gives every existing page a uuid and copies `idx` → `ord`.
  PDF pages keep `ord` = PDF page number, so the transcribe routes stay simple.
- `text_marks(textId, surface, state, updatedAt, PK (textId, surface))`, `ON DELETE CASCADE`.
- `pageCount` column goes away (it is `COUNT(*)` of pages).

## API (one route module, both servers get it via `web_app.build_app`)

| Route                                                       | Cost                         |                                                                    |
| ----------------------------------------------------------- | ---------------------------- | ------------------------------------------------------------------ |
| `POST /reader/texts/<id>/pages` JSON `{content, after?}`    | free                         | add a pasted page                                                  |
| `POST /reader/texts/<id>/pages` multipart `image`, `after?` | 1 vision call, never retried | add a photographed page                                            |
| `PATCH /reader/texts/<id>/pages/<pageId>` `{content}`       | free                         | edit a page (replaces the page-0-only `content` on the Text PATCH) |
| `PUT /reader/texts/<id>/pages/order` `{pageIds}`            | free                         | reorder; must list every page exactly once                         |
| `DELETE /reader/texts/<id>/pages/<pageId>`                  | free                         | delete; refuses the last page                                      |
| `PUT /reader/texts/<id>/marks/<surface>` `{state}`          | free                         | upgrade only (`lookedUp` → `added`)                                |

Every route answers with the whole `Text`, so the client keeps a single cached copy
(`textQueryKey(id)`) and every view reads from it. The transcribe routes take a `pageId`.
Then `export-api-contract.py`, `DOCS/api-contract.md`, `shared/DOCS/types-reference.md`.

## Client

**Reading screen.** A `notes` Text gets a page bar: Previous · "Page 2 of 3" · Next, plus a
"⋯ Pages" sheet with the page list (tap a page to go there, drag to reorder, delete) and two
buttons: **Add page from photo** and **Add page from text**.

**Adding a page.** Both go to the existing screens with a target in the URL:
`/reader/photo?into=<textId>` and `/reader/paste?into=<textId>`. With a target the Photo
screen shows one action, "Add as page N (1 AI call)", and no card options. Success opens the
Text at the new page and clears the photo, so Back goes to the Text, then the library
(`interaction-guidelines.md`: Back goes up one level). Without a target, "Read it" still makes
a new Text and also clears the photo.

**Edit** edits the page shown (`PATCH .../pages/<pageId>`), not page 0.

**Word marks.** The lookup hook calls `PUT .../marks/<surface> {lookedUp}` when a tap starts a
lookup (once per surface; free, never retried, a failure only logs). Adding a card from the
lookup panel calls it with `added`. The marks come back on the Text and update the cached
copy optimistically.

Marker order (one per token, the first that applies):

1. active (the open lookup): yellow background
2. added (this Text's mark, or a card added this session): green dotted underline
3. looked up: blue solid underline
4. new (comprehension check on): red wavy underline
5. name, known: nothing

Marks only change how a word looks. The known-share number still comes from Anki's studied
set, so a word you just added counts as new until you study it. A small legend under the
toggles explains the four colors.

## Phase 3: audio (designed now so the datatype does not change later)

```ts
interface Recording {
  id: string;
  pageId: string | null; // null = the whole Text
  kind: 'self' | 'native' | 'upload' | 'tts';
  mime: string;
  durationMs: number;
  createdAt: number;
}
```

- Files live at `<data dir>/files/<sha256>.<ext>`, next to the PDFs (`text_files.py`),
  served by `GET /reader/texts/<id>/recordings/<recId>`.
- Record (self or native) with `MediaRecorder` on the phone. Upload takes any audio file. Both
  are free, with a size cap.
- Whole-text AI speech is paid: one TTS clip per paragraph through `gateway.synthesize_speech`,
  under `work_plan`, with the count and character estimate shown first and an explicit
  confirmation (the >5-call rule). It reuses the story's per-paragraph audio
  (`useStoryAudio`) rather than a second player.
- Playback: one player bar on the reading screen. It plays the page's recording, or the
  Text's recording when the page has none.

## Order of work

1. Storage + migration + kind rules + page/mark routes, with tests (migration keeps every page
   and mark; delete refuses the last page; reorder must be a permutation; a photo add is
   exactly one call and none on a 400; marks only upgrade).
2. Client: page bar and sheet, add-page flows, edit any page, photo cleared after reading.
3. Client: word marks and legend.
4. Audio (phase 3), as its own plan update.
