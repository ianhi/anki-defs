"""TTS dispatcher.

Single entry point for embedded-audio synthesis. Routes per-language to
the configured provider (``ttsProviderByLanguage``), falling back to
``ttsDefaultProvider``. Importers should always go through this module
rather than calling a specific provider directly — that's what makes
multi-provider config transparent to the rest of the app.

Public API
----------
- ``is_enabled(settings)`` — global on/off
- ``synthesize(text, locale, settings, language_code=None)`` — returns MP3 bytes
- ``audio_filename(text, locale, settings, language_code=None)`` — dedup filename
- ``check_available(settings, provider_id=None, language_code=None)`` — settings UI
- ``list_providers()`` — registry metadata for the settings UI
- ``reset_clients()`` — settings-save hook
"""

from __future__ import annotations

import logging
from typing import Any

from . import tts_providers
from .settings import get_settings
from .tts_providers import TtsProvider
from .tts_providers import base as _base

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Provider selection
# ---------------------------------------------------------------------------


def _select_provider_id(
    settings: dict[str, Any], language_code: str | None
) -> str:
    """Pick a provider id for *language_code*, falling back to the default."""
    by_lang: dict[str, str] = settings.get("ttsProviderByLanguage") or {}
    if language_code and language_code in by_lang:
        return by_lang[language_code]
    if language_code and "-" in language_code:
        # es-MX -> es fallback for the per-language map
        base_code = language_code.split("-", 1)[0]
        if base_code in by_lang:
            return by_lang[base_code]
    return settings.get("ttsDefaultProvider") or "google"


def _resolve_provider(
    settings: dict[str, Any], provider_id: str | None, language_code: str | None
) -> TtsProvider:
    pid = provider_id or _select_provider_id(settings, language_code)
    try:
        return tts_providers.get_provider(pid)
    except KeyError as exc:
        raise ValueError(f"Unknown TTS provider: {pid!r}") from exc


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def is_enabled(settings: dict[str, Any] | None = None) -> bool:
    """Whether embedded TTS is enabled at all."""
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
    provider = _resolve_provider(settings, None, language_code)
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
    provider_id = _select_provider_id(settings, language_code)
    return _base.audio_filename(text, locale, provider_id)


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
    try:
        provider = _resolve_provider(settings, provider_id, language_code)
    except ValueError as exc:
        return {"available": False, "error": str(exc)}
    return provider.check_available(settings, language_code)


def list_providers() -> list[dict[str, Any]]:
    """Static metadata for every registered provider."""
    return [p.metadata() for p in tts_providers.ALL_PROVIDERS]


def reset_clients() -> None:
    """Reset cached HTTP clients across all providers."""
    tts_providers.reset_clients()
