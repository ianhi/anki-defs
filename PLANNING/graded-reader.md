# Graded reader: generated stories from known vocabulary

**Status:** proposed 2026-10-15 (design only; open questions for Ian at the bottom).

## Idea

Generate short stories in the deck's language, written mostly from the user's known
vocabulary with a small number of new words. Read them in the existing Reader, where tapping
a word already defines it and offers a card.

## What already exists (verified 2026-10-15 at d316600)

- **Reader** (`client/src/components/Reader.tsx`):
  - `setPassage()` replaces the text.
  - Tapping a word defines it in a `CardPreview` with Add to Anki.
  - Unknown words are underlined from the comprehensibility check. Its auto-run effect has
    an attempt-key brake.
  - Translation add-on.
  - No audio yet.
- **Comprehensibility** (`POST /api/anki/comprehensibility`, `routes/anki.py`):
  - Pre-filters forms against the deck word cache.
  - Lemmatizes only the misses (`ai.lemmatize_batch`, passes `cancel`).
  - Returns `{total, knownCount, unknownSurfaces, lemmas}`.
  - python-server only: the add-on answers 501 (no word cache).
- **"Known" is crude:** every note in the deck counts (`word_cache.WordCache._do_refresh_locked`);
  no interval or suspended filter.
- **Lemma index** (`services/lemma_index.py`): confirm gate above 5 calls, `work_plan`.
- **TTS:** `/api/tts/speak` caps text at 500 characters, so a story needs per-paragraph audio.

## Proposed design

- **UI.** A "Write me a story" panel in the Reader's empty state, in a new `StoryPanel.tsx`.
  Fixed height, so there is no layout shift. Inputs:
  - deck (defaults to `defaultDeck`; language from the deck)
  - length chips: ~80 / 150 / 300 words
  - optional topic
  - new-word budget chips: 3 / 5 / 10 %
  - optional must-use words

  One button with an inline "1 AI call" note. The result goes into the Reader via
  `setPassage`, with comprehensibility on.

- **Known vocabulary.** Tiers via Anki search:
  - mature: `prop:ivl>=21 -is:suspended`
  - learning
  - new: candidates for target words, not known

  Needs a new `AnkiBackend` known-words method in both engines. Extract the headword-field
  heuristic from `_do_refresh_locked` first.

- **Prompt budget.** Send about 300–600 words (~2–4k tokens), in this priority:
  1. recently reviewed / lapsed
  2. a random mature sample
  3. top-up from the rest of the mature set
- **Prompt.** `shared/prompts/graded-story.json`, built by `ai.get_graded_story_prompt()`.
  Output JSON: `{title, paragraphs[], newWords[{word, gloss}], titleTranslation}`.
  Paragraphs keep each one under the TTS cap.
- **Verification.** No auto-regeneration. The client runs the existing comprehensibility
  check on the story: 0–1 extra lemmatize calls. Show "92% known, 9 new words". A
  user-tapped "Try again" makes one new call.
- **Cost.** 1 generation + 0–1 lemmatize per story.
  - Goes through `ai.get_json_completion` → `gateway.call`, passing `cancel`.
  - Never catch `AICircuitTripped`.
  - Button-only, never an effect.
- **API.**
  - `POST /api/reader/story` (SSE via `sse_stream`) in a new `services/routes/story.py`.
  - Request: `{deck, lengthWords, newWordBudgetPct, topic?, targetWords?}`, validated
    (400) before any AI call.
  - New `story` event in `shared/events.ts`.
  - Regenerate `shared/api-routes.json`.

## Phases

1. **MVP (python-server):** route, prompt, panel, coverage via the existing comprehensibility
   check. The add-on returns 501.
2. Interval-tiered known vocabulary on both backends (which also unblocks add-on
   comprehensibility), per-paragraph audio, a saved stories library (SQLite).
3. Series with recurring characters, due / leech cards as target words, an optional bounded
   auto-regeneration under `work_plan`.

## Risks

- Add-on parity.
- No Python tokenizer for bn/ta/kmr (avoided by client-side checking).
- Model vocabulary control is soft. Coverage may vary by language (untested).
- Lemma vs inflection undercount.
- AnkiConnect `cardsInfo` fields unverified.

## Open questions for Ian

1. What counts as known: mature only (≥21d), or young/learning too?
2. MVP python-server only, or must the add-on work from day one?
3. New-word budget: a percent, or an exact count (perhaps drawn from your new/unseen cards)?
4. Off-level story: a one-tap regenerate (recommended), or one automatic retry?
5. Save a library of stories, or one current story? Audio on demand per paragraph, or
   generated up front?
