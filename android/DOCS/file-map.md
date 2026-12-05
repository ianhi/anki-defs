# android/ file map

| Path                                                        | Purpose                                                                    |
| ----------------------------------------------------------- | -------------------------------------------------------------------------- |
| `settings.gradle.kts`, `build.gradle.kts`                   | Gradle project (`:app`, `:core`), plugin aliases only                      |
| `route-status.json` | Contract routes Kotlin does not register: `excluded` (reason) and `pending` (only shrinks; `frozen` at parity) |
| `gradle/libs.versions.toml`                                 | Version catalog: AGP, Kotlin, Ktor, OkHttp, serialization, SQLite, JUnit   |
| `gradle/wrapper/`, `gradlew`, `gradlew.bat`                 | Gradle 9.6.0 wrapper                                                       |
| `gradle.properties`                                         | Daemon heap caps (`-Xmx2g`, Kotlin `-Xmx1g`)                               |
| `local.properties` (untracked)                              | `sdk.dir`                                                                  |
| `core/build.gradle.kts`                                     | Pure-JVM backend module; tests get `defs.sharedDir` / `defs.repoRoot`      |
| `core/src/main/kotlin/com/ianhuntisaak/defs/core/`          | Backend logic (package layout in `PLANNING/android-app.md`)                |
| `core/.../core/Backend.kt` | The composition root: `Platform` (what the host supplies: assets, data dir, `SecretStore`, `AnkiTransport`, `Clock`) and `Backend.open`, which builds every service once (settings, database, usage log, breaker, gateway, prompts, languages, engine). The app and the scenario harness both use it |
| `core/.../core/shared/AssetSource.kt` | Read-only bundled files (`shared/…`, `web/…`); listing for the language files (the directory-backed sources are in the test source set) |
| `core/.../core/shared/SharedFiles.kt` | The immutable snapshot of `shared/` (prompts, models, languages, raw data texts), loaded once through `AssetSource` |
| `core/.../core/shared/Prompts.kt` | `PromptKey`, `PromptTemplate`, `PromptVariables` |
| `core/.../core/shared/Languages.kt` | Typed `LanguageDefinition` and `fileLanguage` (file-backed, settings-free) |
| `core/.../core/language/{LanguageResolver,GeneratedLanguage}.kt` | `LanguageResolver` (code or deck to `LanguageDefinition`: file, custom, generated; `available()` for `/api/anki/languages`), `languageRootDecks`, `generatedLanguage` |
| `core/.../core/prompts/PromptBuilder.kt` | `PromptBuilder` over the shared templates: rendering and the per-feature prompts (system prompts, relemmatize, shorten, lemmatize batch, graded story, Reader, translate, distractors); pure, takes an explicit `LanguageDefinition` |
| `core/.../core/prompts/ChatPrompts.kt` | `selectPrompt`: classifies a chat input and builds its user message |
| `core/.../core/prompts/DocumentPrompts.kt` | Photo, cloze and PDF prompts as `PromptBuilder` extensions |
| `core/.../core/prompts/PromptTypes.kt` | `PromptPair`, `SystemPrompts`, `ChatMode`, `PromptSelection`, `LemmaForm`, `WordDefinition`, `StoryRequest` |
| `core/.../core/prompts/Substitution.kt` | `{{placeholder}}` filling and `renderSystem` (language and shared substitutions) |
| `core/.../core/prompts/SpacedJson.kt` | `toIndentedJson` / `toSpacedJson`: the JSON text the spec fixes (two-space indent or `", "` separators, `": "`, non-ASCII as is) for the PDF scout outline and its size limit |
| `core/.../core/shared/Models.kt` | `ModelRegistry`, `ModelInfo`, `ModelCapability`, capability guard (`ModelCapabilityError`, a 400) |
| `core/.../core/shared/ModelPrices.kt` | Live-over-registry per-model prices; unpriced is null |
| `core/.../core/server/WebApp.kt` | `buildServer(ServerDeps)`: the one app builder (errors, routes, SPA last); `ServerDeps` = platform name, client assets, the `Backend`, the `ApiToken`; installs the guard |
| `core/.../core/server/RequestGuard.kt` | `RequestGuard` (token on every request under `/api`, constant-time; Host, Origin, `Sec-Fetch-Site`), `requestGuardPlugin` (preflight, CORS), `hostFromHeader`/`originHostname`/`checkPreflight` (fixtures) |
| `core/.../core/server/LogRedaction.kt` | `redactSecrets` (reference `log_redaction.redact`): keys and bearer tokens out of a log line that interpolates text the app did not write |
| `core/.../core/server/ApiToken.kt` | `ApiToken` value class (redacted `toString`), `loadOrCreate` from the `SecretStore` (32 random bytes, URL-safe base64) |
| `core/src/test/.../core/server/RequestGuardTest.kt` | what the guard must refuse: no token, wrong cookie, foreign Host/Origin, cross-site; preflight; CORS echo |
| `core/src/test/.../core/server/TestBackend.kt` | `testBackend`/`testDeps`, `TEST_TOKEN`, `authorizedClient()` (bearer + Host on every request): route tests run on `Backend.open` (temp dir, in-memory secrets, a provider that fails on any paid call) |
| `core/.../core/ClientError.kt` | `ClientError(status, message)`: an error answer thrown from any layer (no HTTP types, so `shared/` can subclass it) |
| `core/.../core/WireNames.kt` | `serialName()`: an enum constant's `@SerialName`, the one spelling behind each `wire` property |
| `core/.../core/server/Errors.kt` | `respondJson`, `respondError`, the `Success` body |
| `core/.../core/server/FailureEvents.kt` | `reportingFailures`: a stream job's provider, missing-key or storage failure as one `error` event (PDF extract, story, page reading, photo cards); a breaker trip propagates |
| `core/.../core/server/Sse.kt` | `respondEventStream`/`toFrames`, `respondSseRefusal` (a refusal before any work as a one-event stream): a `Flow<ServerEvent>` as SSE (heartbeat, lifetime cap from `limits.json` `stream`, the breaker trip as `circuit_open`; one of the two places `AiCircuitTripped` is handled); the 429 handler is in `WebApp.kt` |
| `core/.../core/server/ServerEvent.kt` | `ServerEvent` sealed interface (the stream events of `shared/events.ts` the ported routes send; `done` carries the comprehensibility answer or null), `TokenUsage`, `CacheCheck`, `Comprehensibility`, `frame()` |
| `core/.../core/InputLimits.kt` | `tooLarge`/`tooLargeMessage`: the 400 for an input over its limit, before any AI call (reference `_limits.too_large`) |
| `core/.../core/server/routes/{Chat,ChatStream}.kt` | `/api/chat/{stream,shorten,distractors,relemmatize}`; `ChatStream` is the stream's pipeline (duplicate check, one call, one repair at most) |
| `core/.../core/server/routes/AiFailures.kt` | `attempt` (a paid call's failure as a value, for the stream), `aiCall` (the same as a `ClientError` with the route's status; a missing key is a 500) and `paidCall` (the provider's own status, a network failure a 500 with the route's wording; photo, title suggestion, PDF scout) |
| `core/.../core/ai/{JsonHeal,Relemmatize,Shorten,Distractors,Lemmatize,AiErrorText}.kt` | The feature calls over `Ai` (typed outcomes; `lemmatizeBatch` raises `MalformedLemmaReply` rather than guess), the one JSON repair call, and `AiRequestException.userMessage()` |
| `core/.../core/ai/CardReplies.kt` | `Ai.cardsFromReply`: a card reply parsed, repaired once (with the job's plan when it has one) and validated; shared by `ChatStream` and `PdfExtraction` (reference `parse_cards_with_healing`) |
| `core/.../core/anki/WordLookups.kt` | `AnkiEngine.searchWords`: the free parallel duplicate check, shared by `ChatStream` and `PdfExtraction` (reference `check_words_parallel`) |
| `core/.../core/pdf/{PlannedCalls,PdfScout,PdfExtraction}.kt` | PDF area (reference `routes/pdf.py`): `plannedCalls` (fixture `pdf/planned_calls.json`, `ExtractableType`), `PdfScout` (one call and one repair; the client's section objects echoed with a `SectionClassification` added), `PdfExtraction` (sequential job under one `workPlan`, every call and repair carries it; usage, `card_preview` with tags, `skipped`, `done`) |
| `core/.../core/server/routes/{Pdf,Confirmation}.kt` | `/api/pdf/{scout,extract}` (refusals as SSE errors, `estimateOnly`, the 409 gate); `requireConfirmation`, the reusable estimate-and-confirm gate for bulk paid jobs (reference `require_confirmation`) |
| `core/.../core/ai/{TextTitle,TranslatePassage}.kt` | `suggestTextTitle` (cheap model, `cleanTitle`) and `translatePassage` (one call, one repair at most, `TranslationOutcome`) |
| `core/.../core/server/routes/Photo.kt`, `core/.../core/ai/PhotoCalls.kt`, `core/.../core/cards/{PhotoCards,CardStream}.kt` | Photo area (reference `routes/photo.py`): extract and cloze-transcribe (one vision call per tap), cloze-extract (one call, one repair), generate (SSE job under one `workPlan`, `estimateOnly` and the 409 gate); `CardStream` is the card step PDF extraction shares; `readPhotos` (in `TextInputs.kt`) is the one photo upload reader |
| `core/.../core/reader/PageReading.kt` | `POST /api/reader/texts/{text_id}/read`: one vision call per unread photo page under one plan; pages another job is reading are skipped (reference `routes/texts.read_pages`) |
| `core/.../core/language/Particles.kt` | `LanguageDefinition.withoutLeadingParticle` (reference `strip_article`, fixture `_helpers/strip_article.json`) |
| `core/.../core/server/routes/{Prompts,Translate}.kt` | `/api/prompts/preview` (free) and `/api/translate/passage`; `/api/reader/texts/{text_id}/title-suggestion` is in `Texts.kt` |
| `core/.../core/server/routes/Common.kt` | `/api/health`, `/api/platform` |
| `core/.../core/server/routes/Anki.kt` | every `/api/anki/*` route except `comprehensibility` (`Comprehensibility.kt`); `merge-templates` makes one paid text call (`Ai.mergeTemplates` in `ai/TemplateMerge.kt`, fence stripping included; 500 on failure); `POST /notes` makes a multiple-choice cloze's one paid distractor call before writing the note (502 on failure) and adds audio when TTS is on |
| `core/.../core/server/RequestBody.kt` | `receiveJson<T>()`: a request body decoded once into a typed model (empty body is `{}`, malformed is a 400) |
| `core/.../core/server/routes/Settings.kt` | `GET`/`PUT /api/settings`: masked keys, no `apiToken`, `_keyringAvailable`/`_insecureStorageConsent`, `_ttsEffective` (from `Speech.effective`) |
| `core/.../core/server/routes/Session.kt` | `/api/session*`: state, cards, pending queue and promote, clear, history, usage totals and reset |
| `core/.../core/server/routes/{Texts,TextInputs,Names}.kt` | `/api/reader/texts*` (library, pages, page photos, translation, marks, recordings, the PDF file) and `PUT /api/reader/names`; `POST .../read` and `.../title-suggestion` (paid) stay pending. `TextInputs` turns JSON values and form fields into typed values or the Python 400s; stored files are served with byte ranges |
| `core/.../core/server/{Multipart,ByteRange}.kt` | `receiveForm` reads a multipart body (each file capped at its limit + 1 byte), `MultipartForm`; `ByteRange` parses a `Range` header |
| `core/.../core/reader/ReaderLimits.kt` | The Reader's input caps, a flat view built from `Limits` (`input` and `reader` sections) |
| `core/.../core/shared/Limits.kt` | `Limits`: `shared/data/limits.json` parsed once into typed sections (`SharedFiles.limits`): `aiBreaker`, `ai`, `chat`, `wordCache`, `session`, `stream`, `input`, `reader`, `story`, `pdf`; the one parser, handed section by section to Gateway, OpenRouter, WordCache, PromptBuilder, the routes |
| `core/.../core/server/routes/Usage.kt` | `/api/ai/circuit`, `/api/ai/circuit/reset`, `/api/usage/series`, `/api/models/prices` |
| `core/.../core/db/UsageDashboard.kt` | `UsageRange`, `UsageDashboard` and `UsageLog.dashboard(range)` (the series, breakdown and totals of one range) |
| `core/.../core/anki/AnkiTransport.kt` | `AnkiTransport` interface (matches the Python protocol), typed `NoteInfo`/`NoteField`, `AnkiUnavailable` |
| `core/.../core/anki/NoteTypeStore.kt` | `NoteTypeStore`, `ModelSnapshot`, `CardTemplate` |
| `core/.../core/anki/AnkiEngine.kt` | `AnkiEngine` (reference `anki_engine.py`): reads, `searchWord` (duplicate check: exact, then cached lemma or inflectional stem; offline fallback), `knownWords`, `status` (free word-cache refresh), `createCard` (ensures the note type, builds fields, adds audio through its `AudioClips` when TTS is on), note-type checks. Blocking: call on `Dispatchers.IO` |
| `core/.../core/anki/NoteTypeSync.kt` | `NoteTypeSync` (reference `note_type_sync.py`): `ensure`, `pendingMigrations`, `templateIssues`, `updateTemplates` (sealed `TemplateUpdate`) and their typed results |
| `core/.../core/anki/SpeechLocale.kt` | `LanguageSettings.ttsLocale` (reference `tts.resolve_locale`) |
| `core/.../core/tts/Tts.kt` | The pure TTS rules (reference `tts.py`, fixtures `tts/*`): `entryFor` (exact then base code), `voicesFor`, `pickVoice` (SHA-256 of the seed), `spokenText`, `resolveLocale`/`speechLocale` |
| `core/.../core/tts/{TtsProviderId,SpeechRequest,GoogleVoices}.kt` | `TtsProviderId`, `SpeechRequest` (what the gateway sends) and `GoogleVoice`, `SpeechVoice` + `GoogleVoice.toSpeechVoice` (tier and gender mapping) |
| `core/.../core/tts/ProviderCatalog.kt` | `TtsProviders`: the provider list from `shared/data/tts-providers.json` (OpenRouter's model options from `tts-models.json`), `route` (which provider speaks a language, or the browser voice and why), `effective` (the `_ttsEffective` summary); Google and OpenRouter are available, KurdishTTS and MMS are listed but not |
| `core/.../core/tts/Speech.kt` | `Speech`: the dispatcher over the gateway: `speak` (the chat speaker, refusals are 400s before any call), `synthesizeCached` (cache first, one paid synthesis per clip, per-clip lock), `check`, `voices`, and `forNote` (card audio, best effort, a breaker trip propagates); `audioFilename` |
| `core/.../core/tts/SpeechCache.kt` | `SpeechCache` (clips under `<dataDir>/tts-cache/`, least-recently-used eviction) and `KeyedMutex` |
| `core/.../core/tts/providers/` | `SpeechTransport` (only `Gateway` may use the package) and `HttpSpeech` (OpenRouter `audio/speech`, Google text:synthesize and voices; one request each, through `ai/providers/OneShotHttp`) |
| `core/.../core/server/routes/Tts.kt` | `/api/tts/{check,providers,voices,speak}`: only `speak` is paid, one synthesis per request, none when the clip is cached |
| `core/.../core/anki/WordCache.kt` | `WordCache`: the duplicate set per top-level deck (5-minute refresh, persisted in `WordCacheStore`) and the studied set per language, both with the cached lemmas of their headwords; `DeckIndexer`, the paid index step only the comprehensibility route passes to `refresh` |
| `core/.../core/reader/GradedStory.kt` | `promptWords`, `splitParagraph` (code point cuts at sentence ends), `cleanStory` (`StoryReading`), `codeNewWords` |
| `core/.../core/ai/GradedStory.kt` | `Ai.gradedStory`: one call, at most one repair (`StoryCompletion`) |
| `core/.../core/server/routes/Story.kt` | `POST /api/reader/story`: `readStoryRequest` (400 messages), then known-word read, then one paid call; saves a `story` Text |
| `core/.../core/server/routes/Comprehensibility.kt` | `POST /api/anki/comprehensibility`: `ComprehensibilityRequest` (lenient parsing), `ComprehensibilityCheck` (free `cache_check`, at most one lemmatize job, `done` with the answer; the opt-in deck index build) |
| `core/.../core/reader/KnownCheck.kt` | `Matcher` (known by exact match or a language's suffixes), `graphemeCount`, `usableSuffixes`, `classify` (known / new / pending / name), `newWords` (reference `known_check.py`). The duplicate check uses `Matcher` with inflectional suffixes only |
| `core/.../core/reader/LemmaIndex.kt` | `LemmaIndex` (reference `lemma_index.py`): the passage lemmatize (cache first, `PassageTooLarge` before any call) and the deck build (size gate, failure backoff, `DeckIndexStatus`), chunks under one work plan; `CachedLemmas`, the free read (implemented by `LanguageLexicon`); `LanguageLemmas`, one language's lemmas and names for a request |
| `core/.../core/anki/Headwords.kt` | Matches `headwords.py`: headword fields, deck scopes and search builders (the only place Anki search syntax may be built), `tokenize`, `sentenceForms`, `knownVocabulary` |
| `core/.../core/cost/Meter.kt` | `Meter` (`Ai`/`Tts`, `wire` form): the one meter enum for the breaker, usage rows and the gateway |
| `core/.../core/db/` | `Database` (one connection behind a Mutex, `read`/`write`), repositories `SessionCards`, `UsageLog`, `WordCacheStore`, `LanguageLexicon` over `shared/schema/*.sql` (reference `session.py`); `Sql.kt` statement helpers, `AppMeta.kt` the `app_meta` facts |
| `core/.../core/db/StorageError.kt` | `StorageError` (a database failure; routes answer 500 "Storage error") and `DriverErrors`, the host's translation of the driver's exception (`AndroidDriverErrors` in `DefsApp.kt`; `JvmDriverErrors` in tests) |
| `core/.../core/db/TextsStore.kt`, `TextRows.kt`, `TextFiles.kt` | The Reader's Texts (reference `texts_store.py`, `text_files.py`; legacy migrations excluded): `TextsStore` writes rows and the uploads they name in one locked write and removes files no row names afterwards; `TextRows.kt` row mappers and fractional page order; `TextFiles` content-addressed files under `<dataDir>/files/`, sniffers, `FileRef` |
| `core/.../core/reader/` | Typed Reader models (`Text`, `TextHead`, `TextPage`, `Recording`, `WordMark`, `TextSummary`, kinds), `autoTitle`, `text-kinds.json` rules |
| `core/.../core/cost/AiCircuit.kt` | `AiCircuit`: the breaker (storm windows, hourly latch, work plans, TTS windows and character budget, seeding, status, reset); injected `Clock`, one lock |
| `core/.../core/cost/AiCircuitTripped.kt` | sealed `AiCircuitTripped` (`WindowExceeded`, `PlanRefused`, `PlanExhausted`, outside `RuntimeException`) and its `CircuitNotice` payload |
| `core/.../core/cost/AiBreakerLimits.kt` | typed `aiBreaker` limits of `limits.json`, `Window`, `Cooldown` (a section of `Limits`) |
| `core/.../core/cost/{Plan,BreakerStatus,SlidingLog}.kt` | `Plan` + `padded`; `BreakerStatus` + `SeedRow`; the timestamp log the windows count over |
| `core/.../core/settings/Settings.kt` | `Settings` (merged, typed), `SettingsPatch` (a client update and the stored file's shape), `mergeSettings` (defaults < stored < secrets) |
| `core/.../core/settings/SettingsService.kt` | `SettingsService`: suspending `settings()`/`save()` on `Dispatchers.IO` under one lock, decrypted secrets cached until a save; secrets only to `SecretStore` (reference `settings_core.py`) |
| `core/.../core/settings/SettingsJson.kt` | The one settings `Json` (unknown keys ignored, defaults not written) |
| `core/.../core/settings/SettingsStore.kt` | `SettingsStore`, `SecretStore` interfaces; `JsonFileSettingsStore` (atomic write) |
| `core/.../core/settings/SettingsAiConfig.kt` | `SettingsAiConfig`: the gateway's `AiConfig` over the settings (chosen models, saved OpenRouter key) |
| `core/.../core/settings/SettingsFields.kt` | `SettingsFields` (parsed `settings-fields.json`: masking, strip server-owned/masked, `parseUpdate`), `SecretField` |
| `core/.../core/settings/{StoryLimits,TtsVoiceCatalog}.kt` | Typed `limits.json` story section and `tts-models.json` voices, passed in by the caller |
| `core/.../core/settings/{LanguageConfig,LanguageNormalization,LanguageSettings}.kt` | Language entries, `normalizeLanguages`, `mapLanguageDecks`, and the settings-only language rules (`codeForDeck`, `primaryCode`, ...) |
| `core/.../core/cost/Gateway.kt` | `Gateway`: the only path to a paid provider (cancel check, model and key checks, breaker seed + `recordAndCheck`, provider call, usage recorded once; steps 5-6 in `NonCancellable`) for completions and for `synthesizeSpeech` (tts meter, units = code points, cost = characters x model price or unpriced); free Google voice list; stale-price refresh |
| `core/.../core/cost/{CallSpec,AiConfig,Usage}.kt` | `CallSpec`/`Capability`/`Completion`; `AiConfig` (one `AiSettings` read per call: model choice + `ApiKey`, implemented by settings); `Usage`, `normalizeUsage`, `priceTokens`, `UsageAccumulator` |
| `core/.../core/ai/Ai.kt` | `Ai`: JSON and text completions over the gateway |
| `core/.../core/ai/AiRequestException.kt` | `Rejected(status, detail)` / `Unreachable` provider failures |
| `core/.../core/ai/providers/` | `CompletionProvider` (only `Gateway` may use the package), `OpenRouterProvider`, `OneShotHttp` (the one OkHttp client: no retries or redirects, shared with `tts/providers`), `OpenRouterWire` (typed payload and reply) |
| `core/.../core/cards/ModelJson.kt` | `parseModelJson` (one fence dropped, sealed `Valid`/`Malformed`) and `parseModelJsonHealing`: the one-repair seam, the paid call is the caller's `heal` lambda |
| `core/.../core/cards/{ValidatedCard,CardValidation,CardExtraction,CardPreviews}.kt` | Card extraction (reference `card_extraction.py`): `validateCardResponses` to `ValidatedCard` (`Finding`, `Shortening`), `splitNotFound`, `withTextbookDefinitions`, `applySpellingCorrection`, `buildCardPreviews` to wire `CardPreview` |
| `core/.../core/text/RegexClasses.kt` | `textRegex` and the spec's regex classes spelled out (`SPACE_CLASS`, `DIGIT_CLASS`, `WORD_END`): the same meaning on the JVM and Android's ICU engine |
| `core/.../core/anki/NoteTypes.kt` | `CardType`, `NoteTypeCatalog` (`note-types.json`), `render` to `RenderedNoteType`, `templateVersion`, `toAnkiLocale` (reference `note_types.py`) |
| `core/.../core/anki/CardFields.kt` | `NoteContent.cardFields`, `clozeText`, `embedAudioFields` (`speak` lambda is where TTS plugs in) |
| `core/.../core/text/TextRules.kt` | The spec's text rules as `String` extensions: `foldCase`, `trimSpace`, `splitLines`, `wordCount`, `codePointLength`, `isSpaceCodePoint`/`isMarkCodePoint`/`isViramaCodePoint`, read from `resources/defs/unicode-text.json` (the table also holds the HTML5 named references, the mark categories and viramas) |
| `core/.../core/text/HtmlEntities.kt` | `String.unescapeHtml`: every HTML5 character reference |
| `core/.../core/text/CodePointOrder.kt` | `CodePointOrder`: Python's code-point sort order |
| `core/.../core/text/DeckNames.kt` | `DECK_SEPARATOR` and `rootDeck` (the top-level deck of a name) |
| `core/.../core/text/JsonValues.kt` | `JsonElement?.stringOrNull()`/`numberOrNull()`: a JSON string or number, else null |
| `core/src/main/resources/defs/unicode-text.json` | Generated by `scripts/unicode-text-table.py` (never edit by hand) |
| `core/src/test/kotlin/com/ianhuntisaak/defs/core/` | JVM tests (`server/WebAppTest`, `server/AnkiRoutesTest`, `anki/FakeTransport` with `testEngine`, `anki/{AnkiEngine,NoteTypeSync,WordCache}Test`) |
| `core/src/test/kotlin/.../core/scenarios/` | Route-scenario harness (`shared/conformance/routes/`): `Scenario.kt` typed model, `Expected.kt` matchers (sealed), `Matching.kt` (`mismatches`, `parseEventStream`), `ScenarioFiles.kt` strict loading + `$fixture` references, `PendingRoutes.kt` (scenarios touching routes pending in `route-status.json` are skipped), `ScenarioWorld.kt` (fake collection, scripted provider, temp data dir, fresh breaker; `serverDeps()` is where route tasks add dependencies), `ScenarioRunner.kt` (`runScenario` via `testApplication`), `Variables.kt` (`capture` and `{{name}}`), `ScenarioTest.kt`, `HarnessTest.kt` |
| `core/src/test/kotlin/.../core/{cost/ScriptedProvider,settings/InMemorySecretStore}.kt` | Shared test doubles: a provider that answers from a script and records requests; a map-backed `SecretStore` |
| `core/src/test/kotlin/.../core/conformance/` | Conformance runner: every `shared/conformance` fixture against the Kotlin ports (`shared/DOCS/conformance.md`) |
| `core/src/test/resources/conformance-pending.json` | Functions with fixtures but no port yet; only shrinks, `frozen` at parity |
| `core/src/test/kotlin/.../core/enforcement/` | `RouteParityTest` (routes = contract − `route-status.json`), `EnforcementTest` + `SourceRules` (gateway-only providers, okhttp only in providers, no broad catch, breaker caught only in `Sse.kt`/`WebApp.kt`, search syntax only in `Headwords.kt`) |
| `app/build.gradle.kts` | Android app; depends on `:core`; `buildClient` (npm, incremental) + `stageAssets` copy `shared/{prompts,languages,defaults,data,schema}` → `assets/shared/`, `client/dist` → `assets/web/` (generated, nothing in `src/`) |
| `app/src/main/AndroidManifest.xml` | `INTERNET`, `DefsApp`, one launcher activity, label "Defs" |
| `app/src/main/kotlin/com/ianhuntisaak/defs/DefsApp.kt` | Application: opens the `Backend` (data in `files/anki-defs/`) and starts Ktor CIO on `127.0.0.1:28737` (fixed port; error state on bind, bundle or database failure) |
| `app/src/main/kotlin/com/ianhuntisaak/defs/KeystoreSecretStore.kt` | `SecretStore`: AES-256-GCM key in AndroidKeyStore, IV + ciphertext in private SharedPreferences; an undecryptable secret reads as unset (field name logged only) |
| `app/src/main/kotlin/com/ianhuntisaak/defs/CacheFiles.kt` | `cacheFileUri`: the app's one FileProvider (`<id>.files`, `res/xml/file_paths.xml`), lending cache files to AnkiDroid (card media) and the camera (photos) |
| `app/src/main/kotlin/com/ianhuntisaak/defs/MainActivity.kt` | WebView host: splash until `/api/health` (≤15 s), insets, Back (`goBack`/`moveTaskToBack`), renderer recovery ≤1/min, `window.confirm` as a native dialog, the microphone for our origin only (`RECORD_AUDIO` asked on first use; `MODIFY_AUDIO_SETTINGS` is what lets the WebView open it), `onShowFileChooser` (system picker, or the camera for `capture`, writing to a cache file lent through `CacheFiles.kt`; one chooser at a time, answered once) |
| `app/src/main/kotlin/com/ianhuntisaak/defs/AndroidAssetSource.kt` | `AssetSource` over APK assets |
| `app/src/main/kotlin/com/ianhuntisaak/defs/AnkiDroidContract.kt` | AnkiDroid provider authority, permission, URIs, columns |
| `app/src/main/kotlin/com/ianhuntisaak/defs/AnkiDroidTransport.kt` | `AnkiTransport` over the provider: reads (`findNotes`, `notesInfo`, note types and templates) and `deckNames`/`isConnected`, notes and media writes (`addNote`, `storeMedia` via the FileProvider), note types (`createModel`, `addFields`, `writeTemplatesAndCss`) and `sync` |
| `app/src/main/res/xml/network_security_config.xml` | Cleartext only to `127.0.0.1` |
| `app/src/main/res/xml/file_paths.xml` | FileProvider paths: `cache/media-out/`, the staging area for `storeMedia` |
