"""TTS provider registry.

Each provider module exposes a single ``PROVIDER`` instance subclassing
``base.TtsProvider``. The dispatcher in ``services/tts.py`` looks up
providers by id and routes synthesis calls per-language.

Provider modules MUST be cheap to import — heavy dependencies (torch,
transformers, etc.) belong inside method bodies so the registry can list
a provider without paying its load cost.
"""

from . import google, kurdishtts, mms, openai
from .base import TtsProvider

# Source of truth. Order matters when multiple providers can serve the same
# language: when no explicit per-language mapping exists, the dispatcher
# falls back to ``ttsDefaultProvider``.
ALL_PROVIDERS: list[TtsProvider] = [
    google.PROVIDER,
    mms.PROVIDER,
    kurdishtts.PROVIDER,
    openai.PROVIDER,
]
PROVIDERS_BY_ID: dict[str, TtsProvider] = {p.PROVIDER_ID: p for p in ALL_PROVIDERS}


def get_provider(provider_id: str) -> TtsProvider:
    """Look up a provider by id. Raises ``KeyError`` if unknown."""
    return PROVIDERS_BY_ID[provider_id]


def list_providers_for_language(language_code: str) -> list[TtsProvider]:
    """Return providers that claim support for ``language_code`` (BCP-47)."""
    return [p for p in ALL_PROVIDERS if p.supports_language(language_code)]


def reset_clients() -> None:
    """Reset cached clients across all providers (called on settings save)."""
    for provider in ALL_PROVIDERS:
        try:
            provider.reset_client()
        except Exception:  # noqa: BLE001 - best-effort cleanup
            pass


__all__ = [
    "ALL_PROVIDERS",
    "PROVIDERS_BY_ID",
    "TtsProvider",
    "get_provider",
    "list_providers_for_language",
    "reset_clients",
]
