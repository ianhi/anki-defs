# App modes: Chat, Reader, Bulk

Status: **plan, awaiting Ian** (2026-10-17). A first sketch of the Bulk home is parked on the
branch `sketch/bulk-mode` (not merged).

## Idea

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
3. **Back at a mode's home:** should it do nothing (modes are peers, switch with the header) or
   go to Chat as it does now?
4. **Later idea, not now:** should a PDF chapter also be a Reader source ("read this chapter")?

## Phases

1. Decide the questions above. Then merge or rework `sketch/bulk-mode` together with the header
   change. This is client-only and small.
2. Persist per-mode place (Reader already does this; Bulk if cheap).
3. Shared image picker component for the Reader photo and the Bulk photo.
4. Update the help page, `client/DOCS/file-map.md` and the docs site.
