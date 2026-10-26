# Client File Map

## Entry Points

- `src/main.tsx` -- React entry point, QueryClient config, scroll restoration fix
- `src/App.tsx` -- Main app component and layout. The screen comes from the router's `path` (`lib/router.ts`; `initRouter()` at mount); Settings, Help and History are router overlays. The header is the `ModeSwitch` segmented control (Chat | Reader | Bulk) plus compact utility icons (sync, history, help, settings); every mode change and Back goes through `navigate`, which asks `confirmLeave()` first. `App.navigation.test.tsx` covers Back, the browser Back, the leave guard and overlays
- `src/index.css` -- CSS entry with Tailwind v4 (`@theme` tokens, dark mode)
- `src/vite-env.d.ts` -- Vite client types (import.meta.env)

## Components (`src/components/`)

- `Chat.tsx` -- Primary chat interface, passes draft persistence to MessageInput
- `ModeSwitch.tsx` -- the labeled `Chat | Reader | Bulk` segmented control (`Button`s, `aria-pressed`); tapping the active non-Chat segment returns to Chat. Takes a `className`: on phones `App.tsx` puts it on its own full-width second header row (deck + icons on the first).
- `BulkHome.tsx` -- Bulk entry: three `OptionTiles` (Word list photo / Exercise photo / PDF), each a route under `/bulk/`.
- `ScreenBar.tsx` -- the one in-app Back: a bar under the header on every screen but Chat, "← Back" (router `up()`) and the screen's name.
- `ui/OptionTiles.tsx` -- equal-weight choice tiles shared by `ReaderHome` and `BulkHome`.
- `Reader.tsx` -- Thin composer (~215 lines) for Reader mode; logic lives in `reader/` (below). Reader mode v1 (tap-to-define). Paste a passage; renders tappable tokens via `lib/tokenize.ts` (`Intl.Segmenter`, BCP-47 locale from `resolveDeckLanguage`). Definition panel is always mounted (no layout shift) — bottom sheet on mobile, right sidebar on desktop. Streaming text + multi-card stack + error block + retry-with-context, abort-on-new-tap. Persists passage + reading state via Zustand `persist` (`READER_STORAGE_KEY`), plus `failedAttempts`: keys of paid auto-runs (translate, comprehensibility) that started without caching a result; a marked key never auto-runs on reload, the error box shows a Retry button instead. Added-word dotted underline derived from `useSessionCards`.
- `reader/` -- Reader pieces (same folder style as `settings/`, `pdf/`):
  - `readerStore.ts` -- persisted `useReaderStore` (passage, `loadTranscription`, mode, caches, `failedAttempts`, `currentStory` + `loadStory` (the caller navigates; which Reader screen shows is the route, `lib/router.ts`); any manual `setPassage` clears `currentStory`; `lookupHintSeen`, never reset: the one-time "Tap any word" line above the passage on phones), attempt-key builders, failed-run messages.
  - `useReaderTranslation.ts` -- paid auto-run translation effect with its brakes (`translationAttemptRef`, persisted marker, deferred `setTimeout(0)` start); returns mode, aligned translations, notice, retry.
  - `useComprehensibility.ts` -- paid auto-run deck-knowledge check (`comprehensibilityAttemptRef`, persisted marker, `useStreamingFetch`); never auto-confirms an index build. Sends the story's `glosses` (read through a ref, not a dependency) and caches the reply's `newWords`. The result is the server's code-decided known/new (studied cards only, suffix rules, lemma cache). `readerStore` persists at version 1 (v0 caches get `newWords` from their surfaces).
  - `useReaderLookup.ts` -- tap-to-define streaming, per-passage result cache, history, abort on new tap/close/unmount.
  - `ReaderPanel.tsx` -- definition side panel (desktop, always shown, hint in its header) / bottom sheet (phones: absent until the first lookup, then the Recent strip; header + definition while a word is open).
  - `SentenceView.tsx` -- tokens, sentence prose, inline/hold/parallel translation view. Hold conceals each English line (keeps its space); holding anywhere in the passage (`useHoldToReveal`: 400ms, 14px slop, the ending click swallowed) reveals them all; the passage is `select-none` in Hold. Parallel is one grid with a row per sentence (both sides keep one height); on phones it is a two-page pager that follows the finger (`touch-pan-y`, 14px axis lock, edge resistance, flick; clicks swallowed only 350ms after a swipe) with the English full size and contrast. `PinchTextSize`: a two-finger pinch on the passage sets the reading text size (`readerStore.textScale`, 0.75–2.5, remembered; all sizes inside are `em`, so the English scales with it; `touch-pan-y` stops the browser's page zoom there). `SentenceView.test.tsx` checks only that a hold or a swipe never becomes a (paid) word tap.
  - `ReaderControls.tsx` -- translation-mode and highlight-unknown toggles (the % comes from `lib/knownShare.ts`), script-mismatch banner.
  - `ReaderHome.tsx` -- Reader entry: three equal options (Paste text / Photo of a page / Write me a story), each a route under `/reader/`, + the story library.
  - `PassageEditor.tsx` -- "Paste text" sub-view (also where a photo transcription is reviewed).
  - `PhotoPassage.tsx` -- "Photo of a page" sub-view: pick/take photo (`compressImage`), fixed-height preview, `Read this page` is the only trigger of `readerApi.transcribe` (1 AI call, no retry).
  - `StoryPanel.tsx` -- graded-reader "Write me a story" form (length 80/150/300, CEFR level chips A1-C2 with a reserved descriptor line (default `settings.storyLevel`), known-% chips, topic, must-use words); fixed layout, one button, "1 AI call".
  - `useStoryGenerator.ts` -- one `POST /api/reader/story` per `generate()` call (button-only, re-entry guard, no retry, aborts on unmount); `story` event -> `readerStore.loadStory`. Shared by the panel and Try again.
  - `StoryReading.tsx` -- reading-view header for a generated story: title, "N% known, M new words" and the glossed new-word chips (both from the comprehensibility result's `newWords`; until it lands, the code-decided list saved with the story), per-paragraph `SpeakButton`s, Play all / Stop, Try again.
  - `useStoryAudio.ts` -- Play all: one `/api/tts/speak` per paragraph in sequence (`speakClip`), `window.confirm` above `CONFIRM_ABOVE_CALLS` paragraphs, stops on first error / breaker trip / Stop / unmount.
  - `StoryLibrary.tsx` -- saved stories (React Query GET, no polling; fixed-height list; open / delete with confirm).
  - `testUtils.tsx` -- `QueryWrapper` for Reader tests (the library uses React Query).
- `SpeakButton.tsx` -- Pronounce button used by `CardPreview` (word + example) and, with `voice`, the per-voice preview in Settings. Fixed-size; spinner replaces the icon while loading and the button is disabled, so no layout shift and no parallel clicks.
- `MessageList.tsx` -- Message rendering (no avatar icons, full-width on mobile); also renders `SpellingSuggestions` "did you mean" chips (tap -> `useChat().chooseSpelling` re-runs the lookup with the corrected word)
- `MessageInput.tsx` -- Text input with word focus UI (Focus bar, Ctrl+B, auto-resize, draft persistence)
- `CardPreview.tsx` -- Thin composer (~130 lines) for the flashcard preview (public props unchanged; used by Chat, Reader, Photo, PDF). Pieces live in `card-preview/` (below).
- `card-preview/` -- CardPreview pieces: `CardTitleRow` (word/definition + inline editors, pronounce, edit, dismiss), `CardBody` (existing-card note, native definition, example sentence), `AddControls` (footer: add / queue / duplicate-confirm / migration-confirm / added states, card-type + vocab-template checkboxes), `RetryWithContext` ("Not right? Add context..."), and hooks `useCardEdits` (inline edits + click-only relemmatize), `useSessionStatus` (added/queued derived from the session store, note verification effect, undo), `useAddCard` (add-to-Anki state machine; click-only, buttons disabled while pending).
- `AlertBanner.tsx` -- Shared full-width banner shell (tone, title, optional dismiss) used by `CircuitBreakerBanner`, `UnauthorizedBanner` and `MissingKeyBanner`.
- `UnauthorizedBanner.tsx` -- Persistent banner shown when `/anki/status` answers 401 (`useAuthDenied` in `hooks/useAnki.ts`, `isUnauthorizedError` in `lib/api/core.ts`); the header deck selector shows "Not authorized" instead of "Anki not connected", and the status poll stops on 401.
- `MissingKeyBanner.tsx` -- warning on every device while the server has no OpenRouter key (after first-run setup); "Add it in Settings" opens Settings on the AI & Audio tab (`Settings` takes `initialTab`). Clears when the settings store refetches.
- `ApiTokenSection.tsx` -- Preferences-tab block to show/set/rotate the API token (`authApi`); fixed layout, disabled with a note when the server is not on this computer.
- `Settings.tsx` -- Settings modal shell (fixed `h-[85vh]` in `App.tsx`, so switching tabs never moves the tab bar or footer): owns the draft + loaded baseline, tab bar (Languages | AI & Audio | Anki | Preferences | Debug) and Save. Save PUTs only the keys that differ from the baseline (`diffSettings`), so a `deckLanguages` write made from the header is never clobbered; fresh server data is three-way merged (`rebaseDraft`).
- `settings/` -- One file per Settings section. Tabs get `{draft, update, dirty}` (`types.ts`; `update` takes a patch or a function of the latest draft):
  - `LanguagesTab.tsx` -- "Languages I study": a `LanguageCard` per entry, `AddLanguage` (file-backed list minus already-added + Custom...), `DeckLanguageMap` (deck -> language, choosing only from the list; both selects always rendered, no shift). Removing a language with mapped decks asks first and clears those mappings.
  - `LanguageCard.tsx` -- name, mapped decks, locale override (placeholder = default), move up / remove. `LanguageAudio.tsx` -- provider select (the language's own `tts.provider`, no fallback), read-only model line, `VoicePicker`, click-only previews, and the "what will play" line from `_ttsEffective` (dimmed + "Stale" while there are unsaved edits).
  - `VoicePicker.tsx` -- provider voice pool picker; query key `ttsVoicesKey(provider, locale, model)` and the draft model go to `GET /api/tts/voices?model=`, so only that model's voices are listed. Collapsed by default; the opened panel reserves height. Previews are `SpeakButton`s (click-only, cached server-side).
  - `AiAudioTab.tsx` -- OpenRouter key, text/vision `ModelPicker`, Spoken audio toggle, "Starting provider for new languages" (`ttsDefaultProvider`), and a `ProviderBlock` (key / model / test) for each provider in use. Changing the OpenRouter TTS model in the draft refetches (free lookup) and filters each OpenRouter language's voices to the new model (cleared if the list can't load).
  - `ProviderBlock.tsx`, `providers.ts` (`providerSupports`), `ModelPicker.tsx`, `AnkiTab.tsx` (default deck, card types, vocab templates, note type health), `PreferencesTab.tsx`, `ThemeSelector.tsx`, `BrowserVoicePicker.tsx` (the BROWSER SpeechSynthesis voice, formerly `TtsVoicePicker`), `NoteTypeRepairButton.tsx`, `DebugTab.tsx`.
- `HeaderDeckSelector.tsx` -- Unified deck selector (short name on mobile, full-screen picker). Refetches deck list on open; prompts for language via `DeckLanguagePrompt` when user picks a deck with no configured language (walks `::` ancestors first).
- `DeckLanguagePrompt.tsx` -- Small modal asking which language a newly-selected deck is in; uses the shared `LanguageDropdown` and writes via `useSettingsStore.setDeckLanguage`.
- `LanguageDropdown.tsx` -- Shared Select of language files plus the user's custom `languages` entries, with an optional `Custom...` entry and an `exclude` list. Used by `settings/AddLanguage`, OnboardingModal, and DeckLanguagePrompt.
- `OnboardingModal.tsx` -- First-run setup wizard (3 steps: OpenRouter API key + text model (vision model defaults from the registry) + inline keyring notice, deck + language, usage tips). On finish seeds `deckLanguages[defaultDeck]` and the first `languages` entry (provider = `ttsDefaultProvider`).
- `HelpPage.tsx` -- In-app help/documentation page
- `ErrorBoundary.tsx` -- React error boundary
- `KeyringWarning.tsx` -- Reusable insecure storage consent dialog
- `HistoryPanel.tsx` -- Word history sidebar
- `TokenDisplay.tsx` -- Header spend: button shows "Today $X" (AI + TTS, server-local day) at a fixed width (no layout shift), lifetime in the tooltip and popover with reset; unpriced calls read e.g. "$0.42 + 3 unpriced" (`formatTotalCost`)
- `PromptPreview.tsx` -- Debug prompt preview (dev server only, via ?demo=prompts; uses `promptApi`)
- `ui/` -- Base UI primitives (Badge, Button, Card, Checkbox (unstyled native checkbox, size via className), Input, Label, Select)
- `photo/` -- Photo-to-flashcards flow: `UploadStep` (capture/upload, owns `useImageInput` hook internally), `ExtractStep` (vision vocab extraction), `GenerateStep` (AI card generation), `MaskCanvas` (crop overlay), `PhotoCapture` (takes a `mode` prop, `vocab` or `cloze`, chosen by the Bulk tile; no internal toggle; Back at the bottom), `ClozeTranscribeStep` (vision transcription of exercise images), `ClozeReviewStep` (review/edit cloze items, add to Anki)
- `pdf/` -- PDF-to-flashcards flow: `PdfPage` (step container; Back at the bottom), `PdfUploadStep` (pdfjs parse), `PdfChapterStep` (chapter picker from outline), `PdfScoutStep` (scouted TOC checkboxes; one scout call per deck+section-ids key via attempt-key ref, aborts on unmount, explicit Retry only), `PdfExtractStep` (stream CardPreviews with tags)

## Hooks (`src/hooks/`)

- `useChat.ts` -- Chat state + SSE streaming + input draft persistence (Zustand + persist). Streaming is tracked per assistant message: non-persisted `streamingIds` in the store plus one `AbortController` per message id (`stopMessage(id)` aborts one stream; a retry on the same message replaces its stream). `MessageList` shows the loading dots for messages in `streamingIds`.
- `useAutoHideHeader.ts` -- phones: the header (two rows) slides away while content scrolls down, comes back on a quick upward swipe, at the top, or on a new screen; panels (`aside`) are ignored.
- `useAnki.ts` -- TanStack Query hooks for Anki API calls (sync invalidates all queries), `useLanguages()` for language list
- `useSettings.ts` -- Zustand settings store; `resolveActiveLanguage` = deck language, else `primaryLanguage`. Fetched at startup and again whenever the tab becomes visible (another device may have changed settings); the Settings modal refetches on open and focus (`staleTime: 0`).
- `useTtsProviders.ts` -- cached `/api/tts/providers` registry
- `useSessionCards.ts` -- Session card tracking + pending queue. Every write is a tracked op (`ops`: saving / failed / settled); `fetchState` merges the server snapshot with unconfirmed ops (never replaces), ordering via a client-side `seq`. Failed writes stay visible flagged "Not saved · Retry" (`retrySave`, user-triggered only).
- `useTokenUsage.ts` -- `{today, lifetime}` totals from `/api/session/usage`; streamed usage is added to both, `USAGE_CHANGED_EVENT` refetches

## Lib (`src/lib/`)

- `api/` -- API client, one file per domain; every module imports its transport from `core.ts` (no barrel; import from the domain file directly). No `getModels`/`getModelFields` — the client no longer picks note types.
  - `core.ts` -- transport: `fetchJson`, `streamSSE`, `throwHttpError`, `API_BASE`, `ApiError{status, body}` (message is the server's `{error}` verbatim), `isUnauthorizedError`, `circuitNoticeFrom(err)`, `setCircuitTripListener` (a 429 carrying a breaker `notice` and any `circuit_open` event notify the banner through it; never a retry), `USAGE_CHANGED_EVENT`/`notifyUsageChanged`. Every paid call goes through `fetchJson`/`streamSSE`/`throwHttpError`. `core.test.ts` covers it.
  - `anki.ts` -- `ankiApi` (incl. `comprehensibility` stream), `languageApi`, `MigrationRequiredError`
  - `chat.ts` -- `chatApi`, `translateApi`, `promptApi` (dev prompt preview)
  - `tts.ts` -- `ttsApi`, `TtsProviderInfo`/`TtsProviderConfigField`
  - `photo.ts` / `pdf.ts` -- `photoApi` / `pdfApi` (`estimateGenerate` / `estimateExtract` return the planned AI-call count for the confirm prompt)
  - `session.ts` -- `sessionApi`; `cost.ts` -- `costApi` (breaker + usage series); `settings.ts` -- `settingsApi`, `authApi`
- `languages.ts` -- Pure helpers: `primaryLanguage` (language of `defaultDeck`, else `languages[0]`, else `bn-IN`), `resolveDeckLanguage`, `newLanguageEntry`, `languageLabel`, `effectiveLocale`, `normalizeLocale`, `diffSettings` (patch of changed keys), `rebaseDraft`. Tested in `languages.test.ts`.
- `focus.ts` -- Word focus/highlight logic (parse tokens, toggle `**` markers, `isEnglishToTarget` detection)
- `models.ts` -- Registry helpers for model pickers (`modelsWithCapability`, `modelOptionText`, `isCustomModel`); the only place client code derives picker lists from `MODEL_REGISTRY`.
- `utils.ts` -- Utilities: `formatCost` (per call; "—" when unpriced), `formatTotalCost`, `isUnpriced`, `cn`, `generateId`. Field-building helpers (`buildNoteFields`, `buildClozeFields`, `buildMCClozeFields`) were removed — field mapping is now server-side.
- `logger.ts` -- Structured console logging with levels (`createLogger`)
- `sessionSync.ts` -- Pure `mergeServerState(server, ops, fetchStartSeq)`: replays unconfirmed local ops over a fetched session snapshot (an op confirmed after the fetch began is still replayed).
- `noteVerification.ts` -- Pure outcome mapping for "does this note still exist in Anki": `exists` / `missing` (only HTTP 404 with the exact server body `Note not found`) / `unknown` (every other error, network failure, timeout, abort). `CardPreview` removes a session card only on `missing`; `unknown` shows an amber "Added" badge and changes nothing. Used via `ankiApi.verifyNote`.
- `speech.ts` -- `speakText` / `hasServerTts`: the one entry for pronounce buttons. Plays server audio (`ttsApi.speak`, blob URL via `Audio`, revoked after) when `ttsEnabled` and the server's `_ttsEffective[language].provider` is set (no routing logic on the client), else browser speech; with `voice` (Settings preview) always the server, never browser fallback; click-only, never retried; a 429 is left to the circuit banner.
- `api/reader.ts` -- `readerApi.transcribe` (multipart photo -> text, one paid vision call). `core.ts` also exports `postForm` (multipart POST through `throwHttpError`; used by photo + reader).
- `imageCompression.ts` -- `compressImage` (shared JPEG downscale for every photo flow). `knownShare.ts` -- `runningKnownShare`: % of RUNNING words known (repeats count), used by the story header and the highlight toggle.
- `api/story.ts` -- `storyApi` (graded reader): `stream` (SSE, one paid call), `list` / `get` / `delete` (free), `STORIES_QUERY_KEY`. `speech.ts` also exports `speakClip` (server clip, resolves when playback ends, rejects on any error, no browser fallback) and `stopPlayback` for Play all.
- `bulkAdd.ts` -- `confirmBulkAdd` / `estimateBulkAdd` / `isBreakerTrip`: guard for bulk createNote loops (MessageList Add All, PhotoCapture, ClozeReviewStep). Above `CONFIRM_ABOVE_CALLS` notes with server TTS it estimates clips (vocab 2, cloze 1, mcCloze 2 + 1 AI call) and `window.confirm`s; loops `break` on a breaker 429 instead of continuing or queueing.
- `tts.ts` -- Text-to-speech using browser SpeechSynthesis API (voice detection, selection)
- `tokenize.ts` -- Two-pass `Intl.Segmenter` wrapper for Reader mode. Exposes `tokenizePassage(passage, locale)` returning `{ sentences, tokens }` with absolute char offsets, plus `capSentenceAroundToken` to bound prompt cost on giant unpunctuated passages, and `translatableSentences` / `alignTranslations` (translation requests skip blank-line sentences; translations map back by index).
- `leaveGuard.ts` -- `useLeaveWarning(message | null)` / `confirmLeave()`: Bulk photo and PDF register a warning while a job runs or results are unsaved; navigation does a plain `window.confirm`. Navigation only, never starts a call. `storage-keys.ts` -- localStorage key constants (`CHAT_STORAGE_KEY`, `READER_STORAGE_KEY`, `THEME_STORAGE_KEY`, `ROUTE_STORAGE_KEY`).
- `router.ts` -- `useRouter` (`path`, `overlay`, `navigate`, `up`, `openOverlay`, `closeOverlay`) over the browser history: screens are URLs (`/`, `/reader[/paste|photo|story|read]`, `/bulk[/words|exercises|pdf]`); the history always holds the current screen's parent chain, so going sideways first steps back to the common ancestor (`history.go`) and Back is always up one level. The browser Back passes the leave guard (refused → stepped forward again). `initRouter()` rebuilds the chain for the URL opened (or the remembered screen).
- `pdf.ts` -- pdfjs wrapper: `loadPdf`, `extractOutline` (font-based heading heuristics + bookmarks fallback, header/footer + soft-hyphen normalization), `getSectionText`. Structural only; classification lives in the server scout prompt.

## Adding a New API Endpoint (Client Side)

1. Add fetch wrapper in the matching `src/lib/api/<domain>.ts` (or a new domain file), built on `fetchJson`/`streamSSE` from `core.ts`
2. Add TanStack Query hook in `src/hooks/`
3. Types come from `shared/types.ts` (imported as `shared`)
