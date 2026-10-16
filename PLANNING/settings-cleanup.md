# Settings cleanup

**Status:** shipped to main 2026-10-15; needs QA with real data. Known gaps: voice previews use the saved model (save before previewing a model change); the audio cache filename does not include the model, so after a model switch a cached clip of the same voice+text can replay from the old model; the migration treats OpenRouter as available only from the stored or keyring key, not `OPENROUTER_API_KEY`.

## The problem, in Ian's words

> The settings are too complex and things are scattered, sometimes duplicated. There is
> not an obvious way to set languages available, even though that's necessary for TTS.
> I set the TTS provider model, but then in a language I still select voices from other
> models.

During the 2026-10-15 session he also:

- turned TTS on and set OpenRouter for es-MX only, believed Bengali was covered, and got
  the browser voice on Bangla cards;
- said the audio settings page was "quite confusing" with "no feedback when choosing from
  the many ElevenLabs voices" (a per-voice preview and a "what will play" summary were
  added the same day, but the structure underneath is unchanged).

## What exists today (surveyed 2026-10-15, on `main` at 0639a1d)

- `client/src/components/Settings.tsx` is **1,691 lines** with tabs AI / Anki /
  Preferences / Debug. It holds many inner components: `LanguageSection`, `TtsSection`,
  `ProviderBlock`, `ProviderConfigForm`, `ProviderTestButton`, `VoicePicker`,
  `TtsVoicePicker`, `ModelPicker`, `ThemeSelector`, `DebugSection` and
  `NoteTypeRepairButton`.
- **27 settings keys** in `shared/defaults/settings.json`: `showTransliteration`,
  `leftHanded`, `openRouterApiKey`, `openRouterModel`, `openRouterVisionModel`,
  `defaultDeck`, `ankiConnectUrl`, `apiToken`, `translationPrefix`, `targetLanguage`,
  `autoDetectEnglish`, `aiDeckLemmatization`, `deckLanguages`, `customLanguages`,
  `defaultCardTypes`, `vocabCardTemplates`, `noteTypePrefix`, `ankiTtsLocaleByLanguage`,
  `ttsEnabled`, `ttsDefaultProvider`, `ttsProviderByLanguage`, `ttsProviderConfig`,
  `ttsVoicesByProviderLanguage`, `kurdishttsApiKey`, `ttsOpenaiApiKey`,
  `onboardingComplete`, `ttsGoogleApiKey`.

### Concrete scatter and duplication found

- **Two voice pickers.** `TtsVoicePicker` picks the browser SpeechSynthesis voice;
  `VoicePicker` picks the provider voice pool. They are different concepts with similar
  names.
- **Languages are implicit.** "Which languages do I study" exists only as the values of
  `deckLanguages` (deck → language), plus `customLanguages`, plus a legacy-looking
  `targetLanguage`. TTS, prompts and the "what will play" summary all need the language
  list, but there is no single place to say "I study Bengali, Spanish, Tamil".
- **Locale is in three places.** There is `ttsLocale` in `shared/languages/*.json`
  (es-MX → es-US, kmr → tr-TR), `ankiTtsLocaleByLanguage` in settings, and the TTS voice
  pool is keyed by TTS locale. A 2026-10-15 bug came from exactly this: pools were saved
  under the language code but read by locale, so they were silently ignored.
- **Voices are not tied to the model.** `ttsVoicesByProviderLanguage[provider][locale]`
  (plus a `"*"` key) holds the pool, but the model lives in `ttsProviderConfig.openrouter.model`.
  Voices are model-specific (ElevenLabs has 21, Grok has 5), so a pool can hold voices of a
  model that isn't selected. Those fall back to the default with a log warning. This is
  Ian's "I still select voices from other models".
- **A dead key.** `ttsOpenaiApiKey` is still in the defaults, although the OpenAI TTS stub
  was replaced by OpenRouter on 2026-10-15. Check `ttsGoogleApiKey` (the key is dead, but
  the provider exists) and `kurdishttsApiKey` too.
- **Two apps, two settings stores.** The web app (`~/.config/anki-defs/settings.json`)
  and the add-on (Anki add-on config, `anki-addon/meta.json`) are separate. Re-pointing
  the add-on install at another checkout silently brought back an older settings file
  (no key, old model). Decide whether that is acceptable or whether settings should be
  exportable or shared.

## Original direction (superseded by "Decided design" below)

- **Languages first.** An explicit "My languages" list is the root. Each language says
  which decks use it and has its audio choice (provider → model → voices, with voices
  filtered to that model) and any prompt options. Deck → language mapping stays, but
  picks from that list.
- **One audio model per provider, and voices always belong to it.** Changing the model
  clears or migrates voices that model doesn't offer. The UI never shows voices from an
  unselected model.
- **One locale source:** the language file's `ttsLocale`, overridable per language in one
  place. Remove `ankiTtsLocaleByLanguage` if it duplicates that.
- **Delete dead and legacy keys** (`ttsOpenaiApiKey`, probably `targetLanguage`). This is
  an application: migrate once, with no shims (see CLAUDE.md).
- **Split `Settings.tsx`** into one file per section under `components/settings/`.
- Keep the server as the source of truth for "what will actually happen"
  (`_ttsEffective`), so the UI can never disagree with the server.

## Constraints

- **No layout shift on mobile.** Ian uses the app on his phone.
- **Settings changes must not trigger paid calls.** Voice previews stay click-only and
  cached.
- **Both backends share `settings_base.py`.** A settings migration must run in both, and
  keyring and secret handling must stay intact (`_SECRET_FIELDS`).
- **Update `DOCS/api-contract.md`, `shared/DOCS/types-reference.md` and
  `client/DOCS/file-map.md` with the change.**

## Suggested first step for the next session

Have a fresh agent produce a **settings inventory**: every key, where it is read and
written (client and server), which UI control sets it, and duplicates or dead keys. Then
review a proposed information architecture with Ian (a mock or list, not code) before any
implementation.

## Inventory findings (2026-10-15, read-only agent; file:line refs were at 31f5c33)

- **"Voices from other models" has four causes.** (1) `GET /api/tts/voices` lists voices for
  the _saved_ OpenRouter model, but the picker edits an unsaved draft model. (2) The React
  Query key `['tts-voices', provider, locale]` omits the model and is `staleTime: Infinity`.
  (3) Changing the model never prunes stored pools. (4) A pool can live under `"*"` (default
  provider picker) or under a locale (per-language override).
- **`ankiTtsLocaleByLanguage` does two jobs**: the Anki `{{tts LOCALE:...}}` tag and the
  provider pool key. The UI asked for `es_US` (underscore), which then misses the `es-US` pool.
- **The add-on re-implements `resolve_locale`** inline (`anki_service.py` ~490).
- **The add-on never runs `_migrate_settings`**, only `run_startup_migrations`.
- **Google TTS is live**: `ttsGoogleApiKey` stays. `kurdishttsApiKey` stays. `ttsOpenaiApiKey`
  is dead (only in the defaults file).
- **`kmr` pools are keyed `kmr` but read by locale `tr-TR`**, so they are ignored.
- **Defaults exist twice**: `shared/defaults/settings.json` and `DEFAULT_SETTINGS` in
  `shared/types.ts`.
- **Save PUTs the whole draft**, so it can overwrite a deck→language set from the header.
- **Hardcoded `"Bangla"` fallbacks** in `routes/photo.py`, `routes/anki.py`, `routes/chat.py`.

## Decided design

### Settings shape (new / changed keys)

```ts
interface LanguageEntry {
  code: string;               // BCP-47, e.g. 'bn-IN'. File-backed (shared/languages) or custom.
  name?: string;              // required only when custom
  custom?: boolean;           // true = no shared/languages file; generic prompts
  ttsLocale?: string;         // override, hyphen form ('es-US'). Effective locale =
                              //   ttsLocale ?? languageFile.ttsLocale ?? code
  tts: {
    provider: TtsProviderId | null;   // null = browser voice only
    voices: string[];                 // all belong to the provider's configured model; [] = model default
  };
}
languages: LanguageEntry[];   // "Languages I study". Ordered; languages[0] is primary.
```

- **Kept unchanged:** `deckLanguages` (flat deck → code; every value must be a
  `languages[].code`), `ttsEnabled`, `ttsProviderConfig` (one model/config per provider;
  name kept to avoid churn), all secret field names (keyring entries are keyed by name),
  and every other non-TTS key.
- **`ttsDefaultProvider`** now means only "provider given to a newly added language". There
  is no runtime fallback: what a language uses is exactly its `tts.provider`, shown in the UI.
- **Removed:** `targetLanguage`, `customLanguages`, `ankiTtsLocaleByLanguage`,
  `ttsProviderByLanguage`, `ttsVoicesByProviderLanguage`, `ttsOpenaiApiKey`.
- **New server-owned marker:** `_settingsSchema: 2` (add to `SERVER_OWNED_FIELDS`).

### Server rules

- **One locale function**, `tts.resolve_locale(settings, code)`, from the language entry.
  Anki's `{{tts}}` tag derives from it via `locale_for_anki`. The add-on calls it too.
  `_` is normalized to `-` on save.
- **A normalize step on every save** (`settings_base`, both backends):
  - every `deckLanguages` value missing from `languages` is appended, with
    `tts.provider = ttsDefaultProvider` (or null);
  - duplicate codes are deduplicated;
  - each language's `tts.voices` is filtered to `provider.allowed_voices(settings)` under
    the post-save `ttsProviderConfig`, so a model change prunes stale voices (logged);
  - providers without a static list (Google, kurdishtts) are left as-is.
- **Primary language** (replacing `targetLanguage`): the language of `defaultDeck`, else
  `languages[0].code`, else `'bn-IN'`. One helper on the server and one in the client.
- **Fallbacks:** `select_provider_id` reads the language entry (exact code, then base code).
  An unavailable provider (no key, unsupported language) gives null, and `_ttsEffective`
  says why. `_ttsEffective` is keyed by `languages[]` only.
- **`GET /api/tts/voices`** gains an optional `model` query param (OpenRouter), so the
  picker lists voices for the draft model.
- **The hardcoded `"Bangla"` deck fallbacks** use `defaultDeck` from the defaults.

### Migration (startup, both backends, once)

Runs from `run_startup_migrations` in the web and add-on settings modules (not in
`_migrate_settings`). Skip if `_settingsSchema >= 2`. Back up first, using the existing
backup helper with a parameterized name (`pre-settings-v2-<ts>`); skip if the backup fails.

1. **Seed `languages`** from the deduplicated union, in order: language of `defaultDeck`;
   `targetLanguage`; `deckLanguages` values; `customLanguages` (keep name, `custom: true`);
   `ttsProviderByLanguage` keys that match a known language. Do not seed every file-backed
   language.
2. **`ttsLocale`** = `ankiTtsLocaleByLanguage[code]` (`_` → `-`), only if it differs from
   the file default.
3. **`tts.provider`** = the provider the old rules resolved at migration time (per-language
   override, then base, then `ttsDefaultProvider` if available/supported/keyed), else null.
4. **`tts.voices`**: take the old pool for that provider by `effectiveLocale`, then
   `base(locale)`, then `code`, then `base(code)`, then `"*"`. Filter to the current model's
   voices (OpenRouter).
5. **Drop** the removed keys, including any plaintext `ttsOpenaiApiKey`. Set `_settingsSchema: 2`.

The add-on also needs the existing `_migrate_settings` legacy renames; move them into the
startup path so both backends run the same steps.

### Client

- `Settings.tsx` split into `client/src/components/settings/*`, one file per section.
- **Tabs:** Languages | AI & Audio | Anki | Preferences | Debug.
- **Languages tab:**
  - one card per language: name, the decks mapped to it, locale (default shown,
    override field), and Audio (provider select, the model shown read-only, a voice
    picker listing only that model's voices with click-only previews, and a "what will
    play" line from `_ttsEffective`);
  - "+ Add language" (file-backed list + Custom…), remove (warns if decks are mapped);
  - a deck → language mapping that picks from the list.
- **Changing the OpenRouter model** (AI & Audio) clears or filters the voices of languages
  using OpenRouter in the draft, and the voice query key includes the model.
- `TtsVoicePicker` is renamed `BrowserVoicePicker`.
- **Save PUTs only changed keys** (patch), so header-made `deckLanguages` writes are not
  clobbered.
- **Onboarding** creates the first `languages` entry. `targetLanguage` /
  `customLanguages` readers are replaced by the primary-language helper and `languages`.
- **`DEFAULT_SETTINGS` derives** from `shared/defaults/settings.json` (single source).
- Mobile: reserve height for async voice lists; no layout shift.

### Client status (2026-10-15)

Done on the client: the `Settings.tsx` split into `components/settings/*` with the five tabs;
Languages tab (cards, add/custom/remove, deck mapping); model-scoped voice picker (key and API
include the draft model) with click-only previews; OpenRouter model change filters voices;
patch-only Save; `BrowserVoicePicker` rename; primary-language helper replacing every
`targetLanguage` / `customLanguages` reader; onboarding creates the first `languages` entry;
`DEFAULT_SETTINGS` derived from `shared/defaults/settings.json`. Assumed from the server:
`languages`, `_ttsEffective` keyed by language code (optional `reason` when no provider),
`GET /api/tts/voices?model=`.

### Work split (parallel worktrees)

- **Backend agent:** `python-server/`, `anki-addon/`, `shared/defaults/`, `shared/data/`,
  `shared/languages/`, `DOCS/api-contract.md`, `shared/api-routes.json`.
- **Client agent:** `client/`, `shared/types.ts`, `shared/DOCS/types-reference.md`,
  `client/DOCS/`.
