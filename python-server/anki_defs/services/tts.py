"""TTS dispatcher.

Single entry point for embedded-audio synthesis. Routes per-language to
the configured provider (``ttsProviderByLanguage``), falling back to
``ttsDefaultProvider``. Importers should always go through this module
rather than calling a specific provider directly — that's what makes
multi-provider config transparent to the rest of the app.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from . import tts_providers
from .settings import get_settings
from .tts_providers import TtsProvider

log = logging.getLogger(__name__)


def select_provider_id(
    settings: dict[str, Any], language_code: str | None
) -> str:
    """Pick a provider id for *language_code*, falling back to the default.

    Exposed (no leading underscore) so callers like ``_make_audio_generator``
    can resolve once and avoid re-resolving on every text fragment.
    """
    by_lang: dict[str, str] = settings.get("ttsProviderByLanguage") or {}
    if language_code and language_code in by_lang:
        return by_lang[language_code]
    if language_code and "-" in language_code:
        base_code = language_code.split("-", 1)[0]
        if base_code in by_lang:
            return by_lang[base_code]
    # Falls back to the default. The literal "google" is a safety net for
    # in-memory settings dicts (e.g. tests) that bypassed _migrate_settings.
    return settings.get("ttsDefaultProvider") or "google"


def _resolve_provider_id(provider_id: str) -> TtsProvider:
    try:
        return tts_providers.get_provider(provider_id)
    except KeyError as exc:
        raise ValueError(f"Unknown TTS provider: {provider_id!r}") from exc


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
    """Generate MP3 bytes for *text* via the provider chosen for *language_code*.

    Raises ``ValueError`` if the resolved provider id is unknown,
    ``NotImplementedError`` if the provider is a stub, and provider-specific
    HTTP errors otherwise.
    """
    provider = _resolve_provider_id(select_provider_id(settings, language_code))
    return provider.synthesize(text, locale, settings)


def audio_filename(
    text: str,
    locale: str,
    settings: dict[str, Any] | None = None,
    language_code: str | None = None,
) -> str:
    """Deterministic filename, scoped per-provider so switching providers re-generates."""
    if settings is None:
        settings = get_settings()
    provider_id = select_provider_id(settings, language_code)
    return tts_providers.audio_filename(text, locale, provider_id)


def check_available(
    settings: dict[str, Any] | None = None,
    provider_id: str | None = None,
    language_code: str | None = None,
) -> dict[str, Any]:
    """Probe a provider's availability for the settings 'Test' button.

    If *provider_id* is given, check that one specifically. Otherwise resolve
    via the per-language map / default.
    """
    if settings is None:
        settings = get_settings()
    pid = provider_id or select_provider_id(settings, language_code)
    try:
        provider = _resolve_provider_id(pid)
    except ValueError as exc:
        return {"available": False, "error": str(exc)}
    return provider.check_available(settings, language_code)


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
    """
    provider_id = select_provider_id(settings, language_code)
    provider = tts_providers.get_provider(provider_id)

    def generate(text: str) -> str | None:
        if not text.strip():
            return None
        try:
            audio_bytes = provider.synthesize(text, locale, settings)
            filename = tts_providers.audio_filename(text, locale, provider_id)
            store_fn(filename, audio_bytes)
            return f"[sound:{filename}]"
        except Exception:  # noqa: BLE001 - best-effort; provider raises vary
            log.warning("TTS failed for %r", text[:50], exc_info=True)
            return None

    return generate
