# Client File Map

## Entry Points

- `src/main.tsx` -- React entry point, QueryClient config, scroll restoration fix
- `src/App.tsx` -- Main app component, layout, modal routing (settings, help, onboarding)
- `src/index.css` -- CSS entry with Tailwind v4 (`@theme` tokens, dark mode)
- `src/vite-env.d.ts` -- Vite client types (import.meta.env)

## Components (`src/components/`)

- `Chat.tsx` -- Primary chat interface, passes draft persistence to MessageInput
- `Reader.tsx` -- Reader mode v1 (tap-to-define). Paste a passage; renders tappable tokens via `lib/tokenize.ts` (`Intl.Segmenter`, BCP-47 locale from `resolveDeckLanguage`). Definition panel is always mounted (no layout shift) — bottom sheet on mobile, right sidebar on desktop. Streaming text + multi-card stack + error block + retry-with-context, abort-on-new-tap. Persists passage + reading state via Zustand `persist` (`READER_STORAGE_KEY`). Added-word dotted underline derived from `useSessionCards`.
- `SpeakButton.tsx` -- Pronounce button used by `CardPreview` (word + example) and, with `voice`, the per-voice preview in Settings. Fixed-size; spinner replaces the icon while loading and the button is disabled, so no layout shift and no parallel clicks.
- `MessageList.tsx` -- Message rendering (no avatar icons, full-width on mobile); also renders `SpellingSuggestions` "did you mean" chips (tap -> `useChat().chooseSpelling` re-runs the lookup with the corrected word)
- `MessageInput.tsx` -- Text input with word focus UI (Focus bar, Ctrl+B, auto-resize, draft persistence)
- `CardPreview.tsx` -- Flashcard preview with editing, TTS, card-type checkboxes (vocab/cloze/mcCloze) plus per-card vocab template overrides (recognition/production/listening), add/skip/queue. Sends the new domain `CreateNoteRequest` payload (deck, cardType, word, definition, etc.)
- `AlertBanner.tsx` -- Shared full-width banner shell (tone, title, optional dismiss) used by `CircuitBreakerBanner` and `UnauthorizedBanner`.
- `UnauthorizedBanner.tsx` -- Persistent banner shown when `/anki/status` answers 401 (`useAuthDenied` in `hooks/useAnki.ts`, `isUnauthorizedError` in `lib/api.ts`); the header deck selector shows "Not authorized" instead of "Anki not connected", and the status poll stops on 401.
- `ApiTokenSection.tsx` -- Preferences-tab block to show/set/rotate the API token (`authApi`); fixed layout, disabled with a note when the server is not on this computer.
- `Settings.tsx` -- Tabbed settings modal (AI: OpenRouter key + registry-driven text/vision model pickers via `ModelPicker` + embedded TTS audio, Anki, Preferences, Debug). The Anki tab has per-deck languages (default deck, language per deck with subdeck inheritance), default card types and vocab card templates. The AI tab's TTS section has the audio toggle (with Cloud TTS availability check; the `openrouter` provider reuses the OpenRouter key and shows a model picker whose option labels, with prices, come from the server `configSchema.optionLabels`). The Debug tab provides controls to reset onboarding / clear chat history / forget deck languages for re-testing the new-user flow.
- `HeaderDeckSelector.tsx` -- Unified deck selector (short name on mobile, full-screen picker). Refetches deck list on open; prompts for language via `DeckLanguagePrompt` when user picks a deck with no configured language (walks `::` ancestors first).
- `DeckLanguagePrompt.tsx` -- Small modal asking which language a newly-selected deck is in; uses the shared `LanguageDropdown` and writes via `useSettingsStore.setDeckLanguage`.
- `LanguageDropdown.tsx` -- Shared Select of languages (server-provided + custom) with an optional `Custom...` entry. Used by Settings, OnboardingModal, and DeckLanguagePrompt.
- `OnboardingModal.tsx` -- First-run setup wizard (3 steps: OpenRouter API key + text model (vision model defaults from the registry) + inline keyring notice, deck + language, usage tips). Seeds `deckLanguages[defaultDeck]` on finish.
- `HelpPage.tsx` -- In-app help/documentation page
- `ErrorBoundary.tsx` -- React error boundary
- `KeyringWarning.tsx` -- Reusable insecure storage consent dialog
- `SessionCardsPanel.tsx` -- Session card panel (removed from header, used internally)
- `HistoryPanel.tsx` -- Word history sidebar
- `TokenDisplay.tsx` -- Header spend: button shows "Today $X" (AI + TTS, server-local day) at a fixed width (no layout shift), lifetime in the tooltip and popover with reset; unpriced calls read e.g. "$0.42 + 3 unpriced" (`formatTotalCost`)
- `PromptPreview.tsx` -- Debug prompt preview (via ?demo=prompts)
- `RetryUxDemo.tsx` -- Debug retry UX demo (via ?demo=retry)
- `ui/` -- Base UI primitives (Badge, Button, Card, Input, Label, Select)
- `photo/` -- Photo-to-flashcards flow: `UploadStep` (capture/upload, owns `useImageInput` hook internally), `ExtractStep` (vision vocab extraction), `GenerateStep` (AI card generation), `MaskCanvas` (crop overlay), `PhotoCapture` (camera), `ClozeTranscribeStep` (vision transcription of exercise images), `ClozeReviewStep` (review/edit cloze items, add to Anki)
- `pdf/` -- PDF-to-flashcards flow: `PdfPage` (step container), `PdfUploadStep` (pdfjs parse), `PdfChapterStep` (chapter picker from outline), `PdfScoutStep` (scouted TOC checkboxes), `PdfExtractStep` (stream CardPreviews with tags)

## Hooks (`src/hooks/`)

- `useChat.ts` -- Chat state + SSE streaming + input draft persistence (Zustand + persist)
- `useAnki.ts` -- TanStack Query hooks for Anki API calls (sync invalidates all queries), `useLanguages()` for language list
- `useSettings.ts` -- Zustand settings store (persisted)
- `useSessionCards.ts` -- Session card tracking + pending queue. Every write is a tracked op (`ops`: saving / failed / settled); `fetchState` merges the server snapshot with unconfirmed ops (never replaces), ordering via a client-side `seq`. Failed writes stay visible flagged "Not saved · Retry" (`retrySave`, user-triggered only).
- `useTokenUsage.ts` -- `{today, lifetime}` totals from `/api/session/usage`; streamed usage is added to both, `USAGE_CHANGED_EVENT` refetches
- `usePlatform.ts` -- Platform detection (web / anki-addon)

## Lib (`src/lib/`)

- `api.ts` -- API client (`photoApi.estimateGenerate` / `pdfApi.estimateExtract` return the planned AI-call count for the confirm prompt; REST fetch wrappers + SSE stream (non-2xx responses throw `ApiError{status, body}` whose message is the server's `{error}` text verbatim; a 429 carrying a breaker `notice` and any `circuit_open` event notify the banner through `setCircuitTripListener`; `circuitNoticeFrom(err)` extracts the notice) + distractor generation + `languageApi` + `ttsApi`). No `getModels`/`getModelFields` — the client no longer picks note types.
- `focus.ts` -- Word focus/highlight logic (parse tokens, toggle `**` markers, `isEnglishToTarget` detection)
- `models.ts` -- Registry helpers for model pickers (`modelsWithCapability`, `modelOptionText`, `isCustomModel`); the only place client code derives picker lists from `MODEL_REGISTRY`.
- `utils.ts` -- Utilities: `formatCost` (per call; "—" when unpriced), `formatTotalCost`, `isUnpriced`, `sentenceToCloze`, `markdownBoldToHtml`, `cn`, `generateId`. Field-building helpers (`buildNoteFields`, `buildClozeFields`, `buildMCClozeFields`) were removed — field mapping is now server-side.
- `logger.ts` -- Structured console logging with levels (`createLogger`)
- `sessionSync.ts` -- Pure `mergeServerState(server, ops, fetchStartSeq)` + `failedIds`: replays unconfirmed local ops over a fetched session snapshot (an op confirmed after the fetch began is still replayed).
- `noteVerification.ts` -- Pure outcome mapping for "does this note still exist in Anki": `exists` / `missing` (only HTTP 404 with the exact server body `Note not found`) / `unknown` (every other error, network failure, timeout, abort). `CardPreview` removes a session card only on `missing`; `unknown` shows an amber "Added" badge and changes nothing. Used via `ankiApi.verifyNote`.
- `speech.ts` -- `speakText` / `hasServerTts`: the one entry for pronounce buttons. Plays server audio (`ttsApi.speak`, blob URL via `Audio`, revoked after) when `ttsEnabled` and the server's `_ttsEffective[language].provider` is set (no routing logic on the client), else browser speech; with `voice` (Settings preview) always the server, never browser fallback; click-only, never retried; a 429 is left to the circuit banner.
- `tts.ts` -- Text-to-speech using browser SpeechSynthesis API (voice detection, selection)
- `tokenize.ts` -- Two-pass `Intl.Segmenter` wrapper for Reader mode. Exposes `tokenizePassage(passage, locale)` returning `{ sentences, tokens }` with absolute char offsets, plus `capSentenceAroundToken` to bound prompt cost on giant unpunctuated passages.
- `storage-keys.ts` -- localStorage key constants (`CHAT_STORAGE_KEY`, `READER_STORAGE_KEY`, `THEME_STORAGE_KEY`, `ONBOARDED_STORAGE_KEY`) plus a one-shot key migrator.
- `pdf.ts` -- pdfjs wrapper: `loadPdf`, `extractOutline` (font-based heading heuristics + bookmarks fallback, header/footer + soft-hyphen normalization), `getSectionText`. Structural only; classification lives in the server scout prompt.

## Adding a New API Endpoint (Client Side)

1. Add fetch wrapper in `src/lib/api.ts`
2. Add TanStack Query hook in `src/hooks/`
3. Types come from `shared/types.ts` (imported as `shared`)
