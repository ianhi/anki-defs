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
`kurdishttsApiKey`, `ttsOpenaiApiKey`, etc.). This couples every provider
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
