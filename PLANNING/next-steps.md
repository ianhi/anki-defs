# Next Steps

## High Priority

### Smoke-test and merge the architecture overhaul

- Branch `overhaul/openrouter-2026-10` holds the whole overhaul
  ([architecture-overhaul.md](architecture-overhaul.md)). Needs an OpenRouter
  key, then a desktop + phone pass on python-server and the add-on before
  merging to `main`.
- Follow-ups are listed under "Open items" in that doc (port comprehensibility
  to the add-on, Usage dashboard, whole-chapter PDF plan).

### Test and polish Anki add-on

- Both backends now use Bottle (WSGI) — verify add-on works end-to-end inside Anki Desktop
- Run `install-dev.sh` as ian, restart Anki, test all flows:
  card creation, search, deletion, SSE streaming, settings/keyring, cloze
- Rebuild frontend into addon after all recent UI changes

### Ambiguous-misspelling "did you mean"

- Shipped: prompts (`single-word`, `focused-words`) return `spellingCandidates` instead of guessing;
  `not_found` carries `spellingSuggestion`; chat shows tappable chips. Unit-tested with mocked AI
  only. TODO: paid real-model checks (`প্ররিখা`, and es-MX / ta-IN / kmr equivalents), optional
  locale few-shot examples, and the same treatment for `sentence-translate` mode.

### Reader mode (tap-to-define)

- V1 shipped (pasted text) — see [reader-mode.md](reader-mode.md).
  `client/src/components/Reader.tsx` + `client/src/lib/tokenize.ts`,
  desktop sidebar / mobile bottom sheet, always-mounted definition panel,
  abort-on-new-tap, added-word dotted underline from `useSessionCards`,
  retry-with-context via `CardPreview`. No backend changes. Needs human
  visual QA.
- Remaining: v2 phrase selection (long-press/drag-select), v3 OCR /
  image ingestion feeds the reader.

### Language-agnostic prompts — Phase 2 DONE, Phase 3 remaining

- Phase 2 DONE: All prompt templates parameterized with `{{targetLanguage}}`, `{{languageRules}}`, etc.
  Bangla-specific content extracted to `shared/languages/bn.json`. Prompts load language
  at startup from `targetLanguage` setting (default `"bn"`).
- Remaining: add language files for other languages, update client to show language picker,
  rename `banglaDefinition` field in data layer (session DB, card_extraction, types).

## Medium Priority

### Unmarked sentence mode (auto-detect unknown words)

- Paste a sentence → auto-detect which words are NOT in Anki
- Tokenize, lemmatize, batch-check Anki, filter to unknown
- Different from sentence translation — this generates cards for unknown words

### Per-message streaming indicator

- With concurrent streaming, loading indicator only shows on last message
- Should show on any assistant message still loading

## Lower Priority

### Gemini grounding with web search

- `google_search` tool for grounded responses
- $35/1K grounded requests — opt-in only

### Bangla disambiguation support

- `eng-disambig` and `bangla-disambig` fields for homonyms

## Recently Completed

- Header shows today's cost (lifetime in popover); TTS default provider (`ttsDefaultProvider`, OpenRouter) for every language, server-resolved `_ttsEffective`, simplified TTS settings with per-voice click-to-hear preview

- Embedded TTS audio in cards (Google Cloud TTS, opt-in `ttsEnabled` setting,
  shared between python-server and addon, MP3 for universal Anki client support)
- Cloze card support (types, settings, UI checkboxes, distractor backend)
- TTS with voice picker (browser SpeechSynthesis, bn-IN)
- Theming (light/dark/system toggle, soft dark palette)
- Layout shift fixes (pre-read state, useLayoutEffect, fixed header)
- Onboarding flow (3-step wizard)
- Error messages in assistant bubbles
- Settings modal with tabs
- Structured logging (Python + frontend)
- Settings unification (shared settings_base.py)
- Duplicate card fix (allowDuplicate: true)
- Tap example sentence to populate input
- Input draft persistence
- Sentence translation mode (replaced sentence-blocked with sentence-translate)
- Removed dead ErrorModal code (component + hook were never wired up)
- Language-agnostic prompts: composable language files + parameterized templates
- Per-deck language picker with subdeck inheritance and custom language support
- Bottle migration: replaced FastAPI (python-server) and hand-rolled HTTP (addon) with Bottle WSGI
- Addon threading: `@main_thread` decorator for safe collection access from Bottle threads
- Config dir renamed `bangla-anki` → `anki-defs` with auto-migration on startup
- Onboarding flag moved from localStorage to server-side `onboardingComplete` setting
