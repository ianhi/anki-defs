# Card Pipeline: JSON-First Card Generation

How a user's input becomes an Anki flashcard in a single LLM call.

## Two Input Modes

| Mode              | Trigger                      | Example Input                                     |
| ----------------- | ---------------------------- | ------------------------------------------------- |
| **Single word**   | No spaces, <30 chars         | `বাজার`                                           |
| **Focused words** | Sentence + highlighted words | Sentence: `ছেলেটা বাজারে যাচ্ছে`, Focus: `বাজারে` |

Sentence mode without highlights triggers **sentence translation** — the server returns
a markdown breakdown instead of card JSON. Detection happens server-side in `chat.py`
and client-side in `MessageInput.tsx`.

## Step-by-Step Flow

### 1. Input Classification (chat.ts)

The server classifies the input:

- **Single word**: no spaces, <30 chars → uses `single-word.json` prompt
- **Focused words**: `highlightedWords` array non-empty → uses `focused-words.json` prompt
- **Sentence without highlights** → sentence-translate mode (markdown breakdown, no cards)

### 2. JSON Completion (one LLM call)

The server calls `ai.getJsonCompletion(systemPrompt, userMessage)` — a single
non-streaming call. The prompt instructs the LLM to return JSON directly.

**Single word** returns one object:

```json
{
  "word": "কাঁদা",
  "definition": "to cry, to weep",
  "nativeDefinition": "চোখ থেকে জল পড়া",
  "exampleSentence": "মেয়েটা **কাঁদছে**।",
  "sentenceTranslation": "The girl is crying.",
  "spellingCorrection": null
}
```

**Focused words** returns an array:

```json
[
  {
    "word": "বাজার",
    "definition": "market, bazaar",
    "nativeDefinition": "যেখানে জিনিস কেনা-বেচা হয়",
    "exampleSentence": "ছেলেটা **বাজারে** যাচ্ছে",
    "sentenceTranslation": "The boy is going to the market.",
    ...
  }
]
```

Key details:

- Target word is bolded with `**markers**` in `exampleSentence`
- For focused words, `exampleSentence` is always the user's original sentence
- `spellingCorrection` is optional — present only when the LLM detects an obvious typo
- Ambiguous misspellings: instead of guessing, the model sets `meaningFound: false` and returns
  `spellingCandidates` (`[{word, meaning}]`, 2-3, most likely first) and `misspelledWord`. The
  server turns these into a `not_found` event carrying `spellingSuggestion`; no card is built.

### 3. JSON Parsing with Fault Tolerance

The server parses the JSON response:

1. Strip markdown code fences (` ```json ... ``` `)
2. `JSON.parse()` the result
3. On failure: single retry with healing prompt ("Fix this JSON: [raw]")
4. On second failure: send error SSE event

### 4. Card Preview Building (cardExtraction.ts)

`buildCardPreviews(cards, targetDeck, ankiResults)` checks each card's word
against Anki to set `alreadyExists`, and applies spelling corrections to the
example sentence if present.

The duplicate check (`AnkiEngine.search_word`, free) first looks for a headword equal to the
word anywhere in the language's decks. If there is none, an inflected form still counts: the note
whose headword is the word's cached lemma (`lemma_index`), or the studied stem it is an
inflectional suffix (`knownSuffixes`) away from (`বইগুলো` finds `বই`). Derived suffixes are
not used: `সতর্কতা` is a different word from `সতর্ক` and gets its own card. The preview shows the
matched note, so the user sees which headword was found. With Anki unreachable, the same
candidates are looked up in the word cache.

### 5. SSE Events

The server sends events in order: `usage`, `card_preview` (per card), `done`. A word the model
flags `meaningFound: false` (missing field = found) yields a `not_found` event instead of a card.
No `text` events — the client shows a spinner until cards arrive.

### 6. Bolding on the Anki Card

When the user clicks "Add to Anki", the server (`note_types.py`) converts `**word**` to
`<b>word</b>` for Anki HTML rendering.

Each card bolds only its own word. If two words are highlighted from the same
sentence, each card gets the full sentence with only its word bolded.

## Card Fields

| Standard Field   | Description                         | Anki Note Field (default) |
| ---------------- | ----------------------------------- | ------------------------- |
| Word             | Lemmatized dictionary form          | Bangla                    |
| Definition       | English meaning (under 10 words)    | Eng_trans                 |
| NativeDefinition | Target language definition (simple) | bangla-def                |
| Example          | Example sentence with **bold** word | example sentence          |
| Translation      | English translation of example      | sentence-trans            |

Field mapping is configurable in Settings — maps standard field names to the
user's Anki note type field names.

## Retry with Context

When the AI gets a word wrong, the user can add English context via the
"Not right? Add context..." input below the card. This sends a `userContext`
field rendered into the prompt as `(User note: ...)`. Multiple retries stack
context with `; ` separators.

## Key Files

| File                                                       | Role                                                |
| ---------------------------------------------------------- | --------------------------------------------------- |
| `python-server/anki_defs/routes/chat.py`                   | Mode detection, JSON completion, SSE orchestration  |
| `python-server/anki_defs/services/card_extraction.py`      | `build_card_previews()` — Anki dedup, card building |
| `python-server/anki_defs/services/ai.py`                   | `get_json_completion()` and the other paid calls    |
| `python-server/anki_defs/services/prompt_builder.py`       | Prompt loading, rendering, `select_prompt()`        |
| `python-server/anki_defs/services/language_resolver.py`    | Deck/code -> language definition                    |
| `python-server/anki_defs/services/providers/openrouter.py` | OpenRouter JSON completion                          |
| `client/src/components/CardPreview.tsx`                    | Card UI, add/edit, retry-with-context               |
| `client/src/lib/utils.ts`                                  | (removed; bolding is server-side, `note_types.py`)  |
| `shared/prompts/*.json`                                    | Prompt templates with `{{variable}}` substitution   |
| `shared/prompts/variables.json`                            | Universal variables (outputRules)                   |
| `shared/languages/bn-IN.json`                              | Bangla language definition (rules, examples, etc.)  |
