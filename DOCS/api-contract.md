# API Contract Reference

Source of truth: `shared/types.ts` (types), `shared/api-routes.json` (route list)

## Enforcement

`shared/api-routes.json` is **generated** from the real Bottle app, never hand-edited for
routes. `scripts/export-api-contract.py` registers every shared route module on a stub Anki
backend and walks `app.routes` (no server, no sockets, no settings read), keeping the
hand-written descriptions and groups already in the file (merged on method + path).

```bash
uv run --project python-server python scripts/export-api-contract.py          # regenerate
uv run --project python-server python scripts/export-api-contract.py --check  # exit 1 on drift
```

`--check` runs in `npm run check:py`, in CI, and as a pytest
(`tests/test_routes/test_api_contract.py`). Both servers serve the same app (`services/web_app.build_app`: guard, CORS,
errors, every route module, the SPA), so every route exists in both, including
`POST /api/anki/comprehensibility`: both backends run `anki_engine.AnkiEngine` and pass `anki.register(app, engine, engine.word_cache)`
(the engine's `word_cache.WordCache`, over AnkiConnect or `mw.col`). Passing none would make that route
answer 501. In both, the status poll does the free word-cache refresh and only the comprehensibility
route may start the paid lemma-index build, which keeps all its gates. The duplicate check
(`alreadyExists`) searches the top-level deck of every deck mapped to the target deck's language
(`language_resolver.language_root_decks`), in the `Word`, `Front` and `<root deck name>` fields
(`headwords.word_search_query`).
A missing note is `404 {"error":"Note not found"}` on both backends.

### Android (`platform: "android"`)

The Android app (`android/`) is a second implementation of this contract in Kotlin, serving the
same client on `127.0.0.1:28737` inside a WebView. Its route list is checked against
`shared/api-routes.json` by `RouteParityTest`; routes not yet ported are listed in
`android/route-status.json` (`pending`), and `/api/auth/token` (GET and POST) is `excluded`: the
app owns its token. **Guard mode:** loopback is not trusted on a phone (every app can reach
`127.0.0.1`), so every `/api/*` request needs the token, as the `anki_defs_token` cookie the
WebView host sets or `Authorization: Bearer`; Host and Origin must be loopback names. Request and
response shapes are the same as on the desktop.

## Endpoints

### Health Check

| Method | Endpoint              | Description                                                                                                                                                                                                                                  |
| ------ | --------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| GET    | `/api/health`         | Returns `{ status: 'ok' }`                                                                                                                                                                                                                   |
| GET    | `/api/platform`       | `PlatformResponse`: `{ platform: 'web' \| 'anki-addon' \| 'android' }`; the client branches on it (Android: no token section, AnkiDroid hints)                                                                                               |
| GET    | `/api/models/prices`  | `ModelPricesResponse`: `{ prices: {id: {input, output}}, updatedAt }`, USD per million tokens for the registry and the chosen models. OpenRouter's current list price (the server refetches it when an hour old; free), else the registry's. |
| GET    | `/api/anki/languages` | Returns `{ languages: [...] }` — available language definitions                                                                                                                                                                              |

### Anki Routes (`/api/anki`)

| Method | Endpoint               | Description                                                                                                     |
| ------ | ---------------------- | --------------------------------------------------------------------------------------------------------------- |
| GET    | `/decks`               | List all deck names                                                                                             |
| GET    | `/models`              | List all note types                                                                                             |
| GET    | `/models/:name/fields` | Get fields for a note type                                                                                      |
| POST   | `/search`              | Search notes by query                                                                                           |
| POST   | `/notes`               | Create a new note/card                                                                                          |
| GET    | `/notes/:id`           | Get note details                                                                                                |
| POST   | `/sync`                | Trigger Anki sync                                                                                               |
| GET    | `/status`              | Check AnkiConnect connection (polled every 10 s; refreshes the word cache for free, **never** makes an AI call) |
| GET    | `/languages`           | List available languages                                                                                        |

`POST /api/anki/notes` takes a **domain payload**, not a pre-built field map.
The server resolves the deck's language, ensures the matching auto-created
note type exists in Anki (creating it on first use via AnkiConnect's
`createModel`), and builds the field map from `shared/data/note-types.json`:

```json
{
  "deck": "Bangla",
  "cardType": "vocab", // "vocab" | "cloze" | "mcCloze"
  "word": "বাজার",
  "definition": "market",
  "nativeDefinition": "বাজার হলো...",
  "example": "আমি বাজারে যাচ্ছি",
  "translation": "I am going to the market",
  "vocabTemplates": {
    // optional; overrides settings default
    "recognition": true,
    "production": false,
    "listening": true
  },
  "tags": ["auto-generated"]
}
```

Response: `{ "noteId": 12345, "modelName": "anki-defs-bn-IN" }`.

**Cloze cards (`cloze`, `mcCloze`).** The server builds the blanks
(`note_types.cloze_text`); the client never sends a field map:

- an `example` whose target word is marked `**like this**` becomes
  `{{c1::...}}` (one blank per marked span for `cloze`; all in `c1` for
  `mcCloze`, which must stay one card);
- ready-made `{{cN::answer::hint}}` markup in `example` or `word` is kept as
  is (photo cloze sends the markup as `word` and the plain sentence as
  `example`);
- a sentence with nothing marked is refused with 400, before any AI call.

**`mcCloze` makes one paid AI call** (through the gateway, purpose
`distractors`) to get three wrong options in the deck's language before the
note is created; it requires `word`, `definition` and `example`. Errors:
502 `{ error }` when the model's reply has fewer than three usable options or
the provider fails (no note is created), 429 `{ error, notice }` on a breaker
trip.

Model names follow the pattern `${noteTypePrefix}-${languageCode}` for vocab,
with `-cloze` / `-mc-cloze` suffixes for the cloze variants — e.g.
`anki-defs-bn-IN`, `anki-defs-es-MX-cloze`. `{{LOCALE}}` in the template
strings is replaced with the Anki-style underscore form (`bn_IN`, `es_MX`)
taken from `tts.resolve_locale(settings, code)` (the language entry's `ttsLocale`, else the
language file's, else the code).

Note creation uses `allowDuplicate: true` so users can add multiple cards for
the same word with different definitions.

**Names** (`PUT /api/reader/names`, free, no AI): body `SetNameRequest {deck, surface, isName}`; sets or clears one
surface in the per-language name list (`language_names`, keyed by the deck's language and `normalize_word`).
Returns `SetNameResponse {surface, isName}`. 400 for a missing deck or surface, a non-boolean `isName`, or an
over-long value.

**Known/new is decided by code** (`POST /api/anki/comprehensibility`, SSE; `known_check.py`). Request
`ComprehensibilityRequest`: `forms: [{surface, sentence?}]`, `deck?`, `confirmIndexBuild?`, `retryIndexBuild?`,
`glosses?: [{word, gloss}]` (a story's glosses; they only fill the `gloss` of the reply's `newWords`). A form is
**known** when, in order: (1) it is in the _studied_ set -- headwords of notes with a card out of the new queue
(`-is:new`) plus sentence forms found in 2+ of those notes, **definition and translation fields excluded**
(`headwords.is_definition_field`), plus the cached dictionary forms of the studied headwords; (2) it is a studied
word plus an inflectional suffix (`knownSuffixes`, forward only), or a studied word plus a derivational suffix in
either direction (`derivedSuffixes`, Bangla `তা`: সতর্ক / সতর্কতা). The stem must have at least 2 grapheme
clusters, no space, and not end in a virama (a derived-suffix stem must also end in a letter); matched against the
studied set only; (3) its dictionary form is cached in the
language lemma cache and passes 1 or 2. A **name** is neither known nor new: a surface the lemmatizer flagged as a
proper name (the same `lemmatize-batch` call returns `{"lemmas": {...}, "names": [...]}`) or one the learner marked
(`PUT /api/reader/names`) is set aside before any lemma lookup, so it is never highlighted, never sent to the AI and
left out of `total` / `knownCount`; it is listed in `nameSurfaces`. A form that is in the whole-deck set (duplicate detection) but not studied
is new, with no AI call. Everything else is lemmatized in one call and written to the cache. All comparisons are
Unicode NFC. Events: `cache_check` (`cacheKnown` = forms resolved without AI, `needingAi`), then `done` with
`{ total, knownCount, unknownSurfaces[] (highlights), nameSurfaces[], newWords: [{word, gloss}] (one per dictionary form, passage
order; the header count and chips), lemmas, usage? }`. A passage whose forms are all cached or studied makes zero
AI calls.

### Chat Routes (`/api/chat`)

| Method | Endpoint       | Description                            |
| ------ | -------------- | -------------------------------------- |
| POST   | `/stream`      | SSE endpoint for AI card generation    |
| POST   | `/distractors` | MC cloze distractors (optional `deck`) |
| POST   | `/relemmatize` | Re-check the dictionary form of a word |
| POST   | `/shorten`     | Re-make a card's shortened sentence    |

**`POST /api/chat/shorten`** (`ShortenSentenceRequest` → `ShortenSentenceResponse`): body
`{sentence, word, previous?, note?, deck?}`; `sentence` is the full original (word bolded),
`previous` the shortening being replaced (the answer differs from it), `note` the user's hint.
One paid call per tap (prompt `shorten-sentence.json`, rules shared with `focused-words` through
`variables.json` `shortenRules`), never retried or healed. Returns
`{shortenedSentence, shortenedTranslation, usage}`; an answer that lost the bold word or is not
shorter is `422 {error, usage}`. The client refetches usage totals after every call.

**Language lemma cache** (`lemma_index.py`, SQLite table `language_lemmas(language, surface, lemma)` in
`session.db`, keyed by `(language code, NFC surface)`, not by deck). Every paid lemmatize call
(`lemma_index.lemmatize` for the comprehensibility route; the opt-in deck index build) writes
it and every path reads it first, so a surface is paid for once per language. The old per-deck `lemma_cache` table
is converted to it once on first use and dropped.

### Settings Routes (`/api/settings`)

| Method | Endpoint | Description                            |
| ------ | -------- | -------------------------------------- |
| GET    | `/`      | Get current settings (API keys masked) |
| PUT    | `/`      | Update settings                        |

GET response includes `_keyringAvailable` (bool) and `_insecureStorageConsent` (bool).
PUT with secrets when keyring unavailable returns 409 until user consents.

The server's bearer token (`apiToken`) is never returned in GET and is ignored
if sent in PUT: it is server-owned and generated at startup. It is absent from
the `Settings` type the browser receives.

### Auth Routes (`/api/auth`)

| Method | Endpoint | Description                                                         |
| ------ | -------- | ------------------------------------------------------------------- |
| GET    | `/token` | `{ token }` -- the API bearer token                                 |
| POST   | `/token` | Body `{ token }` sets a custom token, `{ rotate: true }` rotates it |

Loopback only: the effective peer (TCP peer, or the right-most `X-Forwarded-For` entry when
the TCP peer is a loopback proxy such as the Vite dev server) must be loopback. Tailscale and
remote peers get 403 even with a valid token. A custom token must be 16-256 printable ASCII
characters without whitespace (400 otherwise). Response type: `ApiTokenResponse`.

### TTS Routes (`/api/tts`)

| Method | Endpoint     | Description                                                                  |
| ------ | ------------ | ---------------------------------------------------------------------------- |
| GET    | `/check`     | Probe a TTS provider's availability                                          |
| GET    | `/providers` | List registered TTS providers with capabilities + per-provider config schema |
| POST   | `/speak`     | Audio for the chat speaker button: `audio/mpeg` bytes (cached, paid on miss) |

`/speak` body: `{text, language, seedText?, voice?}`. `voice` (Settings voice preview) is that exact
voice instead of the seeded pick; it must be one of the provider's voices for its configured model, else
400 before any provider call. `language` is the deck's language code;
`seedText` is the note's first audio text (the word, or the cloze sentence) so the
preview gets the voice the note will get. `text` is normalized by `tts.spoken_text`
(bold markers and cloze blanks removed), max 500 chars. 400 = TTS off / no provider for
the language / bad body (client falls back to browser speech); 429 = breaker tripped
(`{error, notice}`); 502 = provider HTTP error. Clips are cached on disk under
`<config dir>/tts-cache/<audio_filename>` (add-on: `user_files/tts-cache`), the same
filename card creation stores in Anki's media, and `make_audio_generator` reads that
cache first, so adding the card does not pay again. The cache is capped at 200 MB
(oldest-used files evicted); concurrent requests for one clip share a single provider call.
The 500-char cap (`tts.MAX_SPEAK_CHARS`) is enforced inside `tts.synthesize_cached`, so card
creation obeys it too: an over-cap fragment is skipped with a log warning (no audio for that
field, the card is still created). The TTS meter also has an hourly **character budget** that
latches (see the circuit breaker below).

`/check` query params:

- `provider` (optional): explicit provider id (`google`, `mms`, `kurdishtts`, `openrouter`).
  When omitted, resolves via the language's `languages[]` entry.
- `language` (optional): BCP-47 code used for per-language routing and passed to
  the provider's check (some need it for voice discovery).

Returns `{ available: true, voiceCount?: N }` or `{ available: false, error: "..." }`.
No audio generated, no cost.

`/providers` returns
`{ providers: [{ id, displayName, supportedLanguages, requiresNetwork, available, configSchema }] }`.
The frontend uses this to render per-language provider pickers and per-provider
configuration forms. `available: false` providers are stubs not yet wired up.
A `configSchema` field may carry `optionLabels` (display text per select option).

**OpenRouter TTS** (`openrouter`): `POST openrouter.ai/api/v1/audio/speech` using the
existing `openRouterApiKey` (no extra secret; `/check` only verifies the key is set,
no paid probe). Config: `ttsProviderConfig.openrouter.model` (default
`elevenlabs/eleven-v4-turbo`, voice `sarah`; alternatives `elevenlabs/eleven-v4`,
`x-ai/grok-voice-tts-1.0`). `/speak`'s `voice` applies to the configured model only; `/voices` takes an
optional `model` query param (OpenRouter) so the picker can list a not-yet-saved draft model's voices
(400 `{error}` for an unknown model). Models, voices and per-character prices come from
`shared/data/tts-models.json`. `/voices` lists the configured model's voices (with
`isDefault` on the model default); a voice that does not belong to it is rejected before any
request. Opt-in via `ttsEnabled`.

**Voice pool and rotation.** `languages[i].tts.voices` is the pool (empty = model default, `sarah` for
ElevenLabs). Each note gets one voice: `sha256(first audio text of the note) % len(pool)` (the word, or
the cloze sentence), and all of that note's audio fields reuse it. No randomness, so a retry of the same
note picks the same voice. Every save filters each pool to `provider.allowed_voices(settings)` under the
post-save `ttsProviderConfig`, so changing a model prunes stale voices (providers without a static list,
Google and kurdishtts, are left as-is).

**Provider routing.** A language uses exactly its `languages[i].tts.provider` (entry found by exact code,
then base code: `es-MX` -> `es`); `null` means browser voice only. There is no fallback to another provider.
If the chosen provider is unusable (unknown, no OpenRouter key, language unsupported) the result is also
"browser voice" and `_ttsEffective` says why. `ttsDefaultProvider` only seeds the provider of a newly
added language. Implemented once, in `services/tts.resolve_provider` / `select_provider_id`.
`GET`/`PUT /api/settings` also return a read-only
`_ttsEffective: {<code>: {provider, providerName, pricePerChar, voiceCount, reason, locale, sample}}`, one entry per
`languages[]` entry and built from that same function. `reason` is `null` when audio will play, else a
short sentence ("no provider set", "no OpenRouter key", "Kurdish TTS does not support bn-IN"). `locale` is
`tts.resolve_locale`; `sample` is the language file's `ttsSample` (or null); `pricePerChar` is the USD per character of the provider's current model (`tts-models.json`), null for an unpriced provider. `PUT` ignores `_ttsEffective`.

`PUT /api/settings` is a partial update: a missing key or a `null` value leaves that setting unchanged;
clearing a secret takes `""`.

### Session Routes (`/api/session`)

| Method | Endpoint               | Description                                    |
| ------ | ---------------------- | ---------------------------------------------- |
| GET    | `/`                    | Get full session state (cards + pending queue) |
| POST   | `/cards`               | Add a card to the session                      |
| DELETE | `/cards/:id`           | Remove a card from the session                 |
| POST   | `/pending`             | Add a card to the pending queue                |
| DELETE | `/pending/:id`         | Remove a card from the pending queue           |
| POST   | `/pending/:id/promote` | Sync pending card to Anki and move to cards    |
| POST   | `/clear`               | Clear all session data                         |
| GET    | `/usage`               | Header totals `{today, lifetime}` (see below)  |
| POST   | `/usage/reset`         | Reset token usage counters                     |
| GET    | `/history`             | Search word history                            |

### Cost-Guard Routes (`/api/ai`, `/api/usage`)

Cost-safety surface. None of these make AI calls.

| Method | Endpoint                | Description                                                                                                                      |
| ------ | ----------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| GET    | `/api/ai/circuit`       | Breaker state, limits (`windows`, `plan`, `ttsWindows`, `ttsChars`), `notice` when tripped, `refusal` after a refused batch plan |
| POST   | `/api/ai/circuit/reset` | Manually close the breaker (e.g. after a latched hourly trip)                                                                    |
| GET    | `/api/usage/series`     | Time-bucketed usage for the dashboard (`?range=hour\|day\|week\|month`)                                                          |

Every paid call (AI completion or TTS synthesis) goes through the metered
gateway (`services/gateway.py`), the only module allowed to reach provider
network code (enforced by `tests/test_services/test_gateway_enforcement.py`).
In order it: honors the caller's cancel event (aborted SSE streams make no
further paid calls), consults the circuit breaker, calls the provider,
normalizes usage and cost once, and records exactly one `usage_log` row per
provider call. Routes never record usage themselves. `usage` objects in
responses/SSE events carry `cost` (USD or `null`) and `priced`; an unpriced
model is `priced: false`, never a silent $0. A provider-reported cost
(OpenRouter `usage.cost`) is authoritative. TTS is metered under its own
`tts` meter (separate, higher windows; rows have `meter: "tts"`). TTS rows are
unpriced unless the provider has a price table: the `openrouter` TTS provider
records `provider: "openrouter"`, `model: <tts model id>` and a cost **estimated**
as `len(text) * pricePerChar` from `shared/data/tts-models.json` (OpenRouter
reports no per-request speech cost). The estimate is never $0 and the usage
dict carries `costEstimated: true`.

The circuit breaker (`services/ai_circuit.py`) is called only by the gateway.
It trips on three sliding windows — short
(25/10s), medium (120/5min), long (400/hr, **latches** until reset) — and is
env-tunable via `ANKI_DEFS_AI_<WINDOW>_LIMIT/_SECONDS`. The TTS meter has the same three
windows with higher call limits plus a **character budget** of 100,000 chars/hr (latches;
`ANKI_DEFS_TTS_CHARS_LIMIT`): `$4.00` divided by the most expensive `pricePerChar` in
`shared/data/tts-models.json` (4e-5), so a runaway costs at most about $4 per hour. Its trip is a
`circuit_open` notice with `window: "tts_chars"`. At the first paid call after startup the
hourly windows are seeded from the last hour of `usage_log` (so a restart or add-on hot reload
does not clear a latch; TTS characters are estimated from cost at the max price). A manual
`POST /api/ai/circuit/reset` persists a marker so earlier usage is not reseeded.

**Budgets, not walls.** Deliberate bulk work declares a _work plan_ (its call count) before
starting. The breaker admits the whole plan against a separate allowance (default 300 calls per
30 min; `ANKI_DEFS_AI_PLAN_LIMIT` / `ANKI_DEFS_AI_PLAN_SECONDS`) or refuses it before any paid call
(`PlanRefused`, delivered as the usual `circuit_open` event / HTTP 429 notice; the breaker is not
opened). Calls carry their plan explicitly (`gateway.call(..., plan=plan)`) and then skip the
short/medium windows; a call without the handle is metered
normally, so a runaway loop still trips while a plan is active. The plan is a ceiling: a call
carrying a plan whose declared calls are all used is refused before any paid call
(`PlanExhausted`, same `circuit_open` / 429 delivery; the breaker is not opened and the call is
not counted). Plans expire with the allowance
window and release unused reservation when the job ends. The long (hourly) window counts plan
calls too and stays the absolute ceiling. Bulk fan-outs (photo generate, deck index build) run at
most 3 calls concurrently. `GET /api/ai/circuit` also returns `plan` (`{seconds, limit, used,
reserved}`), `refusal` (the last refused plan's notice for two minutes, else `null`),
`ttsWindows` (TTS meter limits) and `ttsChars` (`{seconds, limit, used}`: the TTS character
budget and characters spent in the last window).

**Estimate before fanning out.** `POST /api/photo/generate` and `POST /api/pdf/extract` accept
`"estimateOnly": true` and then return `{ "plannedCalls": n }` without any AI call; the client
asks the user to confirm when `n` exceeds `CONFIRM_ABOVE_CALLS` (5). The server enforces it too: above 5 estimated calls the real request must carry `"confirmedCalls": m` with `m` >= the server's own estimate for the same input (same function as `estimateOnly`), otherwise it answers HTTP 409 `{ error, estimatedCalls }` before any AI call (`require_confirmation` in `routes/_helpers.py`). The client sends the estimate the user agreed to; a 409 is shown as an error and never retried automatically. `/api/pdf/extract` is called once per section, so the client sends the agreed total with each. `POST
/api/anki/comprehensibility` skips a deck lemma-index build of more than 5 calls (deck marked
degraded) and reports `cache_check.indexBuildCalls`; send `confirmIndexBuild: true` to run it
(the Reader shows "Deck index not built (N AI calls)" with a "Build index" button that sends it).
The deck index build runs only from this route (never from `/status`). A failed or partial build
is not retried for 30 minutes (`lemmaIndex.failureBackoffSeconds` in `shared/data/limits.json`; lemmatize calls take `lemmaIndex.chunkSurfaces` surfaces each) unless the request carries
`confirmIndexBuild: true` or `retryIndexBuild: true` (the Reader's explicit Retry click; it lifts
only this backoff and never the >5-call size gate, which needs `confirmIndexBuild`); the deck stays `lemmaIndexDegraded` meanwhile. `/api/usage/series`
returns `{range, bucketMs, windowMs, nowMs, series[], breakdown[], totals}`;
series buckets, breakdown rows and `totals` include `unpricedCount` (calls with unknown
cost) and `cachedInputTokens` (the part of `inputTokens` served from the provider's prompt
cache), and breakdown rows include `meter` (`ai` | `tts`). `GET /api/session/usage` returns
`{ today: UsageTotals, lifetime: UsageTotals }` over all meters (AI and TTS), each
`{totalInputTokens, totalCachedInputTokens, totalOutputTokens, totalCost, requestCount, unpricedCount}`. `today` is
since 00:00 in the server's local timezone; `lifetime` is everything since the last reset
(`POST /usage/reset` clears both). The header shows today's cost, lifetime in the
tooltip/popover. The client refetches it after note creation and `/api/tts/speak`, which spend
without streaming usage to the client; streamed AI `usage` events are added to both windows.

### PDF Routes (`/api/pdf`)

PDF-to-cards pipeline. The client parses the PDF with pdfjs and sends
structural outline data; the server classifies and extracts via AI.

| Method | Endpoint   | Description                                                     |
| ------ | ---------- | --------------------------------------------------------------- |
| POST   | `/scout`   | Classify sections + link related (`PdfScoutRequest/Response`)   |
| POST   | `/extract` | SSE-stream `CardPreview`s for one section (`PdfExtractRequest`) |

`/extract` dispatches by `primary.contentType`:

- `vocab` / `glossary` → two-pass pipeline: `pdf-vocab-extract.json` for pairs,
  then `photo-generate.json` (reused) for full cards.
- `passage` → single-pass `pdf-passage-extract.json`. Supporting sections of
  type `glossary` or `vocab` are concatenated and passed as the glossary block.
- `exercise` → 400 "Exercise sections cannot be extracted yet." (no prompt exists for them;
  photo cloze routes cover exercises). Any other type streams one `skipped` event.

Calls per extract (`pdf.planned_calls`, fixture `pdf/planned_calls.json`): vocab/glossary make
one pair call plus one card call per `pdf.batchLines` (12) non-blank lines; a passage one call
per 12 glossary lines (at least one). Scout asks for `max(pdf.scoutMinOutputTokens,
sections × pdf.scoutOutputTokensPerSection)` output tokens; every section needs a string `id`
(400 otherwise). Every SSE route refuses a bad request (400) as one `error` event served as
`text/event-stream` (`_helpers.sse_refusal`).

Tags on the request are attached to every emitted `CardPreview` via its
optional `tags` field, and flow through `CardPreview.extraTags` → addNote.

### Photo Cloze Routes (`/api/photo`)

In addition to the existing photo vocab extraction endpoint, these routes
support the two-stage cloze pipeline for textbook exercise photos.

| Method | Endpoint            | Description                                                    |
| ------ | ------------------- | -------------------------------------------------------------- |
| POST   | `/cloze-transcribe` | Vision transcription of exercise image → plain text            |
| POST   | `/cloze-extract`    | Parse transcription into `ClozeItem[]` for cloze card creation |

`/cloze-transcribe` accepts `multipart/form-data` with an `image` file field.
Returns `PhotoClozeTranscribeResponse`:

```json
{ "transcription": "1. Yo ___ al mercado. (ir)\n2. ...", "usage": { ... } }
```

`/cloze-extract` accepts JSON:

```json
{ "transcription": "1. Yo ___ al mercado. (ir)\n...", "deck": "Spanish" }
```

Returns `PhotoClozeExtractResponse`:

```json
{
  "items": [
    {
      "itemNumber": 1,
      "sentence": "Yo __1__ al mercado.",
      "blanks": [{ "answer": "voy", "hint": "(ir)", "category": "verb" }],
      "translation": "I go to the market.",
      "confidence": "high",
      "contextPreamble": null
    }
  ],
  "unsupported": ["5. (free-form question text)"],
  "usage": { ... }
}
```

### Reader Routes (`/api/reader`) -- graded reader and texts

`POST /api/reader/story` (SSE; `StoryRequest` -> `StoryStreamEvent`). Registered by both backends
(`services/routes/story.py`). **One paid call per request** (plus at most one JSON heal).

Request `{ deck, lengthWords: 80|150|300, targetKnownPct?: 70-98, level?: 'A1'..'C2', topic?, targetWords?: string[] }`;
`targetKnownPct` defaults to the `storyTargetKnownPct` setting and `level` to the `storyLevel` setting (default `A2`).
The level governs grammar/style; `targetKnownPct` only how many unknown words appear. `deck` is a deck of the language
(the client sends its Reader deck, e.g. `Bangla::Immersion`); the language is that deck's `deckLanguages` language and
the known words come from every deck mapped to it, and the saved Text names the language (`language`). Order of work:

1. Validate. Any failure is HTTP **400** with a single SSE `error` event (`data` is the message), no AI call.
   Limits (`_limits.py`): `deck` non-empty, at most 200 chars; `topic` at most 200 chars; `targetWords` at most
   10 strings of at most 60 chars each; an unknown `level` is a 400.
2. `anki.known_words(deck)` (free) returns `KnownWords(headwords, forms)`. `headwords`: notes with a card out
   of the new queue (search `deck:"X" -is:new`, subdecks included), recently reviewed (`rated:7`) first,
   deduplicated. `forms`: every surface form found in the text of at least 2 distinct studied notes (all
   fields except definition/translation fields; HTML, `[sound:]` and cloze markup stripped;
   `headwords.sentence_forms`), most frequent first, minus headwords; all-ASCII tokens are skipped for
   non-Latin-script decks. Headwords + forms fewer than 30
   -> HTTP **400** with an `error` event ("... needs at least 30. Study more cards first."), no AI call.
   An Anki/AnkiConnect failure is 500 (502 for an HTTP error) with an `error` event.
3. The prompt carries the **complete** studied list (headwords + forms, deduplicated, NFC, sorted;
   `graded_story.prompt_words`, hard cap `MAX_PROMPT_WORDS` = 4000, most recent kept) at the start of the user
   message, before the variable request fields, and the system prompt does not vary with the request. That keeps
   the prompt identical for the same deck state so the provider's implicit prefix cache can hit on "Try again".
   One `ai.get_json_completion` (`purpose="graded-story"`), validate the JSON, split any paragraph over
   `tts.MAX_SPEAK_CHARS` (500) at sentence boundaries.
4. Replace the model's `newWords` by the code-decided list (`graded_story.code_new_words`, free: studied set,
   suffix rules, lemma cache; a token with no cached dictionary form counts as new until the comprehensibility
   check resolves it). The model's list only supplies glosses; a code-new word it did not gloss is listed with
   an empty `gloss`. Save as a story Text (one page: the paragraphs joined by a blank line).

The saved Text's `story` carries `level` and, when the request had them, `targetWords`. Events on success, in order: `story` (the saved `Text`), `usage` (calls summed, heal included), `done`
(`data: null`). An unusable model reply (no paragraphs, not JSON after healing): `usage` then `error`
(HTTP status stays 200, the stream has begun), nothing saved. A tripped breaker: a single `circuit_open`.

Texts: the one saved thing behind pasted text, photos, PDFs and stories (`services/texts_store.py`
for storage, `services/routes/texts.py` for the routes; both backends). A Text has a **kind**: `notes`
(pasted and photographed pages the user grows), `pdf` (the file's pages, fixed order) or `story`
(generated, read-only); what each allows is `shared/data/text-kinds.json` (`TEXT_KIND_RULES`: add / edit /
move / delete pages, `retakePhotos`, `scanPages`), read by the server to refuse and the client to show
buttons. The reader limits (pages per read job, photos per add request, label length) are
`shared/data/limits.json` (`reader`), read by both sides. A Text names its **language** (a code), never a
deck. Design: `PLANNING/reader-texts-v2.md`.

Storage (`session.db`): `texts` (`id, language, title, titleAuto, kind, meta JSON, lastPageId,
createdAt, updatedAt`; `meta` holds `titleTranslation` / `story` / `pdf`; `titleAuto` = the title
follows the first page with content until the user names the Text: that page's `titleHint`, the title the reader suggested from the same vision call (a `Title:` first line, split off), else a short title from its text), `text_pages` (`id` stable, `textId`,
`ord` REAL sort key, `content` NULL until read, `origin`, `revision` +1 on every content change,
`imageHash/imageMime` for a kept photo), `text_marks` (`textId, surface, state`), `text_recordings` and
`text_recording_segments` (`recordingId, pageId, ord, pageRevision, startMs`). Files (PDF, page photos,
audio) are content-addressed at `<data dir>/files/<sha256>.<ext>` (`services/text_files.py`; the media
type is sniffed from the bytes, never taken from the client) and removed when no row names them. Startup
migrations (each backed up first): v1 Texts (`source`, `pageCount`, pages by index) become this layout
(`pre-texts-v2`); the older `stories` / `pdf_pages` tables become Texts (`pre-texts`).

**The rule: `GET` returns the whole Text once; every change answers with only what it changed.** All
routes are free except `POST .../read`.

| Method | Endpoint                                            | Request / response                                                                                                                                                                                                                                                |
| ------ | --------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| GET    | `/api/reader/texts`                                 | `{ texts: TextSummary[] }` (`pageCount`, `readPages`, `recordingCount`, a story's `level`), most recently updated first                                                                                                                                           |
| POST   | `/api/reader/texts`                                 | create (below) -> `{ text: Text }`                                                                                                                                                                                                                                |
| GET    | `/api/reader/texts/<id>`                            | `{ text: Text }`: pages in order, marks, recordings; or 404                                                                                                                                                                                                       |
| PATCH  | `/api/reader/texts/<id>`                            | `{ title?, lastPageId? }` -> `{ text: TextHead }` (no pages); a title names the Text                                                                                                                                                                              |
| DELETE | `/api/reader/texts/<id>`                            | `{ success: true }`; pages, marks, recordings and every file only it used go too                                                                                                                                                                                  |
| GET    | `/api/reader/texts/<id>/file`                       | the stored PDF, or 404                                                                                                                                                                                                                                            |
| POST   | `/api/reader/texts/<id>/pages`                      | JSON `{ contents: string[], after? }` (pasted) or multipart `image` x n + `after?` (unread photo pages) -> `{ pages: TextPage[] }`; `after` = a page id, null/'' = first, absent = last                                                                           |
| PATCH  | `/api/reader/texts/<id>/pages/<pageId>`             | `{ content?, after? }`: edit and/or move -> `{ page }`                                                                                                                                                                                                            |
| DELETE | `/api/reader/texts/<id>/pages/<pageId>`             | `{ success: true }`; refuses the last page (400); recordings that covered it stay                                                                                                                                                                                 |
| PUT    | `/api/reader/texts/<id>/pages/<pageId>/translation` | `{ revision, sentences, translations }` -> `{ page }`: keep the page's English (free; the paid call is `/api/translate/passage`) for the `revision` translated (409 when the page changed since); `TextPage.translation` shows it while the revision is unchanged |
| POST   | `/api/reader/texts/<id>/title-suggestion`           | **one paid call on the registry's `cheap` model**, from a tap: `{ title, usage }` from the first page with content; saves nothing (400 when no page is read, 422 when the reply holds no title; titles are cut to `reader.suggestedTitleChars`, 60)               |
| GET    | `/api/reader/texts/<id>/pages/<pageId>/image`       | the page photo, or 404                                                                                                                                                                                                                                            |
| PUT    | `/api/reader/texts/<id>/pages/<pageId>/image`       | multipart one `image` -> `{ page }`: `retakePhotos` kinds: a retake (the page becomes unread); `scanPages` kinds: only while unread (a rendered scan page); else 400                                                                                              |
| POST   | `/api/reader/texts/<id>/read`                       | **paid** bulk job (SSE, below)                                                                                                                                                                                                                                    |
| PUT    | `/api/reader/texts/<id>/marks`                      | `{ surface, state: 'lookedUp' \| 'added' }` -> `{ mark }` as stored; lowercased; only upgrades                                                                                                                                                                    |
| POST   | `/api/reader/texts/<id>/recordings`                 | multipart `audio`, `kind` (`self` / `native` / `upload`; `tts` is server-made only), `label?` ('' = none; the client shows the kind's name), `durationMs`, `pageIds` (JSON list, may be empty) -> `{ recording }`                                                 |
| GET    | `/api/reader/texts/<id>/recordings/<recId>`         | the audio (byte ranges supported)                                                                                                                                                                                                                                 |
| PATCH  | `/api/reader/texts/<id>/recordings/<recId>`         | `{ label?, segments?: [{ pageId, startMs }] }` -> `{ recording }`; a page already covered keeps the revision it was recorded at                                                                                                                                   |
| DELETE | `/api/reader/texts/<id>/recordings/<recId>`         | `{ success: true }`; the audio file goes when unused                                                                                                                                                                                                              |

Kind rules refuse with 400: adding, editing, moving and deleting pages are `notes` only. A page id of
another Text is a 400 (`after`) or a 404 (the path).

`POST /api/reader/texts`: JSON `{ kind: "notes", language, content, title? }` (one pasted page);
multipart `kind=notes` + `language` + `title?` + `image` x n (unread photo pages, each kept; **no AI
call**); multipart `kind=pdf` + `language` + `file` + `fileName` + `pages` (JSON list: each page's embedded
text or null) + `textLayer`. A PDF whose SHA-256 and language match an existing Text returns that Text
(and attaches the file to one migrated without it). Photos must be JPEG, PNG or WebP (sniffed); a bad one
refuses the whole request before anything is saved.

`POST .../read` (JSON `{ pageIds?, estimateOnly?, confirmedCalls? }`): reads the Text's unread pages that
have a photo (only those in `pageIds` when given), **one vision call per page**, at most 50 per job
(`READ_JOB_MAX_PAGES`; more is a 400, send `pageIds`). `estimateOnly: true` returns `{ plannedCalls }` and
makes no call. Above `CONFIRM_ABOVE_CALLS` the request needs `confirmedCalls` >= its count, else 409
`{ error, estimatedCalls }` (no call). The job declares an `ai_circuit.work_plan`, passes the request's
cancel event into every call, saves each page as it lands and never retries. Events: `page_read` (the
`TextPage` as saved; `content` still null when the photo had no text) per page, `usage`, `done`; `error`
stops the job (pages already read stay saved); `circuit_open` on a breaker trip. The client reads a PDF
scan page by rendering it on the device and `PUT`ting it as the page's image first (free).

Setting `storyTargetKnownPct` (default 90) is clamped to 70-98 by `PUT /api/settings` on both backends
(a non-number resets it to 90). Setting `storyLevel` (default `A2`) falls back to `A2` when not one of
`A1`..`C2`. `TextSummary` has `level` for story Texts and `readPages` (pages with content).

Migration (startup, both backends, `session._migrate_stories_and_pdf_pages`): when the old `stories` /
`pdf_pages` tables exist, the session DB is first copied to `<data dir>/backups/pre-texts-<timestamp>/session.db`
(if that fails nothing changes and it retries next start); each story becomes a story Text (same id, its deck
replaced by the deck's language code), each PDF hash in `pdf_pages` becomes one PDF Text titled "PDF" with no
file; then both tables are dropped. Opening the same PDF later finds the Text by hash and attaches the file.

Setting `storyTargetKnownPct` (default 90) is clamped to 70-98 by `PUT /api/settings` on both backends
(a non-number resets it to 90). Setting `storyLevel` (default `A2`) falls back to `A2` when not one of
`A1`..`C2`. `StorySummary` items include `level`. Stories saved before levels existed read as `A2` (the
`stories` table gains `level` and `targetWords` columns by migration).

### Input limits (single-call AI routes)

Over-limit input is HTTP `400` `{error}` (SSE routes: a `400` with an `error` event) before any
AI call. The values live in `shared/data/limits.json` (`input`, read by both backends);
`services/routes/_limits.py` names them.

| Route                                                                             | Limit                                                                                                        |
| --------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------ |
| `POST /api/chat/stream`                                                           | `newMessage` at most 20,000 characters                                                                       |
| `POST /api/chat/shorten`                                                          | `sentence` at most 2,000 characters; `note` and `previous` at most 300                                       |
| `POST /api/translate/passage`                                                     | `passage` + all `sentences` at most 40,000 characters; at most 50 `sentences` (`input.translateSentences`)   |
| `POST /api/anki/merge-templates`                                                  | `current` and `proposed` each at most 50,000 characters                                                      |
| Every photo (`/api/photo/extract`, `/cloze-transcribe`, Reader pages and retakes) | a JPEG, PNG or WebP (sniffed from the bytes) of at most 10,000,000 bytes; Reader adds at most 30 per request |
| `POST .../recordings`                                                             | audio at most 60,000,000 bytes; `label` at most 80 characters                                                |
| `PUT .../marks`                                                                   | `surface` at most 100 characters                                                                             |
| `POST /api/photo/cloze-extract`                                                   | `transcription` at most 20,000 characters                                                                    |
| `POST /api/pdf/scout`                                                             | at most 500 sections and 400,000 characters of section JSON                                                  |
| `POST /api/pdf/extract`                                                           | primary text and joined supporting text each at most 100,000 characters                                      |
| `POST /api/anki/comprehensibility`                                                | at most 5,000 unique `forms` (see below for the paid part)                                                   |

The comprehensibility check pays only for surfaces missing from the language lemma cache
(studied, deck and cached words are free). `lemma_index.lemmatize` sends those in chunks of 150, several
chunks under one declared work plan, at most 5 calls (750 new surfaces) per check; more is an `error`
event (`PassageTooLarge`: "split it into shorter parts") before any AI call.

`POST /api/photo/generate` stops starting new chunks as soon as one chunk's worker raises.
`ai.lemmatize_batch` raises `ValueError` when the model's reply is unusable even after healing
(it never returns an identity map), so the deck lemma index persists nothing for that chunk.

### AI transport and model capabilities

OpenRouter is the only AI transport (`services/providers/openrouter.py`, reached
only through `services/gateway.py`). Models come from the registry
`shared/data/models.json` (`id`, `name`, `capabilities` of `text`/`json`/`vision`,
`maxOutputTokens`, `pricing`). Two settings choose the model: `openRouterModel`
(text and JSON) and `openRouterVisionModel` (photo extract, cloze transcribe);
an empty value means the registry default. JSON calls send
`response_format: {"type": "json_object"}`; images are sent as `image_url`
data-URI content parts.

A route that needs a capability the configured model lacks (e.g.
`openRouterVisionModel` is text-only, or is not in the registry at all) answers
**HTTP 400** `{ "error": "<what to change>" }` before any breaker count, network
call or spend. This holds for **every** AI route, not just the photo ones: the
`CircuitBreakerPlugin` in `routes/common.py` maps `ModelCapabilityError` to the 400 on plain
routes, and `sse_stream` surfaces it as the usual `error` event. 429 stays reserved for
circuit-breaker trips.

### Circuit-breaker trips (all AI routes)

A tripped breaker (`AICircuitTripped`, not a `RuntimeError`) is reported uniformly,
written once in the shared layer:

- **Non-stream routes:** HTTP **429** `{ "error": "<notice.message>", "notice": CircuitNotice }`
  (Bottle plugin `routes/common.py` `CircuitBreakerPlugin`, installed by `common.register`,
  which both backends call).
- **Stream routes:** a `circuit_open` SSE event (`data` = `CircuitNotice`) from `sse_stream`
  in `routes/_helpers.py`, then the stream ends.

The client turns a 429 into `ApiError` (`status`, `body`) and routes both forms to the
breaker banner; reset with `POST /api/ai/circuit/reset` (banner button when latched).

### Dev Reload Routes (`/api/dev`, Anki add-on dev installs only)

Not part of the shared contract: registered only by the add-on when the `anki-addon/.dev-install`
marker exists (never in python-server or a packaged add-on), so absent from `shared/api-routes.json`.
Loopback peers only (stricter than the global guard: no Tailscale, no bearer token).

| Method | Path                     | Response                                                                 |
| ------ | ------------------------ | ------------------------------------------------------------------------ |
| POST   | `/api/dev/reload`        | 202 `{state: "reloading"}`; reloads add-on modules on Anki's main thread |
| GET    | `/api/dev/reload/status` | `{state: "ok"\|"failed"\|"reloading", reloadedAt, error, traceback}`     |

### Prompt Routes (`/api/prompts`)

| Method | Endpoint   | Description              |
| ------ | ---------- | ------------------------ |
| POST   | `/preview` | Preview rendered prompts |

## SSE Event Types

Every stream route emits a subset of the single `ServerEvent` union (`shared/events.ts`,
re-exported from `shared/types.ts`):

| `type`         | `data`                                                    | Emitted by                                                                                                                                          |
| -------------- | --------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------- |
| `card_preview` | `CardPreview`                                             | chat/stream, photo/generate, pdf/extract                                                                                                            |
| `text`         | `string`                                                  | chat/stream (sentence translation)                                                                                                                  |
| `not_found`    | `{ word, message, spellingSuggestion? }`                  | chat/stream (model set `meaningFound: false`, or returned `spellingCandidates` for an ambiguous misspelling; shown instead of a card, not an error) |
| `usage`        | `TokenUsage`                                              | chat/stream, photo/generate, pdf/extract                                                                                                            |
| `skipped`      | `string`                                                  | pdf/extract (content type not extractable)                                                                                                          |
| `cache_check`  | `{ total, cacheKnown, needingAi, ..., indexBuildCalls? }` | anki/comprehensibility                                                                                                                              |
| `story`        | `Text`                                                    | reader/story                                                                                                                                        |
| `page_read`    | `TextPage` (as saved)                                     | reader/texts read                                                                                                                                   |
| `done`         | `null` (comprehensibility: the result)                    | all four, reader/story, reader/texts read                                                                                                           |
| `error`        | `string`                                                  | all four                                                                                                                                            |
| `circuit_open` | `CircuitNotice`                                           | all four (from `sse_stream`)                                                                                                                        |

Per-route subsets: `ChatStreamEvent`, `PhotoGenerateEvent`, `PdfExtractEvent`,
`ComprehensibilityEvent`. Client handlers `switch` over their subset and end with
`assertNever`, so a new event fails the typecheck until handled.

**Heartbeat.** While the worker is silent, `sse_stream` writes an SSE comment line (`: ping`) every
10 s (`STREAM_HEARTBEAT_SECONDS`). It is not an event: clients ignore any line not starting with
`data: ` (`streamSSE` does). Its purpose is server-side: a closed client socket is only noticed on a
write, so the heartbeat makes a disconnect raise promptly and cancel the worker before its next paid call.

**Ambiguous misspellings ("did you mean")**: when the input is not a real word and several real
words are plausible, the model returns `spellingCandidates` (2-3 `{word, meaning}`, most likely
first) plus `misspelledWord` and no card. The server emits `not_found` with
`data.spellingSuggestion = { misspelled, candidates }`. The client shows chips; tapping one sends a
fresh `chat/stream` request with the corrected text (one AI call per tap, never automatic).
Unambiguous typos are still fixed silently via `spellingCorrection`.

**Shortened sentences**: when a `focused-words` sentence has more than 12 words
(`prompt_builder.SHORTEN_MIN_WORDS`, counted by code), the user message asks the model for a
flashcard-length version per card. The `card_preview` then carries `shortenedSentence` (≤10
words, the word still bolded, built from the sentence's own words) and `shortenedTranslation`;
`exampleSentence`/`sentenceTranslation` stay the full original. The server drops a shortened
sentence that lost the bold word or is not shorter. Same single AI call, no extra spend.

**Model override**: `POST /api/chat/stream` takes an optional `model` (a registry id from
`shared/data/models.json`) that replaces the model setting for that one request; the gateway
rejects an id outside the registry with a 400 before any paid call (`CallSpec.model`). No client
sends it yet; it serves experiments and a later per-request model choice.

**Prompt caching**: every request marks its system prompt with a `cache_control` breakpoint.
Gemini via OpenRouter caches only with it, and only above the model's minimum (4,096 tokens on
Gemini 3.8 Flash); a cached prefix bills at a tenth of the input price. Usage carries
`cachedInputTokens` per call. Measured on Gemini 3.8 Flash (2026-10-26, a 5.5k-token lookup
prompt): a cache write and a hit both cost ~$0.0010-0.0012 (write ≈ read price + storage; reads
~0.1x input), uncached $0.0047; the explicit cache lives 5 minutes and is rewritten on the next
call after that. So a prompt over the minimum is cheaper on every call, cold or warm.

## Settings Storage

Settings are stored per-platform:

- **Python server**: `~/.config/anki-defs/settings.json`
- **Anki addon**: Anki's addon config (`meta.json`)
- **Android**: `files/anki-defs/settings.json` in the app's private storage; secrets in the
  Android Keystore

API keys stored in system keyring when available, with fallback to config
file (requires user consent). See `settings_base.py` for shared logic.

Settings include language and auto-created note-type configuration:

```json
{
  "openRouterModel": "google/gemini-3.8-flash",
  "openRouterVisionModel": "google/gemini-3.8-flash",
  "defaultDeck": "Bangla",
  "deckLanguages": { "Bangla": "bn-IN", "Spanish": "es-MX" },
  "languages": [
    { "code": "bn-IN", "tts": { "provider": "openrouter", "voices": ["george"] } },
    { "code": "es-MX", "ttsLocale": "es-US", "tts": { "provider": null, "voices": [] } },
    { "code": "tl", "name": "Tagalog", "custom": true, "tts": { "provider": null, "voices": [] } }
  ],
  "defaultCardTypes": ["vocab"],
  "vocabCardTemplates": { "recognition": true, "production": false, "listening": true },
  "noteTypePrefix": "anki-defs",
  ...
}
```

`languages[]` ("Languages I study", ordered) is the root of language/TTS configuration: `code` (BCP-47),
`name` + `custom: true` only for a language without a `shared/languages` file, optional `ttsLocale`
override (hyphen form; effective locale = `ttsLocale` ?? language file `ttsLocale` ?? code), and
`tts: {provider: TtsProviderId | null, voices: string[]}`. `deckLanguages` (deck -> code) values must be
`languages[].code`s. `targetLanguage`, `customLanguages`, `ankiTtsLocaleByLanguage`,
`ttsProviderByLanguage`, `ttsVoicesByProviderLanguage` and `ttsOpenaiApiKey` no longer exist.

**Save-time normalization** (`settings_base.normalize_languages`, run by both backends on every save):
`deckLanguages` values missing from `languages` are appended (provider = `ttsDefaultProvider`); duplicate
codes collapse; `ttsLocale` `_` becomes `-`; voices are filtered as described under TTS routes.
**Primary language** (replaces `targetLanguage`): `activeLanguage` when it is a listed language, else
`languages[0].code`, else `bn-IN` (`language_resolver.primary_language_code`). `_settingsSchema` is a server-owned
marker (never returned or accepted by `/api/settings`).

**Decks per language.** Each `languages[]` entry has optional `chatDeck` (where cards made in Chat go) and
`readerDeck` (every Reader card; unset = `chatDeck`), trimmed and dropped when empty at save. A saved
`chatDeck`/`readerDeck` is added to `deckLanguages` for that language when it is not mapped yet
(`settings_base.map_language_decks`; an existing mapping wins). `activeLanguage` is the header's choice (the
client's language selector). `defaultDeck` and the `DEFAULT_DECK` env var no longer exist; routes fall back to the
primary language's Chat deck (`language_resolver.chat_deck`) when a request names no deck. **Known words and duplicate
check are per language**: the top-level deck of every `deckLanguages` entry of the language
(`language_resolver.language_root_decks`), so cards studied in `Immersion` count as known in the Reader; the word
cache keeps one entry per top-level deck and the studied set one per language. Only `refresh_for` may start the paid
lemma-index build (one per top-level deck, unchanged gates).

**Settings schema v3 migration** (`settings_migration.migrate_settings_v3`, after v2). Skipped when
`_settingsSchema >= 3` or the store has neither `defaultDeck` nor `deckLanguages`. Backs up to
`backups/pre-settings-v3-<timestamp>/` (skipped if that fails), then per language without a `chatDeck`: the old
`defaultDeck` (a store that never set it counted as `Bangla`) when it maps to the language, else the first deck
mapped to it; `readerDeck` stays unset; `activeLanguage` = the language of `defaultDeck`; `defaultDeck` is dropped.

**Reader card tags** (client): cards made in the Reader carry `reader` and, when a Text is open, `text::<slug of its
title>` (letters, marks and digits kept in their script, lowercased; other runs become `-`; at most 60
characters; e.g. `text::শিবু-আর-রাক্ষসের-কথা`). The old PDF `pdf:<file>` source tag is replaced by it.

**Settings schema v2 migration** (`settings_migration.migrate_settings_v2`, part of the shared startup
path in `settings_migration.run_startup_migrations`, which both backends' `run_startup_migrations` call;
order: legacy renames, v2). Skipped when `_settingsSchema >= 2` or when the store has no
legacy key and no `deckLanguages` (fresh install). Otherwise it backs up to
`backups/pre-settings-v2-<timestamp>/` (skipping the migration if that fails), seeds `languages` from the
language of `defaultDeck`, `targetLanguage`, `deckLanguages` values, `customLanguages` and
`ttsProviderByLanguage` keys naming a known language, then per language: `ttsLocale` only if the old
override differed from the file default; `tts.provider` as the old rules resolved it; `tts.voices` from the
old pool (by effective locale, its base, the code, its base, then `"*"`) filtered to the configured model.
It drops the removed keys. Keyring secrets are never touched.

The legacy fields `defaultModel`, `fieldMapping`, `clozeNoteType`,
`clozeFieldMapping`, `mcClozeNoteType`, and `mcClozeFieldMapping` are gone:
stored settings are stripped of them at startup (`settings_migration.migrate_legacy_renames`,
run by both backends), and the client never sends model names or field
maps to the server anymore.

**AI provider settings (OpenRouter only).** `aiProvider`, `claudeApiKey`,
`geminiApiKey` and `geminiModel` no longer exist. The AI settings are
`openRouterApiKey` (secret), `openRouterModel` and `openRouterVisionModel`.
Google Cloud TTS has its own secret `ttsGoogleApiKey` (like `kurdishttsApiKey`; secrets are masked in `GET /api/settings`). The env
vars `ANTHROPIC_API_KEY`, `CLAUDE_API_KEY`, `GEMINI_API_KEY`, `GOOGLE_API_KEY`,
`GEMINI_MODEL` and `AI_PROVIDER` are ignored; `OPENROUTER_API_KEY`,
`OPENROUTER_MODEL` and `OPENROUTER_VISION_MODEL` override stored values. Stored values of the removed settings are no longer migrated or deleted: they are simply ignored (the old Gemini key is not copied to `ttsGoogleApiKey` anymore).

Language resolution for a deck walks the `::` hierarchy (e.g. `A::B::C` checks
`A::B::C`, then `A::B`, then `A`) before falling back to the primary language.
Languages can come from `shared/languages/*.json` files, custom `languages[]` entries,
or be auto-generated from the language code.

`GET /api/anki/languages` returns the list of file-backed languages (`ttsLocale` is the file's default, `code` if the file has none):

```json
{
  "languages": [
    {
      "code": "bn-IN",
      "name": "Bangla (India)",
      "nativeName": "বাংলা",
      "script": "bengali",
      "ttsLocale": "bn-IN"
    }
  ]
}
```

Regional codes (e.g. `es-MX`) fall back to the bare language (`es`) if no
region-specific language file exists, and then to a generated default.

## Access control (all `/api/*` routes, both backends)

Enforced by the shared request guard (`services/request_guard.py`) before any route runs:

| Condition                                                                  | Response                                         |
| -------------------------------------------------------------------------- | ------------------------------------------------ |
| `Host` hostname not allowlisted                                            | `403 {"error": "Forbidden: host not allowed"}`   |
| `Origin` present and its hostname not allowlisted (including `null`)       | `403 {"error": "Forbidden: origin not allowed"}` |
| `Sec-Fetch-Site: cross-site`                                               | `403 {"error": "Forbidden: cross-site request"}` |
| Peer is neither loopback nor Tailscale and bearer token is missing/invalid | `401`                                            |

Allowlisted hostnames: `localhost`, `127.0.0.1`, `::1`, the machine's hostname, Tailscale
CGNAT IPs, `*.ts.net` names that resolve only to loopback/Tailscale addresses, and entries in
the `ANKI_DEFS_ALLOWED_HOSTS` env var (comma-separated). `OPTIONS` preflights get the Host and
Origin checks only. `Access-Control-Allow-Origin` echoes an allowlisted Origin, never `*`.
