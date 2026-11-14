# Graded reader: generated stories from known vocabulary

**Status:** decided 2026-10-17 (Ian answered the open questions; see "Decisions"). Phase 1:
**backend done** on both backends (see "Phase 1 backend status"); client in progress. Contract: `shared/types.ts` (`StoryRequest`, `Text` (story fields in `Text.story`),
`storyTargetKnownPct`) and `shared/events.ts` (`StoryStreamEvent`).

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
  - python-server only at 2026-10-15; the add-on now has its own `WordCache` (Phase 1).
- **"Known" is crude:** every note in the deck counts (`word_cache.WordCache._do_refresh_locked`);
  no interval or suspended filter.
- **Lemma index** (`services/lemma_index.py`): confirm gate above 5 calls, `work_plan`.
- **TTS:** `/api/tts/speak` caps text at 500 characters, so a story needs per-paragraph audio.

## Decisions (2026-10-17)

From Ian's answers (kept verbatim at the bottom):

1. **Known = anything that has left the new queue.** Anki search `deck:"X" -is:new`: learning,
   relearning, review and lapsed cards all count ("those are all fine to reinforce"). No interval
   tiers. Suspended cards that were studied count too (they were learned once); revisit if
   stories feel off.
2. **Implement once, both backends from day one.** Routes, prompts and storage are shared;
   only the Anki engine differs. Each engine gets one small `AnkiBackend.known_words(deck)`
   method built on a shared headword heuristic (extracted from `word_cache`). The add-on gets
   its own `WordCache` (the class takes an injected fetcher), so the comprehensibility check —
   and therefore the story's coverage readout — works in the add-on too (no more 501).
3. **Comprehension target as a percent, user-configurable.** Setting `storyTargetKnownPct`
   (default 90, range 70–98), shown as chips in the story panel (85 / 90 / 95) and in
   Settings. The prompt asks for at least that share of running words from the known list.
4. **Off-level story: one-tap regenerate.** No automatic retry.
5. **Library + on-demand audio.** Every generated story is saved (SQLite via the shared
   `session.py`, so both backends). Audio is per paragraph on demand through the existing
   cached `/api/tts/speak`; "Play all" plays paragraphs in sequence, asking first when more
   than `CONFIRM_ABOVE_CALLS` paragraphs would be synthesized.

## Phase 1 (both backends)

- **Server** (`services/routes/story.py`, shared):
  - `POST /api/reader/story` (SSE via `sse_stream`, passes `cancel`): validate (400) → known
    words via `anki.known_words(deck)` (free) → sample 300–600 headwords (recently reviewed
    first via `rated:7`, then random) → one `ai.get_json_completion` call (heal ≤ 1) →
    validate/split paragraphs to fit the TTS per-clip cap → save → `story` event.
  - The story is saved as a Text (`source: 'story'`, one page; library routes are `/api/reader/texts*`, see
    `PLANNING/app-modes.md` "One data type: Text").
  - Prompt `shared/prompts/graded-story.json`, builder in `prompt_builder.py`, call in `ai.py`.
  - Input caps in `routes/_limits.py` (topic, targetWords).
- **Client** (`components/reader/`):
  - `StoryPanel` in the Reader's empty state (fixed height): a line naming the
    source deck (top level of `defaultDeck`, all subdecks) and where new cards go, length chips, comprehension
    chips, optional topic and must-use words, one button with "1 AI call".
  - Result → `setPassage` with comprehensibility on; shows "N% known, M new words".
  - "Try again" (one tap, one call). Library list (open / delete). Per-paragraph speaker
    buttons and "Play all".
- **Cost:** 1 generation (+ ≤ 1 heal) per tap; comprehensibility adds 0–1 lemmatize calls;
  audio only on tap. Button-only, never an effect. Never catch `AICircuitTripped`.

### Phase 1 backend status (2026-10-17)

Shipped in `python-server/` and `anki-addon/`: `AnkiBackend.known_words` in both engines on the shared
`services/headwords.py` heuristic; the add-on's own `WordCache` (comprehensibility no longer 501);
`services/routes/story.py` + `services/graded_story.py` (sampling, output validation, TTS-fit splitting);
`shared/prompts/graded-story.json`; the `stories` table in `session.py`; `storyTargetKnownPct` clamped
70-98 on save. Wire details: `DOCS/api-contract.md` ("Reader Routes").

Still unverified with real systems: the add-on's `known_words` / `fetch_deck_notes` against a real
collection (tests use a fake `col`; the SQL read uses `notes.id/mid/flds`), and how well a real model
obeys the known-percentage target per language (no server-side coverage check; the client's
comprehensibility readout is the check). Known gap: cards created through the add-on do not update its
word cache until the next refresh (python-server's `create_card` calls `word_cache.add_word`).

## First real use (2026-10-17)

- **Deck scope fixed:** the panel had a deck picker, so a story could draw only on the immersion
  subdeck. Known words now come from every deck mapped to the language (`PLANNING/card-decks.md`);
  cards added while reading go to the language's Reader deck.
- **তার defined as সে:** the Bangla lemmatization rule "strip genitive -র" turned the pronoun's case
  form into another pronoun. `bn-IN.json` now keeps pronoun case forms as their own headwords
  (both the card rule and the lemmatizer rule). Lemma-cache rows already written as তার→সে stay
  cached until that deck's cache is rebuilt.
- **Done, words known only from sentences:** তার is in 86 studied notes but only inside sentences.
  `headwords.sentence_forms` now counts surface forms found in 2 or more distinct studied notes (all fields,
  HTML/sound/cloze stripped, Unicode-category tokenizer so Bangla vowel signs and virama stay in the word;
  all-ASCII tokens skipped for non-Latin decks). `WordCache` unions them in (so the comprehensibility check
  skips the paid lemmatize call for them) and the story prompt lists them (superseded 2026-10-17: the prompt now carries every studied form, see "Known/new is decided by code").
  Both engines use `headwords.known_vocabulary`. Not verified against a real collection.
- **Done (level), was: level felt low:** `StoryRequest.level` / `storyLevel` setting (A1-C2, default A2) with a
  per-level grammar descriptor in `graded-story.json`; the prompt says the level governs grammar and
  `targetKnownPct` only the unknown-word share, and never to write below the level. Saved on `Story` (old rows
  migrate to A2). Original notes: the only knob today is the known-% chips. Options: the root-deck fix
  above (a larger sample), a lower %, a prompt rule against writing "beneath" the sample, and
  a level/style input.

## Known/new is decided by code (2026-10-17, Ian)

**Problem, verified 2026-10-17 at `73961f9` on Ian's collection** (story "A Day at the Zoo"):

- The story's `newWords` list is the model's own claim, shown unchecked. The model sees only a
  random 450 of ~2,650 studied headwords (`graded_story.SAMPLE_SIZE`). So of 16 "new" words, at
  least 7 are studied headwords (খুশি, বাদাম, ডাল, মিষ্টি, ফল, ঘাস, খাঁচা).
- The highlights (comprehensibility) treat **every note in the deck** as known, new cards
  included (`WordCache` uses `deck_scope`, the duplicate-detection set). So ভিড়, added today with
  0 reviews, was not highlighted.
- `sentence_forms` reads **every field**, definitions included, so ভিড় also counted as known
  from appearing in the Bangla definitions of ঝাঁক and জনতা.
- সতর্ক was highlighted, and that was technically right: the deck has সতর্কতা (well studied), not
  সতর্ক.
- Passage lemmas are **not persisted**. Only the deck-side index writes `lemma_cache`
  (`lemma_index.py`), and the comprehensibility route and `/api/chat` lemmatize re-pay for the
  same surfaces every time.
- The header shows two lists that can disagree: the model's `newWords` and the count
  computed from `unknownSurfaces`.

**Rule: the model writes text; code decides facts.** The model does only what code can't:
write the story, write glosses, and map an inflected surface to its dictionary form. Each
surface is mapped once, then cached for good.

**Decisions (Ian, 2026-10-17):**

1. **Known = studied.** A headword counts only if its note has a card that has left the new
   queue (`known_query`, `-is:new`). Cards that were never studied are unknown, with no
   separate style. Duplicate detection keeps the whole-deck set; the two sets are separate.
2. **Sentence forms come from studied notes only, and not from definition fields.** The
   headword and example/sentence fields count; definition fields (any language) don't.
3. **One source of truth.** The server tokenizes the story (or passage) and checks each token:
   - in the studied set → known;
   - else a deterministic suffix match (item 4) → known;
   - else the cached dictionary form (item 5) → check again;
   - else unknown.

   - a name (flagged by the lemmatizer, or marked "Name" by the learner) → neither known nor
     new: no underline, no chip, left out of "N% known", never sent to the AI.

   The new-word chips, highlights, "N% known" and the header count all come from this one
   result. Model `newWords` only supplies glosses for words code already marked new; a code-new
   word with no gloss is still listed.

4. **A simple suffix counts as known.** (Refined 2026-10-17 after auditing Ian's deck: inflectional
   suffixes go forward only, `knownSuffixes`: studied word + suffix, বাদামগুলো, ডালে. The
   reverse, a studied word that is the passage word plus a suffix, is limited to the derivational
   `derivedSuffixes`, Bangla `তা` only: সতর্কতা → সতর্ক. Reversing `র` or `ে` made stems like অজগ from
   অজগর, and a cut may never leave a stem ending in a virama or containing a space.) The suffix list is fixed per language and lives in the language
   file (`shared/languages/*.json`, a new field). It is free and deterministic, and matches only
   against the studied set. Anything further away (other derivations, compounds) stays
   unknown, and tapping it may show "related: X is in your deck" when a studied word shares the
   stem (free).
5. **Lemma cache by language, persisted** (SQLite, survives restarts). Keyed by
   `(language, surface)`, not by deck. Written by every paid lemmatize call (comprehensibility
   and `/api/chat` lemmatize), read before any AI call. A surface is paid for at most once.
   The breaker and gateway rules stay as they are.
6. **Story prompt: full studied list, sorted, before the variable request fields**, so the
   prompt is deterministic and Gemini's implicit prefix cache (via OpenRouter: automatic,
   ≥1024 tokens, 0.25× on cached input, ~3–5 min) can hit on "Try again". Ian's concern: a long
   list may lower story quality. **Measure, don't assume:** run 3 stories with the old sample and
   3 with the full list (same settings), compare the code-computed % known, and let Ian read
   them. Estimated cost ~$0.03–0.05; record the actual spend.

### Names are neither known nor new (2026-11-14, Ian: "phatik-da should not be red")

The `lemmatize-batch` reply also lists the surfaces that are proper names (`"names": [...]`), at no extra
call. They are stored per language in `language_names` next to the lemma cache and treated like the
learner's "Name" marks (Reader word panel, `PUT /api/reader/names`, free): `known_check.classify` sets them
aside before the lemma lookup. Surfaces already in the lemma cache were lemmatized before names existed, so
they are not flagged until marked by hand. Undoing a mark puts the surface back as new in the cached check
(a re-check resolves it by its lemma).

### Implementation status (2026-10-17, branch `worktree-agent-a55e8c4e703a6b4d2`)

Built and tested with fakes; **no paid call was made**. Checked free against Ian's real `Bangla` deck and the
saved "A Day at the Zoo" story (see the table below). Not measured: story quality with the full list.

| #   | Decision                | Status | Notes                                                                                                                                                                                                                                                                                                                                                                                   |
| --- | ----------------------- | ------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1   | Known = studied         | Done   | `WordCache.studied_words` (new, separate from `cached_words`, which keeps the whole deck for duplicate detection). Fed by each engine's `known_words` (`-is:new`).                                                                                                                                                                                                                      |
| 2   | No definition fields    | Done   | `headwords.is_definition_field` (field-name substrings: def, eng, trans, explan, disambig, note, analysis, distractor, meaning, gloss, back). Applies to every `sentence_forms` use, so the whole-deck duplicate set also stops counting words that only occur in definitions.                                                                                                          |
| 3   | One source of truth     | Done   | `known_check` is the only place that decides. Comprehensibility returns `unknownSurfaces` (highlights) and `newWords` (count + chips); the story route stores a free code-decided `newWords` at generation. The model's list is gloss-only. `StoryReading` reads `result.newWords`, falling back to the saved list until the check lands.                                               |
| 4   | Suffix match            | Done   | `knownSuffixes` (15 inflectional, forward only) and `derivedSuffixes` (`তা`, both directions) in `bn-IN.json`; `[]` for es-MX, ta-IN, kmr. Stem >= 2 grapheme clusters, no space, not ending in a virama; studied set only; NFC. Audit on Ian's deck: 7 stem-direction entries. **Partial:** the tap-time "related: X is in your deck" hint was optional ("may show") and is not built. |
| 5   | Lemma cache by language | Done   | New table `language_lemmas(language, surface, lemma)`; replaces the per-deck `lemma_cache` table and the in-memory per-deck index (one cache, not two). The deck-index build (opt-in) now fills the same table. `lemma_index.lemmatize` is the only paid path for passages and `/api/chat/lemmatize-batch`. The old table is converted once and dropped.                                |
| 6   | Full list, sorted       | Done   | `graded_story.prompt_words` (all headwords + forms, NFC, sorted, cap `MAX_PROMPT_WORDS` = 4000). The system prompt no longer varies with the level; the level descriptor moved after the list. `sample_known_words` deleted. **The 3-vs-3 comparison is still to do (Ian).**                                                                                                            |

Behavior to know about:

- A story token with no cached dictionary form counts as new in the story's saved list (a lemmatize would be paid).
  The Reader's comprehensibility check, which Ian already triggers, resolves it with the existing single call.
- A form that is a deck word but was never studied is new **without** an AI call, so a passage that made zero
  AI calls before still makes zero.
- Suffix matching can over-match short stems (for example `লাগতে` from the studied `লাগত`). The 2-grapheme
  stem rule and studied-only matching keep it rare; the check on Ian's deck lists every such match.

## Photo to Reader text (2026-10-17)

A photo is saved as a Text by `POST /api/reader/texts` (both backends, `routes/texts.py`): one vision call turns a page photo into
plain text for the Reader. Upload validation is the shared `routes/_helpers.read_image_upload`, also used by
the photo routes. Prompt `shared/prompts/reader-transcribe.json`.

## Later phases

- Series with recurring characters; due / leech cards as target words; optional bounded
  auto-regeneration under a `work_plan`.

## Original proposal (2026-10-15, superseded where it conflicts with Decisions)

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

## Ian's answers (2026-10-17)

1. What counts as known: mature only (≥21d), or young/learning too?

- Anything that has ever gone throguh the learning steps, even if recently forgotten or being learned today. those are all fine re-informce

2. MVP python-server only, or must the add-on work from day one?

- I thought that these were consolidated into one codebase? MVP is fine for dev, but ideally we'd only ever have to implement once

3. New-word budget: a percent, or an exact count (perhaps drawn from your new/unseen cards)?

- I think percent aiming for like 90%+ comprehension. user configruable if possible

4. Off-level story: a one-tap regenerate (recommended), or one automatic retry?

- one tap

5. Save a library of stories, or one current story? Audio on demand per paragraph, or
   generated up front?
   - Audio is on demand, can possibly be on demand for htre whole story. And yes builds up a library
