# App modes: Chat, Reader, Bulk

Status: **plan, awaiting Ian** (2026-10-17). A first sketch of the Bulk home is parked on the
branch `sketch/bulk-mode` (not merged).

## Idea

**Overriding rule (Ian, 2026-10-17): uniform, consistent interaction, with no unexpected behavior.**
The standing rules are in `client/DOCS/interaction-guidelines.md`. This plan applies them to the
modes, and every change here must follow them.

Ian (2026-10-17): photo and PDF "are really two versions of automated bulk flashcard creation,
separate from the reader mode and the chat mode". The app has three peer modes:

| Mode       | What it is for                               | Cards made                          | Inputs                                                       |
| ---------- | -------------------------------------------- | ----------------------------------- | ------------------------------------------------------------ |
| **Chat**   | Look up a word or sentence you met somewhere | One at a time, you review each      | Typed or shared text                                         |
| **Reader** | Read a text and tap the words you don't know | One per tapped word                 | Paste text, photo of a page, generated story (+ library)     |
| **Bulk**   | Turn a whole source into many cards at once  | Many, picked from an extracted list | Photo (word list or textbook exercises), PDF (book chapters) |

Rule of thumb: Reader inputs produce **text to read**, and Bulk inputs produce **a list of cards**.
A photo can feed either one. In the Reader it's a page you want to read; in Bulk it's a
vocabulary list or exercise sheet you want turned into cards.

## Where things stand

- Done: the header buttons are mutually exclusive (`4f6f164`). Previously the Reader always rendered
  on top, so the camera button did nothing while the Reader was open.
- Done: the Reader home with three equal options and Back to the Reader home (merged 2026-10-17).
- Sketch (`sketch/bulk-mode`):
  - One header "Bulk" button opens a Bulk home with two tiles, Photo and PDF.
  - Back from Photo or PDF returns to the Bulk home, and Back from the Bulk home returns to Chat.
  - The tile layout is extracted into `components/ui/OptionTiles.tsx` and shared with the Reader
    home.
- Today's header: deck selector, history, camera, PDF, reader, help, settings. Chat has no button;
  it is where you land when no other mode is on.

## Proposal

1. **Header: three mode buttons, Chat, Reader and Bulk**, as one segmented control or three
   icons. Each mode is a peer, including Chat. History, help and settings stay as utility icons.
2. **Each mode has a home.** Reader home (built) and Bulk home (sketched). Chat's home is the chat.
   Inside a mode, Back goes up one level to that mode's home. Switching modes uses the header,
   not Back.
3. **Bulk home tiles.** Either:
   - (a) two tiles, Photo and PDF, with Photo keeping its internal "vocab / cloze" toggle (what
     the sketch does); or
   - (b) three tiles, "Word list photo", "Exercise photo" and "PDF", which removes the toggle so
     each tile is one flow.
4. **Remember the place per mode.** Leaving the Reader mid-story and coming back returns to the
   story. Bulk does the same for a half-finished extraction, if its state can be persisted cheaply.
   Otherwise it returns to the Bulk home.
5. **Shared pieces, no copies.**
   - `OptionTiles` for every mode home.
   - One image picker plus compression (`lib/imageCompression.ts`, already shared) for both the
     Reader photo and the Bulk photo.
   - The two OCR prompts stay separate on purpose: `photo-cloze-transcribe` keeps blanks and
     headings, `reader-transcribe` keeps running text.
6. **Help page and docs**: describe the three modes in these words.

## Cost

Navigation only: no new paid paths. Every paid call stays behind its existing button and
confirmation (photo extract, PDF scout/extract with estimates, reader transcribe, story).

## Questions for Ian

1. **Header:** a labelled segmented control (`Chat | Read | Bulk`, clearer but wider on a phone) or
   three icons?
2. **Bulk tiles:** (a) Photo + PDF, or (b) Word list photo / Exercise photo / PDF?
3. ~~Back at a mode's home~~: **answered: Chat is home.** Back at a mode's home goes to Chat.
4. **Later idea, not now:** should a PDF chapter also be a Reader source ("read this chapter")?

## Phases

1. Decide the questions above. Then merge or rework `sketch/bulk-mode` together with the header
   change. This is client-only and small.
2. Persist per-mode place (Reader already does this; Bulk if cheap).
3. Shared image picker component for the Reader photo and the Bulk photo.
4. Update the help page, `client/DOCS/file-map.md` and the docs site.

## Handoff notes (for the implementing agent)

**Start here**

- Worktrees branch from a stale `origin/main` (main is unpushed). Before anything else run
  `git reset --hard <current local main sha>` and confirm `client/src/components/reader/ReaderHome.tsx`
  exists.
- The sketch is `sketch/bulk-mode` (`aa4ef8a`, based on `4f6f164`). Read it with
  `git show aa4ef8a`. Rebase or cherry-pick it once Ian has answered the questions; don't
  rebuild it.
- Ownership: `client/` only. No server or contract change is needed.

**Where things live**

- Modes: `client/src/App.tsx` holds one `mainView` state (`'chat' | 'reader' | 'photo' | 'pdf'` on main;
  the sketch adds `'bulk'`). It is persisted under `MAIN_VIEW_STORAGE_KEY` in
  `lib/storage-keys.ts`; `readMainView()` falls back to `'chat'`. The header buttons are in the
  same file.
- Reader:
  - `components/Reader.tsx` (composer).
  - `components/reader/ReaderHome.tsx`, `PassageEditor.tsx`, `PhotoPassage.tsx`, `StoryPanel.tsx`.
  - The sub-view is `readerStore.view` (`'home' | 'paste' | 'photo' | 'story'`), persisted.
- Bulk photo: `components/photo/PhotoCapture.tsx`.
  - Internal `mode` is `'vocab' | 'cloze'`; `Step` is upload → extract → generate, or
    cloze-transcribe → cloze-review.
  - Its state is plain `useState`, not persisted.
- Bulk PDF: `components/pdf/PdfPage.tsx` with the upload, chapter, scout and extract steps. Its
  state is not persisted either.
- Shared already: `lib/imageCompression.ts` (`compressImage`), and `postForm` in `lib/api/core.ts`
  for multipart uploads.

**Traps**

- **Leaving Bulk mid-job loses paid work.** PhotoCapture and PdfPage keep their results in
  component state, so switching modes unmounts them and drops results the user already paid for.
  PhotoCapture aborts its stream through `abortRef`; check that PdfExtractStep aborts on unmount
  too, so nothing keeps spending after the user leaves. Pick one fix: confirm before leaving
  while a job is running or has unsaved results, keep the mode mounted (hidden), or persist the
  results.
- **Shared text only reaches Chat.** The `sharedText` window event (share-to-app) is heard only by
  `Chat.tsx`. If another mode is open, the share is lost. Switching to Chat when a share arrives
  is probably right; ask Ian.
- **Leftover storage keys.** `localStorage` keys `showPhoto` and `showReader` are leftovers from
  before `mainView`. Nothing reads them now, so remove the leftover values or ignore them.
- **Two OCR prompts, on purpose.** Don't merge `photo-cloze-transcribe` and `reader-transcribe`;
  see Proposal item 5.

**Constraints**

- Phone first, and no layout shift (Ian strongly dislikes it). Reserve space for status lines and
  keep tile heights fixed.
- No new paid paths. Every existing paid call stays behind its button and estimate.
- Tests: few and useful. `components/Reader.navigation.test.tsx` is the pattern; add one
  navigation test for Bulk (tile → source → Back → Bulk home; header switches modes).
- Run `npm run check` and `cd client && npx vitest run`.
- Docs in the same commit: `client/DOCS/file-map.md`, this plan's status, `PLANNING/INDEX.md`.
  Also `components/HelpPage.tsx`, which doesn't describe the modes yet.
