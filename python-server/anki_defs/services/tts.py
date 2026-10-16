"""TTS dispatcher.

Single entry point for embedded-audio synthesis. Routes per-language to
the configured provider (``ttsProviderByLanguage``), falling back to
``ttsDefaultProvider``. Importers should always go through this module
rather than calling a specific provider directly — that's what makes
multi-provider config transparent to the rest of the app.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from typing import Any

from . import gateway, tts_providers
from .ai_circuit import AICircuitTripped
from .settings import get_settings
from .tts_providers import TtsProvider

log = logging.getLogger(__name__)


def select_provider_id(
    settings: dict[str, Any], language_code: str | None
) -> str | None:
    """Pick a provider id for *language_code*, or ``None`` if none is configured.

    There is intentionally NO global default. TTS provider is a per-language
    choice (each language has different vendor support — kurdishtts only
    handles Kurdish, MMS only handles its trained set, etc.) so a global
    default never made semantic sense. ``None`` here means "no audio for
    this language"; callers either skip embedding or surface a UI hint.

    Exposed (no leading underscore) so callers like ``make_audio_generator``
    can resolve once and avoid re-resolving on every text fragment.
    """
    if not language_code:
        return None
    by_lang: dict[str, str] = settings.get("ttsProviderByLanguage") or {}
    if language_code in by_lang:
        return by_lang[language_code]
    if "-" in language_code:
        base_code = language_code.split("-", 1)[0]
        if base_code in by_lang:
            return by_lang[base_code]
    return None


def _resolve_provider_id(provider_id: str) -> TtsProvider:
    try:
        return tts_providers.get_provider(provider_id)
    except KeyError as exc:
        raise ValueError(f"Unknown TTS provider: {provider_id!r}") from exc


def get_voices(
    provider_id: str, locale: str, settings: dict[str, Any]
) -> list[str]:
    """Return the user-configured voice pool for *provider_id* + *locale*.

    Looks up ``ttsVoicesByProviderLanguage[provider_id][locale]``, falling
    back to the same map keyed by the bare language code (so a `kmr` pool
    serves `kmr-IQ`). Returns an empty list when nothing is configured —
    callers either pick a per-provider default or pass ``None``.
    """
    by_provider: dict[str, dict[str, list[str]]] = (
        settings.get("ttsVoicesByProviderLanguage") or {}
    )
    by_locale = by_provider.get(provider_id) or {}
    voices = by_locale.get(locale)
    if not voices and "-" in locale:
        voices = by_locale.get(locale.split("-", 1)[0])
    return [v for v in (voices or []) if isinstance(v, str) and v.strip()]


def pick_voice(
    provider_id: str, locale: str, settings: dict[str, Any], seed: str = ""
) -> str | None:
    """Choose one voice from the configured pool by *seed*, or ``None`` if empty.

    Deterministic: ``sha256(seed) % len(pool)``. Callers pass the note's
    content (its first audio text, i.e. the word or cloze sentence) so every
    audio field of a note shares one voice, different notes rotate through the
    pool, and a retry/regeneration of the same note picks the same voice.
    ``audio_filename`` folds the voice into the dedup hash.
    """
    voices = get_voices(provider_id, locale, settings)
    if not voices:
        return None
    digest = hashlib.sha256(seed.encode("utf-8")).digest()
    return voices[int.from_bytes(digest[:8], "big") % len(voices)]


def is_enabled(settings: dict[str, Any] | None = None) -> bool:
    if settings is None:
        settings = get_settings()
    return bool(settings.get("ttsEnabled"))


def synthesize(
    text: str,
    locale: str,
    settings: dict[str, Any],
    language_code: str | None = None,
) -> bytes:
    """Generate audio bytes for *text* via the provider chosen for *language_code*.

    Picks a voice from the configured pool (deterministic on *text*) and passes it through.
    Raises ``ValueError`` if no provider is configured for the language or
    the configured id is unknown, ``NotImplementedError`` if the provider is
    a stub, and provider-specific HTTP errors otherwise.
    """
    pid = select_provider_id(settings, language_code)
    if pid is None:
        raise ValueError(
            f"No TTS provider configured for language {language_code!r}"
        )
    provider = _resolve_provider_id(pid)
    voice = pick_voice(pid, locale, settings, text)
    return gateway.synthesize_speech(provider, text, locale, settings, voice)


def audio_filename(
    text: str,
    locale: str,
    settings: dict[str, Any] | None = None,
    language_code: str | None = None,
    voice: str | None = None,
) -> str | None:
    """Deterministic filename for media-folder dedup.

    Returns ``None`` when no provider is configured for the language. The
    *voice* argument should be the SAME voice the dispatcher passed to
    ``synthesize`` for this call — see ``make_audio_generator`` for the
    fused operation that handles this automatically.
    """
    if settings is None:
        settings = get_settings()
    provider_id = select_provider_id(settings, language_code)
    if provider_id is None:
        return None
    provider = _resolve_provider_id(provider_id)
    return tts_providers.audio_filename(
        text, locale, provider_id, voice, provider.OUTPUT_EXT
    )


def check_available(
    settings: dict[str, Any] | None = None,
    provider_id: str | None = None,
    language_code: str | None = None,
) -> dict[str, Any]:
    """Probe a provider's availability for the settings 'Test' button.

    If *provider_id* is given, check that one specifically. Otherwise resolve
    via the per-language map.
    """
    if settings is None:
        settings = get_settings()
    pid = provider_id or select_provider_id(settings, language_code)
    if pid is None:
        return {
            "available": False,
            "error": f"No TTS provider configured for language {language_code!r}",
        }
    try:
        provider = _resolve_provider_id(pid)
    except ValueError as exc:
        return {"available": False, "error": str(exc)}
    return provider.check_available(settings, language_code)


def list_available_voices(
    provider_id: str, locale: str, settings: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    """Ask *provider_id* what voices it has for *locale*.

    Drives the Settings voice-picker UI: providers with a discovery
    endpoint (Google) return a list of ``{id, displayName, gender,
    category}`` dicts; others return ``[]`` and the UI falls back to the
    plain text input.
    """
    if settings is None:
        settings = get_settings()
    try:
        provider = _resolve_provider_id(provider_id)
    except ValueError:
        return []
    return provider.list_voices(settings, locale)


def list_providers() -> list[dict[str, Any]]:
    return [p.metadata() for p in tts_providers.ALL_PROVIDERS]


def reset_clients() -> None:
    tts_providers.reset_clients()


def make_audio_generator(
    locale: str,
    language_code: str,
    settings: dict[str, Any],
    store_fn: Callable[[str, bytes], None],
) -> Callable[[str], str | None]:
    """Return a closure that synthesizes + stores audio for a single text fragment.

    Resolves the provider once at construction time; the inner closure runs
    per word + sentence so we don't want it re-walking the per-language map.
    Each backend supplies its own ``store_fn`` (AnkiConnect HTTP vs direct
    ``mw.col.media.write_data``); the rest of the pipeline is identical.
    Returns the Anki ``[sound:filename]`` reference on success or ``None`` if
    synth/storage failed (TTS is best-effort and never blocks card creation).
    Returns a no-op generator when no provider is configured for the language.
    One generator serves one note: the first non-blank fragment (the word, or the
    cloze sentence) seeds the voice choice, and every later fragment of the same
    generator reuses that voice. See :func:`pick_voice`.
    """
    provider_id = select_provider_id(settings, language_code)
    if provider_id is None:
        return lambda _text: None
    provider = tts_providers.get_provider(provider_id)
    note_voice: list[str | None] = []  # filled once, from the note's first text

    def generate(text: str) -> str | None:
        if not text.strip():
            return None
        try:
            if not note_voice:
                note_voice.append(pick_voice(provider_id, locale, settings, text))
            voice = note_voice[0]
            audio_bytes = gateway.synthesize_speech(provider, text, locale, settings, voice)
            filename = tts_providers.audio_filename(
                text, locale, provider_id, voice, provider.OUTPUT_EXT
            )
            store_fn(filename, audio_bytes)
            return f"[sound:{filename}]"
        except AICircuitTripped:
            raise  # a tripped TTS breaker must surface, not become "no audio"
        except Exception:  # noqa: BLE001 - best-effort; provider raises vary
            log.warning("TTS failed for %r", text[:50], exc_info=True)
            return None

    return generate
