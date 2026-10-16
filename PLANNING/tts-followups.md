# TTS Multi-Provider — Follow-ups

Status: deferred from the `/simplify` review pass on the multi-provider TTS
landing (commits a2e17bb → 71edee2). These are real findings worth doing,
just sized so they didn't fit cleanly into the initial PR.

## 1. ~~DRY `_make_audio_generator` across both backends~~ — DONE

Done in the commit that follows this doc update. `tts.make_audio_generator`
takes a `store_fn` callback; both backends are 3-line wrappers.

## 2. Per-provider config-dict refactor

**Current state.** `provider.synthesize(text, locale, settings)` passes
the entire settings dict so each provider can dig out its own keys
(`google.py` reads `geminiApiKey`; future providers will read
`kurdishttsApiKey`, etc.). This couples every provider
to the global settings shape and makes provider unit tests need to mock
the full settings object.

**Proposal.** Have the dispatcher resolve a per-provider config bundle
once at call time and pass that:

```python
@dataclass
class ProviderCallContext:
    config: dict[str, Any]   # ttsProviderConfig[provider_id]
    secret: str | None       # the named top-level secret (api key)
    locale: str

def synthesize(text, locale, settings, language_code=None):
    pid = select_provider_id(settings, language_code)
    provider = tts_providers.get_provider(pid)
    ctx = ProviderCallContext(
        config=settings.get("ttsProviderConfig", {}).get(pid, {}),
        secret=_resolve_secret_for(pid, settings),
        locale=locale,
    )
    return provider.synthesize(text, ctx)
```

Provider implementations stop reaching into `settings["geminiApiKey"]` /
`settings["kurdishttsApiKey"]` directly; the dispatcher knows the mapping
(provider id → secret field name) in one place.

**Why deferred.** No second real provider exists yet. Designing the
context dataclass on the basis of a single Google implementation risks
baking in Google-shaped assumptions. Land MMS or kurdishtts first, see
what they actually need, then refactor with two real callers.

**Trigger.** When implementing the second real (non-stub) provider.

## 3. Unify `AVAILABLE` and `NotImplementedError` once stubs go away

**Current state.** Each stub provider has both `AVAILABLE = False`
(consumed by the UI to grey out the option) and a `synthesize()` that
raises `NotImplementedError` (runtime guard for any caller that bypasses
`AVAILABLE`). Two gates for the same condition.

**Why both today.** The UI needs to know without invoking `synthesize` —
calling it just to read availability would be silly — so `AVAILABLE`
exists as cheap metadata. The runtime raise is defence-in-depth: a
provider could be marked AVAILABLE in a future config but still hit a
code path that's not implemented yet (e.g. unsupported voice for an
otherwise-working backend).

**Trigger to revisit.** When all three current stubs (mms, kurdishtts,
openai) are implemented. At that point the `StubTtsProvider` class can
disappear entirely, `AVAILABLE` can drop to a lazy property derived from
`hasattr(self, "synthesize")` or similar (or just removed if every real
provider is, by definition, available), and `NotImplementedError` raises
become unreachable.

## 4. Wire MMS-TTS for real (the actual reason for the architecture)

**Status.** Stub today. The whole multi-provider refactor was justified
by the need to have _some_ path for languages no commercial vendor
supports — Kurmanji being the immediate driver.

**Plan.**

1. Set up `python-server/mms_sidecar/` as a separate Python package:
   - Own `pyproject.toml` with `transformers`, `torch` (CPU-only),
     `scipy`, `soundfile` (or `pydub` + `ffmpeg`).
   - Bottle app exposing `POST /synthesize { text, model_id } -> WAV bytes`.
   - Lazy-load the model on first request; warm-load opt-in via env.
2. Implement `MmsTtsProvider.synthesize`:
   - POST text to the sidecar URL from `ttsProviderConfig.mms.sidecarUrl`.
   - Convert returned WAV → MP3 via ffmpeg subprocess.
   - Cache the conversion if it's not negligible.
3. Settings UI already shows the sidecar URL field via `configSchema()`.
4. Document the sidecar startup in the addon's README.
5. Set `MmsTtsProvider.AVAILABLE = True` and move it out of `stubs.py`
   into its own module per the "split back when implemented" note.

**Caveats.**

- License: `facebook/mms-tts-*` is CC-BY-NC. Fine for personal use; flag
  in docs if anyone wants to redistribute decks generated this way.
- Model size: ~150 MB per language checkpoint. Don't bundle in the addon
  zip; user installs via `pip install` into the sidecar venv.
- Quality: VITS-grade; fine for vocab pronunciation but won't beat
  ElevenLabs. Acceptable trade for "free + correct phonology".

**Effort.** Half a day for the sidecar + provider impl + smoke test.

## 5. ~~kurdishtts.com~~ — DONE

Implemented per the official API spec. Supports v3/v4 model selection,
per-language voice pools (random selection across the pool — see §6),
configurable speed (0.25–4.0). Endpoint returns WAV; we honour that via
the per-provider `OUTPUT_EXT` field (Anki plays WAV directly, no
ffmpeg dependency needed).

## 6. ~~Multi-voice random selection~~ — DONE

Settings field `ttsVoicesByProviderLanguage` holds a per-(provider,
locale) voice pool; `tts.pick_voice` randomly chooses one per call;
`audio_filename` includes the chosen voice in its hash so each voice
gets its own cached file.

UI: each per-language row has a `VoicePicker` (in `Settings.tsx`) with
removable chips for the current pool, an expandable browse panel showing
checkboxes grouped by tier (Chirp3 HD first), and a one-click "balanced
Chirp3 HD set (3F + 3M)" preset. Voice list is fetched from
`GET /api/tts/voices?provider=&locale=`, which calls
`provider.list_voices(settings, locale)`; Google implements it via the
Cloud TTS `/v1/voices` endpoint, others default to `[]` and the UI
falls back to an "Edit as text" textarea.

## OpenRouter TTS provider (shipped 2026-10-15)

The `openai` stub was replaced by a real `openrouter` provider
(`services/tts_providers/openrouter.py`), billed through the user's existing
OpenRouter key and metered by `gateway.synthesize_speech` (own `tts` breaker).
Data (ids, names, per-character USD prices, voices, default) is in
`shared/data/tts-models.json`.

**Decision (blind listening tests, 2026-10-15; do not re-litigate).** Round 1 by a
native Bengali speaker, round 2 by the owner and the native speaker, 10 hard
Bengali texts (conjuncts, inherent vowel, numbers, questions, loanwords...).
Native-speaker averages out of 5: `elevenlabs/eleven-v4-turbo` 3.7,
`elevenlabs/eleven-v4` 3.6 (identical to Turbo on 9/10 texts),
`x-ai/grok-voice-tts-1.0` 2.9 (only model to beat ElevenLabs on any text: English
loanwords), `fish-audio/s2.1-pro` 1.0. Gemini 3.8 Flash / Flash Lite TTS and
ElevenLabs v3 were weaker in round 1. Default: **Turbo + voice `sarah`**; v4 and
Grok (eve, ara, rex, sal, leo) are selectable. ElevenLabs' weak spots were Bengali
conjuncts, loanwords and abbreviations (3/5).

**Cost.** OpenRouter exposes no per-request speech cost (`/generation` 404s for
`gen-tts-*`), so cost = `len(text)` code points x `pricePerChar`, recorded with
`costEstimated: true`, never $0. Prices: v4 0.00004, v4-turbo 0.00002, grok 0.000015.
Gemini TTS models (PCM-only) are out of scope.

**Follow-ups.**

- Optional audio post-processing (fades/trim via ffmpeg) is NOT done: v4 and Turbo
  measured no onset clicks and ~50 ms start latency.
- Voice lists in `tts-models.json` are OpenRouter's `supported_voices` as of
  2026-10-15 (`GET /api/v1/models?output_modalities=speech`): 21 for each ElevenLabs
  model, 5 for Grok. Only `sarah` has been listened to in Bengali; a blind voice test
  should pick the default pool.
- Voice pool rotation: `ttsVoicesByProviderLanguage[provider][language]` is a pool;
  each note's voice is `sha256(first audio text) % len(pool)`, shared by all of the
  note's audio fields (deterministic, no `random`). Voices are model-specific; a pool
  entry the model doesn't list falls back to the model default with a warning. The
  Settings picker offers every model's voices grouped by model name.
- The add-on call shape is untested against a real Anki.

## Chat preview plays server audio (shipped 2026-10-15)

The speaker buttons in `CardPreview` call `POST /api/tts/speak` when `ttsEnabled` and a
provider is set for the deck language (browser speech otherwise, or for one click after
a non-breaker error). Clips are cached in `<config dir>/tts-cache` under the card-media
filename (200 MB cap, oldest-used eviction) and `make_audio_generator` reuses them, so
preview then add costs one synthesis. Audio text is normalised by `tts.spoken_text`, so a
vocab example and the matching cloze sentence share one file; the voice seed goes through
`tts.note_voice` for both preview and card creation.

Open: the add-on's `create_card` computes the TTS locale inline (same result as `tts.resolve_locale`); swap it for the helper when `anki-addon/` is next touched. Cloze/mcCloze previews seed with the sentence only when the vocab type is
deselected. Not tested against a real browser or Anki.

## Default provider and voice preview — DONE

`ttsDefaultProvider` (default `openrouter`) now covers every language without a
`ttsProviderByLanguage` entry; `select_provider_id` is the only implementation and the
client reads `_ttsEffective`. Settings shows "What will play" per deck language (with a
warning for browser-only languages), a default provider/model/voice pool (`"*"` pool key),
collapsed per-language overrides, and click-only per-voice preview via `/api/tts/speak`
`voice`. Fixed while here: per-language voice pools are now keyed by the TTS locale the
server looks up (e.g. `es-US` for es-MX), not the language code. Cost: TTS stays opt-in;
audio is still only made by card creation and speaker/preview buttons.
