"""TTS dispatcher.

Single entry point for embedded-audio synthesis. Routes per-language to
the configured provider (``ttsProviderByLanguage``), falling back to
``ttsDefaultProvider``. Importers should always go through this module
rather than calling a specific provider directly — that's what makes
multi-provider config transparent to the rest of the app.
"""

from __future__ import annotations

import logging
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
