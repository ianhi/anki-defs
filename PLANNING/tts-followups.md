# TTS Multi-Provider — Follow-ups

Status: deferred from the `/simplify` review pass on the multi-provider TTS
landing (commits a2e17bb → 71edee2). These are real findings worth doing,
just sized so they didn't fit cleanly into the initial PR.

## 1. DRY `_make_audio_generator` across both backends

**Current state.** Two near-identical closures live in:

- `python-server/anki_defs/services/anki_connect.py`
  `_make_audio_generator(locale, language_code, settings)` — stores via AnkiConnect's
  `storeMediaFile` action (HTTP).
- `anki-addon/services/anki_service.py` `_make_audio_generator(locale, language_code, settings)`
  — stores via `mw.col.media.write_data` (direct collection access, must be on main thread).

After the per-card hoist landed in 71edee2 the two functions are byte-identical
except for the single line that writes the media bytes. That's textbook copy-paste.

**Proposal.** Move the common closure to `services/tts.py` taking a storage
callback:

```python
# services/tts.py
def make_audio_generator(
    locale: str,
    language_code: str,
    settings: dict,
    store_fn: Callable[[str, bytes], None],
) -> Callable[[str], str | None]:
    provider_id = select_provider_id(settings, language_code)
    provider = tts_providers.get_provider(provider_id)

    def generate(text: str) -> str | None:
        if not text.strip():
            return None
        try:
            audio = provider.synthesize(text, locale, settings)
            filename = tts_providers.audio_filename(text, locale, provider_id)
            store_fn(filename, audio)
            return f"[sound:{filename}]"
        except Exception:
            log.warning("TTS failed for %r", text[:50], exc_info=True)
            return None

    return generate
```

Each backend then drops to a 3-line wrapper that supplies `store_fn`. The
addon's `@main_thread` decoration still wraps the calling `create_card`, so
threading semantics don't change.

**Why deferred.** The duplication only became byte-identical after the
hoist; doing this in the same PR would have been three changes layered on
top of each other. Easier to verify it standalone.

**Effort.** ~30 min. Touch points: `services/tts.py`, both backends'
`anki_service.py` / `anki_connect.py`.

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

## 5. kurdishtts.com — implementable now

**Status.** Stub today, but the API contract is now known (recovered
from a working community integration on GitHub). Implementation is
straightforward.

**Verified API contract**:

- `POST https://www.kurdishtts.com/api/tts-proxy`
- `x-api-key: <API_KEY>` header (simple API key, not OAuth)
- JSON body: `{text, speaker_id, format}` — e.g. `{"text": "...", "speaker_id": "sorani_85", "format": "wav"}`
- Returns raw audio bytes in the response body (no base64, no JSON wrap)
- Free tier: 20K chars/month, 4 voices, 500-char request cap. Paid: from $5/mo for 198+ voices.

**Caveats to verify with service@kurdishtts.com before depending on this**:

- The `/api/tts-proxy` URL looks like a frontend-internal proxy. Should
  email to confirm it's the supported public endpoint path.
- No published list of `speaker_id` values — need to enumerate via the
  web UI or ask. Defaults can be inferred per dialect (e.g. `kurmanji_*`,
  `sorani_*`).
- Whether `format` accepts `"mp3"` (only `"wav"` is verified). If
  WAV-only, we'd need ffmpeg conversion in the provider.
- Whether Hawar Latin input is accepted for `kurmanji_*` voices
  (advertised as supported but no explicit doc).

**Implementation outline** once verified:

```python
def synthesize(self, text, locale, settings):
    api_key = settings.get("kurdishttsApiKey", "")
    if not api_key:
        raise ValueError("kurdishtts.com requires kurdishttsApiKey")
    voice = settings.get("ttsProviderConfig", {}).get("kurdishtts", {}).get("voice")
    speaker_id = voice or _default_speaker_for_locale(locale)
    resp = self._client.post(
        "https://www.kurdishtts.com/api/tts-proxy",
        headers={"x-api-key": api_key, "Content-Type": "application/json"},
        json={"text": text, "speaker_id": speaker_id, "format": "mp3"},
    )
    resp.raise_for_status()
    return resp.content   # raw audio bytes
```

`check_available` would call the same endpoint with a 1-character
payload (cheap probe) or a dedicated voices list endpoint if discovered.

**Trigger.** Email service@ first, then implement. Half a day total.
