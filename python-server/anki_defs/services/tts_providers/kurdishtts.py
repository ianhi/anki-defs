"""kurdishtts.com — commercial Kurdish-specific TTS.

The contract below was reverse-engineered from a working community
integration on GitHub (snewportAce/En-Sorani/tts_sorani.py); kurdishtts.com
does not publish official REST API docs. Email service@kurdishtts.com to
confirm before depending on it for anything important — the
``/api/tts-proxy`` URL looks like a frontend-internal endpoint that could
change without notice.

Verified contract:
    POST https://www.kurdishtts.com/api/tts-proxy
    Header: x-api-key: <KEY>
    Body:   {"text": str, "speaker_id": str, "format": "wav" | "mp3"}
    Response: raw audio bytes (no JSON wrapper, no base64)

Unverified-but-attempted: ``format=mp3`` (only ``wav`` is confirmed in the
community source). If MP3 synthesis returns 4xx, fall back to ``wav`` —
Anki plays both. Voice ids follow the pattern ``<dialect>_<number>`` (e.g.
``sorani_85``, ``kurmanji_3``); no public list exists, so users must pick
one in Settings ► Anki ► TTS or accept the per-locale default below.
"""

from __future__ import annotations

import logging
from typing import Any, ClassVar, Literal

import httpx

from ..routes._helpers import format_http_error
from .base import ConfigField, TtsProvider, TtsProviderId

log = logging.getLogger(__name__)

_TTS_URL = "https://www.kurdishtts.com/api/tts-proxy"

# Defaults when the user hasn't picked a voice. Numbers chosen from the
# community-reported pattern; users with paid accounts will want to set
# their own voice id from kurdishtts.com's catalogue.
_DEFAULT_VOICE_BY_DIALECT = {
    "kmr": "kurmanji_1",
    "ckb": "sorani_1",
    "ku": "kurmanji_1",
}


class KurdishTtsProvider(TtsProvider):
    PROVIDER_ID: ClassVar[TtsProviderId] = "kurdishtts"
    DISPLAY_NAME: ClassVar[str] = "kurdishtts.com"
    SUPPORTED_LANGUAGES: ClassVar[list[str] | Literal["*"]] = ["kmr", "ckb", "ku"]
    REQUIRES_NETWORK: ClassVar[bool] = True
    AVAILABLE: ClassVar[bool] = True

    def __init__(self) -> None:
        self._client: httpx.Client | None = None

    def _get_client(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(timeout=30.0)
        return self._client

    def reset_client(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    @staticmethod
    def _api_key(settings: dict[str, Any]) -> str:
        return settings.get("kurdishttsApiKey", "") or ""

    @staticmethod
    def _resolve_voice(settings: dict[str, Any], locale: str) -> str:
        cfg = (settings.get("ttsProviderConfig") or {}).get("kurdishtts") or {}
        voice = cfg.get("voice")
        if isinstance(voice, str) and voice.strip():
            return voice.strip()
        base = locale.split("-", 1)[0]
        return _DEFAULT_VOICE_BY_DIALECT.get(base, "kurmanji_1")

    def config_schema(self) -> list[ConfigField]:
        return [
            {
                "key": "voice",
                "label": "Voice (speaker_id)",
                "type": "string",
                "placeholder": "kurmanji_1",
                "required": False,
                "help": (
                    "Speaker id from the kurdishtts.com catalogue, e.g. "
                    "'kurmanji_3' or 'sorani_85'. Pattern is "
                    "<dialect>_<number>. Find available ids in your "
                    "kurdishtts.com account; defaults to kurmanji_1 / sorani_1."
                ),
            },
        ]

    def check_available(
        self, settings: dict[str, Any], language_code: str | None = None
    ) -> dict[str, Any]:
        api_key = self._api_key(settings)
        if not api_key:
            return {"available": False, "error": "No kurdishtts.com API key configured"}
        # No dedicated probe endpoint published. Synthesize a one-character
        # payload as the cheapest way to confirm key + endpoint + voice id.
        voice = self._resolve_voice(settings, language_code or "kmr")
        try:
            resp = self._get_client().post(
                _TTS_URL,
                headers={"x-api-key": api_key, "Content-Type": "application/json"},
                json={"text": ".", "speaker_id": voice, "format": "mp3"},
            )
            resp.raise_for_status()
            return {"available": True, "voice": voice}
        except httpx.HTTPError as exc:
            return {"available": False, "error": format_http_error(exc)}

    def synthesize(
        self,
        text: str,
        locale: str,
        settings: dict[str, Any],
    ) -> bytes:
        api_key = self._api_key(settings)
        if not api_key:
            raise ValueError("kurdishtts.com requires kurdishttsApiKey")
        voice = self._resolve_voice(settings, locale)
        resp = self._get_client().post(
            _TTS_URL,
            headers={"x-api-key": api_key, "Content-Type": "application/json"},
            json={"text": text, "speaker_id": voice, "format": "mp3"},
        )
        resp.raise_for_status()
        return resp.content


PROVIDER = KurdishTtsProvider()
