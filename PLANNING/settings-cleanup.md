# Settings cleanup

**Status:** planned (raised by Ian 2026-10-15). Next session's focus, with a fresh agent.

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

## Direction to explore (not decided; design with Ian first)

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
