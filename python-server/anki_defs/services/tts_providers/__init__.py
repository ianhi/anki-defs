"""TTS provider registry.

Each provider exposes a single ``PROVIDER`` instance subclassing
``base.TtsProvider``. The dispatcher in ``services/tts.py`` looks
providers up by id and routes synthesis calls per-language.

Provider modules MUST be cheap to import — heavy dependencies (torch,
transformers, etc.) belong inside method bodies so the registry can list
a provider without paying its load cost.
"""

import logging

import httpx

from .base import TtsProvider, TtsProviderId, audio_filename
from .google import PROVIDER as _google
from .stubs import KURDISHTTS_PROVIDER as _kurdishtts
from .stubs import MMS_PROVIDER as _mms
from .stubs import OPENAI_PROVIDER as _openai

log = logging.getLogger(__name__)

ALL_PROVIDERS: list[TtsProvider] = [_google, _mms, _kurdishtts, _openai]
PROVIDERS_BY_ID: dict[str, TtsProvider] = {p.PROVIDER_ID: p for p in ALL_PROVIDERS}


def get_provider(provider_id: str) -> TtsProvider:
    return PROVIDERS_BY_ID[provider_id]


def list_providers_for_language(language_code: str) -> list[TtsProvider]:
    return [p for p in ALL_PROVIDERS if p.supports_language(language_code)]


def reset_clients() -> None:
    """Reset cached clients across providers (called on settings save)."""
    for provider in ALL_PROVIDERS:
        try:
            provider.reset_client()
        except (httpx.HTTPError, OSError, RuntimeError) as exc:
            log.warning("Failed to reset %s client: %s", provider.PROVIDER_ID, exc)


__all__ = [
    "ALL_PROVIDERS",
    "PROVIDERS_BY_ID",
    "TtsProvider",
    "TtsProviderId",
    "audio_filename",
    "get_provider",
    "list_providers_for_language",
    "reset_clients",
]
