# Shared Types Reference

All types are defined in `types.ts`. This is the API contract source of truth.

## Core Types

- `Message` -- Chat message (user/assistant, with optional card previews, token usage, refinements)
- `CardContent` -- Base flashcard data: word, definition, nativeDefinition, exampleSentence, sentenceTranslation
- `CardPreview` -- Extends CardContent with: alreadyExists, existingCard?, spellingCorrection?, tags? (PDF extract path), shortenedSentence? + shortenedTranslation? (flashcard-length version of a long `exampleSentence`)

## Session & Anki Types

- `SessionCard` -- Extends CardContent with id, createdAt, noteId, deckName, modelName
- `PendingCard` -- Extends CardContent with id, createdAt, deckName, modelName (not yet in Anki)
- `SessionState` -- `{ cards: SessionCard[], pendingQueue: PendingCard[] }`
- `AnkiNote` -- Anki note record (noteId, modelName, tags, fields)
- `CreateCardParams` -- Params for creating a card (deck, model, word, definition, nativeDefinition, exampleSentence, sentenceTranslation, tags)

## SSE Event Types

Declared in `shared/events.ts` (re-exported from `types.ts`): one discriminated union
`ServerEvent` with a uniform `{ type, data }` shape, plus per-route subsets `ChatStreamEvent`,
`PhotoGenerateEvent`, `PdfExtractEvent`, `ComprehensibilityEvent`, `StoryStreamEvent` and `assertNever` for
exhaustive `switch`es.

- `{ type: 'card_preview', data: CardPreview }` -- Card preview from AI
- `{ type: 'not_found', data: NotFoundData }` -- `{ word, message, spellingSuggestion? }`. Model flagged `meaningFound: false`; no card, show `message` (non-error). Stored on `Message.notFoundNotices`, or on `Message.spellingSuggestions` when `spellingSuggestion` (`SpellingSuggestion = { misspelled, candidates: SpellingCandidate[] }`, `SpellingCandidate = { word, meaning }`) is present: rendered as tappable "did you mean" chips
- `{ type: 'text', data: string }` -- Markdown text response (e.g. sentence translation)
- `{ type: 'usage', data: TokenUsage }` -- Token usage for the call
- `{ type: 'done', data: null }` -- Stream complete (comprehensibility: `ComprehensibilityResponse`)
- `{ type: 'error', data: string }` -- Error message
- `{ type: 'circuit_open', data: CircuitNotice }` -- AI circuit breaker blocked the call (terminal)
- `{ type: 'story', data: Text }` -- reader/story: the generated story, already saved as a Text (followed by `usage`, `done`)
- `{ type: 'page_read', data: TextPage }` -- reader/texts read job: one page finished, as saved (`content` still null = no text found); `ReadPagesEvent` = this + `usage`, `done`, `error`, `circuit_open`
- `{ type: 'skipped', data: string }` -- pdf/extract: section not extractable (informational)
- `{ type: 'cache_check', data: {...} }` -- comprehensibility progress (`indexBuildCalls?`: a deck index build awaits confirmation)

## Cost guard

- `Platform` (`'web' | 'anki-addon' | 'android'`), `PlatformResponse` -- `GET /api/platform`
- `CircuitNotice`, `CircuitStatus` (`windows`, `plan: CircuitPlanAllowance`, `refusal`, `ttsWindows`, `ttsChars: {seconds, limit, used}`) -- `GET /api/ai/circuit`
- `CONFIRM_ABOVE_CALLS` (5, from `shared/data/limits.json` `aiBreaker.confirmAboveCalls`), `PlannedCallsResponse`, `NeedsConfirmationResponse` (HTTP 409 body) -- estimate-and-confirm for bulk routes (`estimateOnly` / `confirmedCalls` on `PdfExtractRequest` / photo generate; `confirmIndexBuild` / `retryIndexBuild` on `ComprehensibilityRequest`)

## Settings & Models

- `LanguageEntry` -- one "language I study": `{ code, name?, custom?, ttsLocale?, tts: { provider: TtsProviderId | null, voices: string[] } }`. `Settings.languages` is the ordered list (`languages[0]` is primary); custom entries carry `name` + `custom: true`. Effective locale = `ttsLocale ?? languageFile.ttsLocale ?? code`. Voices belong to the provider's configured model.
- `Settings` -- Full settings (openRouterApiKey, openRouterModel, openRouterVisionModel, showTransliteration, leftHanded, `activeLanguage` (the header's language; decks come from the entry's `chatDeck` / `readerDeck`), ankiConnectUrl, translationPrefix, autoDetectEnglish, aiDeckLemmatization, `storyTargetKnownPct` (graded reader target, 70-98, default 90, clamped on save), `storyLevel` (graded reader default CEFR level, default `A2`; an unknown value falls back to `A2` on save), `deckLanguages` (deck -> a `languages[].code`), `languages`, defaultCardTypes, vocabCardTemplates, noteTypePrefix, ttsEnabled, `ttsDefaultProvider` (`TtsProviderId | ''`; only the provider given to a newly added language), `ttsProviderConfig` (one model/config per provider), kurdishttsApiKey, ttsGoogleApiKey, onboardingComplete). Server-owned, read-only: `_ttsEffective` (keyed by `languages[].code`), `_settingsSchema`. `LanguageEntry` also has optional `chatDeck` and `readerDeck`. Removed in schema 3: defaultDeck. Removed in schema 2: targetLanguage, customLanguages, ankiTtsLocaleByLanguage, ttsProviderByLanguage, ttsVoicesByProviderLanguage, ttsOpenaiApiKey.
- `DEFAULT_SETTINGS` -- Derived from `shared/defaults/settings.json` (the single source, also read by the Python backends); cast to `Settings` because the JSON's literal types are wider
- `FieldMapping` -- Maps card data fields to Anki note type field names
- `ModelOption` -- `{ value, label }` for model selector UI
- `MODEL_REGISTRY` / `ModelInfo` / `ModelCapability` -- the model registry from `shared/data/models.json`: per model `{ id, name, capabilities (text|json|vision), maxOutputTokens, pricing | null, reasoning? }`. `reasoning` (optional, server-only) is OpenRouter's `reasoning` object sent with every request to that model, e.g. `{ "effort": "low" }`; thinking tokens bill as output. The Python backends load the same file (`services/models.py`).
- `DEFAULT_TEXT_MODEL` / `DEFAULT_VISION_MODEL` -- registry-named defaults (the only place default model ids live)
- `modelOptions(capability)` -- registry models as `ModelOption[]`; `OPENROUTER_MODELS` is `modelOptions('text')`
- `MODEL_PRICING` -- `Record<string, { input, output }>` per-million-token USD pricing, derived from the registry (the bundled fallback; the client shows `pricingFor`, which prefers the server's live prices)
- `ModelPricesResponse` -- `GET /api/models/prices`: `{ prices: Record<id, { input, output }>, updatedAt: number | null }`
- `computeCost(usage)` -- USD cost from TokenUsage: server-reported `cost` when present, else registry pricing (0 if unknown)
- `UsageTotals` / `UsageSummary` -- `GET /api/session/usage` is `{today, lifetime}` (today = server-local calendar day); `totalCachedInputTokens` is the cached part of `totalInputTokens`
- `TtsEffective` -- per-language result of the server's TTS provider resolution (`Settings._ttsEffective`): provider, providerName, `pricePerChar` (USD per character, null when unpriced; drives up-front audio estimates), voiceCount, source, locale, sample
- `UsageSeriesResponse` -- `/api/usage/series`; buckets/totals carry `unpricedCount` and `cachedInputTokens`, breakdown rows carry `meter` (`ai`|`tts`) and `unpricedCount`

## Graded Reader

- `StoryLevel` / `STORY_LEVELS` -- CEFR `A1`..`C2`; grammar and register, independent of `targetKnownPct`
- `STORY_LENGTHS`, `STORY_KNOWN_PCT_MIN`/`MAX` (70/98), `STORY_TARGET_WORDS_MAX` (10) -- from `shared/data/limits.json` (`story`, `input`). `STORY_LENGTHS` and `STORY_LEVELS` stay literal for their union types; `client/src/lib/sharedLimits.test.ts` fails if they differ from the JSON
- `StoryRequest` -- `{ deck, lengthWords: StoryLength (80|150|300), targetKnownPct?, level?, topic?, targetWords? }` for `POST /api/reader/story` (validated, 400 before any AI call); `deck` is the deck in use, known words come from its top-level deck
- `TextStory` -- a story Text's `story` field: `{ lengthWords, targetKnownPct, level, topic?, targetWords?, newWords: StoryNewWord[] }` (`StoryNewWord` = `{ word, gloss }`; decided by code at generation, the model only supplies glosses, `gloss` is `''` when it gave none). The story's paragraphs are its one page, blank-line separated; each fits one TTS clip (at most 500 chars)
- `TextKind` -- `'notes' | 'pdf' | 'story'` (the keys of `shared/data/text-kinds.json`); `TEXT_KIND_RULES` / `TextKindRules` -- `{ addPages, editPages, movePages, deletePages, retakePhotos, scanPages }` per kind (the server enforces the same file)
- `TextHead` -- `{ id, language (code; never a deck), title, kind, lastPageId (page shown last, null = first), createdAt, updatedAt, titleTranslation? (story), story?: TextStory, pdf?: TextPdf }`; `TextPdf` = `{ fileName, fileHash (SHA-256), textLayer, hasFile }`
- `Text` -- the Reader's one saved thing: `TextHead & { pages: TextPage[] (reading order), marks: WordMark[], recordings: Recording[] }`. `GET` returns it whole; every change returns only what changed
- `TextPage` -- `{ id (stable), content: string | null (null = not read yet), origin: PageOrigin, revision (+1 per content change), hasImage (photo kept), translation: PageTranslation | null (the saved English while the page is unchanged) }`; `PageTranslation` = `{ sentences, translations }`; `SavePageTranslationRequest` = `PageTranslation & { revision }` (the revision translated; 409 when stale); `TitleSuggestionResponse` = `{ title, usage? }`; `PageOrigin` = `'paste' | 'photo' | 'pdf' | 'story'`
- `WordMark` -- `{ surface (lowercased), state: WordMarkState }`; `WordMarkState` = `'lookedUp' | 'added'` (only upgrades)
- `Recording` -- `{ id, kind: RecordingKind, label, mime, durationMs, segments: RecordingSegment[], createdAt }`; `RecordingKind` = `'self' | 'native' | 'upload' | 'tts'` (tts is server-made only); `RecordingSegment` = `{ pageId, pageRevision (when recorded), startMs | null }`. A clip names its pages explicitly; pages added later are not covered
- `TextSummary` -- `{ id, language, title, kind, pageCount, readPages, recordingCount, level? (story), createdAt, updatedAt }`, the library row (`TextsListResponse { texts }`)
- Requests and responses: `TextResponse { text: Text }`, `TextHeadResponse { text: TextHead }`, `CreatePasteRequest { kind: 'notes', language, content, title? }`, `UpdateTextRequest { title?, lastPageId? }`, `PageAfter` (`string | null`), `AddPagesRequest { contents, after? }` -> `AddPagesResponse { pages }`, `UpdatePageRequest { content?, after? }` -> `PageResponse { page }`, `ReadPagesRequest { pageIds?, estimateOnly?, confirmedCalls? }` (`estimateOnly` answers `{ plannedCalls }`), `PutMarkRequest { surface, state }` -> `MarkResponse { mark }`, `UpdateRecordingRequest { label?, segments? }`, `RecordingResponse { recording }`
- `MAX_TRANSLATE_BATCH_SENTENCES` (50) -- from `shared/data/limits.json` `input.translateSentences`, which the servers read too
- `READ_JOB_MAX_PAGES` (50), `PAGES_PER_ADD_MAX` (30), `RECORDING_LABEL_MAX_CHARS` (80) -- from `shared/data/limits.json` (`reader`), which the servers read too
- `ComprehensibilityResponse` gained `nameSurfaces: string[]` (names and user-marked words: neither known nor new; `total` / `knownCount` exclude them). New `SetNameRequest` / `SetNameResponse` for `PUT /api/reader/names`.
- `ComprehensibilityRequest` gained `glosses?: StoryNewWord[]` (a story's glosses); `ComprehensibilityResponse` gained `newWords: StoryNewWord[]` (the code-decided new words, one per dictionary form; the story header count and chips read it) and `unknownSurfaces` now means "surfaces not studied" (highlights). Language files (`shared/languages/*.json`) gained `knownSuffixes: string[]` (inflectional, forward only) and `derivedSuffixes: string[]` (both directions); see `DOCS/api-contract.md`; both `[]` for es-MX, ta-IN, kmr.

## Request Types

- `CreateNoteRequest` -- `{ deckName, modelName, fields, tags? }`
- `RelemmatizeRequest` / `RelemmatizeResponse` -- Re-check dictionary form with context
- `ShortenSentenceRequest` / `ShortenSentenceResponse` -- `POST /api/chat/shorten`: re-make a card's shortened sentence (`previous`, `note` optional)

## PDF-to-Cards

- `PdfContentType` -- `'vocab' | 'passage' | 'glossary' | 'exercise' | 'prose'`
- `PdfFontProfile` -- `{ sizePt, bold, indentPt, columns }` — layout cues for scout classification
- `PdfSection` -- structural: `{ id, heading, pageStart, pageEnd, bodySnippet, fontProfile }`. Produced by `client/src/lib/pdf.ts` from pdfjs.
- `ScoutedSection` -- `PdfSection` plus `{ contentType, suggestedTags, worthExtracting, confidence, relatedTo[] }`. LLM scout adds semantic fields and links related sections.
- `PdfChapter` -- `{ id, title, pageStart, pageEnd, sectionIds[] }`. Groups sections for the chapter picker UI. Built from bookmark tree or top-level headings.
- `PdfScoutRequest` / `PdfScoutResponse` -- shape of `/api/pdf/scout`
- `PdfExtractRequest` -- `{ primary, supporting[], tags, deck? }`. Client resolves `relatedTo` into `supporting` before calling.

## Photo Cloze

Two-stage pipeline for creating cloze cards from textbook exercise photos.

- `PhotoClozeTranscribeResponse` -- `{ transcription, usage? }`. Vision model output: structured plain text of the exercise.
- `ClozeBlankCategory` -- `'verb' | 'noun' | 'preposition' | 'article' | 'pronoun' | 'conjunction' | 'other'`
- `ClozeBlank` -- `{ answer, hint, category }`. One blank in a cloze sentence. `hint` renders as `{{cN::answer::hint}}` in Anki when non-null.
- `ClozeItem` -- `{ itemNumber, sentence, blanks[], translation, confidence, contextPreamble }`. Blanks marked `__1__`, `__2__`, ... in `sentence`.
- `PhotoClozeExtractResponse` -- `{ items: ClozeItem[], unsupported?, usage? }`. `unsupported` lists exercise items that couldn't become cloze cards (e.g. free-form questions).

## Other

- `TokenUsage` -- Token counts (inputTokens, optional cachedInputTokens, outputTokens) + provider + model. Server-produced usage (from the metered gateway) also carries optional `cost` (USD, `null` when unpriced) and `priced` (`false` = model not in pricing data and provider reported no cost; clients show "—", never $0).
- `ApiTokenResponse` -- `{ token }`, from `/api/auth/token` (loopback peers only)
