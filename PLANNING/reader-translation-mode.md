---
status: design
owner: coordinator
depends-on: reader-mode.md
---

# Reader Translation Mode (side-by-side natural English)

**Modes shipped (2026-10-26):** Off, Below (`inline`), Hold (`hidden`: Below, but each line is
a muted bar until pressed and held — a self-test), Side (`parallel`; on phones one side at a
time, swipe or toggle to switch, reading position kept). See
[reader-sources-and-books.md](reader-sources-and-books.md) §1.

## Goal

When reading a Bangla (or other target-language) passage in Reader, let
the user toggle a natural, idiomatic English rendering under each sentence
to support comprehension without breaking the flow of tap-to-define.

**Natural, not literal.** A learner needs the meaning of the sentence as a
fluent reader would understand it — not a word-by-word gloss (we already
have per-word lookup for that). Idioms get unpacked, pronouns get
referents, sentence structure gets re-ordered to match English fluency.

## When the user wants this (and when they don't)

**Wants it on**:

- Encountering a hard sentence — wants a quick check on what it means
- Reading literary / archaic Bangla where the per-word definitions don't
  add up to obvious meaning
- Reviewing earlier in a passage to make sure they understood it

**Wants it off** (the default):

- Active reading — translations are a crutch that defeats acquisition
- They already understand the passage and just need vocabulary lookup
- Mobile, where the extra text would crowd the screen

So **opt-in per session, not per deck**. Default off. Toggle in the
Reader header next to the deck/edit controls. State persists in the
Zustand `useReaderStore` so it survives reloads but doesn't bleed across
decks/passages permanently.

## Translation unit & context strategy

**Unit: one sentence at a time, as already split by `tokenizePassage`.**
Smaller (per-word) loses idioms; larger (paragraph) gets less accurate
and harder to align visually.

**Context window: surrounding 2 sentences on each side, plus the
sentence to translate.** Pronouns, references, and topic-tracking all
need this; pure per-sentence translations drift in long passages.
Window of 5 sentences keeps prompt cost reasonable (~500–1500 tokens).

For passages longer than ~10 sentences, batch in groups: translate
sentences 1–5 with context 0–6, then 6–10 with context 4–11, etc.
Overlap-context-window approach. Each batch is one API call.

## Prompt design

Single prompt template `shared/prompts/translate-passage.json`:

```text
You are translating {{targetLanguage}} text to natural, idiomatic English
for an intermediate language learner.

Priorities (in order):
1. NATURAL English — fluent, idiomatic, the way a native speaker would
   express the same idea. NOT a word-for-word gloss.
2. Preserve meaning, register, and tone. Match formal/casual register.
3. Resolve pronouns and references using the surrounding context.
4. Unpack idioms into their English equivalent (or closest natural
   phrasing). Do not translate idioms literally.
5. If a sentence is a question, render it as a question. If exclamatory,
   keep the exclamation.

Do NOT add commentary, footnotes, parenthetical explanations, or
"literally:" annotations. Output only the translation.

Full passage for context (do NOT translate this, just use it):
{{passage}}

Translate the following sentences. Output JSON:
{ "translations": ["...", "...", ...] }
where each entry is the natural English for the corresponding numbered
sentence below, in order. The array length MUST match the number of
sentences.

Sentences:
{{numberedSentences}}
```

**Why JSON output**: trivial to align back to sentence indices in the
client. No streaming necessary — translations are short.

**Why "intermediate learner"**: tells the model to assume the user knows
basic vocab and idiom, so the translation doesn't get childish.

## API surface

New endpoint: `POST /api/translate/passage`

Request:

```ts
{
  sentences: string[];    // sentences in order
  language: string;       // BCP-47 of the source (e.g. "bn-IN")
  contextWindow?: number; // default 2 (sentences either side)
}
```

Response:

```ts
{
  translations: string[];   // one per sentence, same order
  usage?: TokenUsage;       // for the token-display
}
```

Or stream sentence-by-sentence (SSE) if we want progressive fill-in:

```
event: translation
data: { "index": 0, "text": "..." }
```

**Recommendation: not streamed for v1.** Translation is fast enough that
one batched JSON response keeps the UI simpler and saves tokens (one
system prompt vs N).

## UI

**Layout**: under each Bangla sentence, render the English translation
in a smaller font, muted color, italic. Above-below per sentence works
on both desktop and mobile without layout shifts; no need for columns.

```
চর্যাপদ বাংলা ভাষার প্রাচীনতম কাব্য তথা সাহিত্য নিদর্শন।
The Charyapada is the earliest known example of Bangla poetry and
literature.

নব্য ভারতীয় আর্যভাষারও প্রাচীনতম রচনা এটি।
It is also the oldest text in the New Indo-Aryan languages.
```

Tap-to-define still works on the Bangla sentence. The English line is
non-interactive (plain text, selectable for the user to copy).

**Toggle**: small "EN" pill button in the Reader header, next to "Edit
passage". Active state filled; inactive state outlined.

**Loading state**: when toggled on, show a spinner _under each sentence_
(per-sentence, not blocking) until the batch resolves. If the batch
fails, show a single retry banner at the top — don't poison individual
sentences with error states.

**Caching**: translations are cached client-side keyed by
`(passage hash, language, sentenceIndex)`. localStorage via the existing
Zustand `persist` middleware. Free re-toggles, free revisits.

## Cost & latency

With a 10-sentence passage and Gemini Flash:

- One batched call, ~1500 input tokens (passage + numbered sentences),
  ~500 output tokens (translations) = ~$0.001/passage.
- Latency ~1–2 seconds for the batch.

User-perceived UX: toggle on → 1 second wait → English appears under
every sentence at once. Or stream sentence-by-sentence for the
illusion of progress (not implementing in v1).

For very long passages (>30 sentences), batch in chunks of 10 with
overlapping context. Show progressive fill-in.

## Phases

### v1 — basic translation toggle (this plan)

- Backend: `/api/translate/passage` (batch JSON, not streamed)
- Prompt template in `shared/prompts/translate-passage.json`
- Client: toggle button, render English under each sentence
- Cache in `useReaderStore` (extend Zustand persist schema)
- No streaming, no per-sentence retry

### v2 — quality refinements

- Pluralize prompt templates per language (Bangla has different idiom
  norms than Spanish)
- "Show literal too?" sub-toggle for the rare case a learner wants a
  word-by-word comparison
- Streaming SSE for long passages

### v3 — bidirectional

- Toggle direction: English-to-target translation mode for output
  practice
- Out of scope for this plan

## Open questions

- **Translation regeneration**: if the user finds a translation
  unnatural, do we let them request a re-translation of that sentence
  with more context? (Probably yes in v2 — "Re-translate with more
  context" button per sentence.)
- **Save to Anki?**: should a tapped word + the natural translation of
  its containing sentence flow into the card's "Example sentence" field?
  Maybe in v2 — would need careful UX so users opt in.
- **Prompt-cache reuse**: the system prompt is stable per language, so
  enabling Gemini's context cache or Anthropic's prompt cache would
  drop per-request cost meaningfully if we go that route.

## Out of scope (v1)

- Streaming per-sentence translation
- Literal-translation mode
- Per-sentence retry
- Translation history (just the current passage cache)
- Save translated sentence into Anki card field

## Files to touch (v1)

- `python-server/anki_defs/services/routes/translate.py` (new)
- `python-server/anki_defs/services/ai.py` — add `translate_passage`
- `shared/prompts/translate-passage.json` (new)
- `shared/types.ts` — `TranslationsResponse`, `TranslatePassageRequest`
- `client/src/lib/api.ts` — `translateApi.passage(...)`
- `client/src/components/Reader.tsx` — toggle button, render under each
  sentence, cache in store
