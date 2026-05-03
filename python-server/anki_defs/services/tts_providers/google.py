"""Google Cloud Text-to-Speech provider.

Reuses the user's Gemini API key (same GCP project — they enable Cloud
TTS API on the same key). Outputs MP3 at 24 kHz mono.
"""

from __future__ import annotations

import base64
import logging
from typing import Any, ClassVar, Literal

import httpx

from .base import ConfigField, TtsProvider

log = logging.getLogger(__name__)

_SYNTHESIZE_URL = "https://texttospeech.googleapis.com/v1/text:synthesize"
_VOICES_URL = "https://texttospeech.googleapis.com/v1/voices"


class GoogleTtsProvider(TtsProvider):
    PROVIDER_ID: ClassVar[str] = "google"
    DISPLAY_NAME: ClassVar[str] = "Google Cloud TTS"
    SUPPORTED_LANGUAGES: ClassVar[list[str] | Literal["*"]] = "*"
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
        """Cloud TTS reuses the Gemini key (same GCP project)."""
        return settings.get("geminiApiKey", "") or ""

    def config_schema(self) -> list[ConfigField]:
        # Google reuses geminiApiKey — no provider-specific config needed.
        return []

    def check_available(
        self, settings: dict[str, Any], language_code: str | None = None
    ) -> dict[str, Any]:
        api_key = self._api_key(settings)
        if not api_key:
            return {"available": False, "error": "No Gemini API key configured"}
        try:
            resp = self._get_client().get(_VOICES_URL, params={"key": api_key})
            if resp.status_code == 200:
                voices = resp.json().get("voices", [])
                return {"available": True, "voiceCount": len(voices)}
            is_json = resp.headers.get("content-type", "").startswith("application/json")
            body = resp.json() if is_json else {}
            error_msg = body.get("error", {}).get("message", resp.text[:200])
            return {"available": False, "error": error_msg}
        except httpx.HTTPError as exc:
            return {"available": False, "error": str(exc)}

    def synthesize(
        self,
        text: str,
        locale: str,
        settings: dict[str, Any],
        voice: str | None = None,
    ) -> bytes:
        api_key = self._api_key(settings)
        if not api_key:
            raise ValueError("Google TTS requires a Gemini API key (same GCP project)")

        voice_block: dict[str, Any] = {"languageCode": locale}
        if voice:
            voice_block["name"] = voice

        body = {
            "input": {"text": text},
            "voice": voice_block,
            "audioConfig": {
                "audioEncoding": "MP3",
                "sampleRateHertz": 24000,
            },
        }
        resp = self._get_client().post(_SYNTHESIZE_URL, params={"key": api_key}, json=body)
        resp.raise_for_status()
        audio_b64 = resp.json()["audioContent"]
        return base64.b64decode(audio_b64)


PROVIDER = GoogleTtsProvider()
