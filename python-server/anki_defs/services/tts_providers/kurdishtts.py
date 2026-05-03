"""kurdishtts.com — commercial Kurdish TTS for Sorani and Kurmanji.

Official API contract (from kurdishtts.com docs):

    POST https://www.kurdishtts.com/api/tts-proxy
    Header: x-api-key: <KEY>
    Body:
        text:               str (required)
        speaker_id:         str (required) — e.g. "sorani_1", "kurmanji_236"
        model_version:      "v3" | "v4"   (optional; default "v3")
        speed:              float 0.25-4.0 (optional; default 1.0)
        include_timestamps: bool          (v4 only; we don't use it)
    Response: ``audio/wav`` bytes (always — there is no MP3 option)

Two model versions exist with separate speaker pools:
- v3 (default): up to 198 voices on paid tiers, 4 free
- v4 (latest): up to 664 voices on Pro, 4 free; better quality

We default to v4 (the latest model). Free tier defaults are
``sorani_1`` and ``kurmanji_236`` per the docs. Users with paid plans
configure their own voice ids per-language in Settings.
"""

from __future__ import annotations

import logging
from typing import Any, ClassVar, Literal

import httpx

from ..routes._helpers import format_http_error
from .base import ConfigField, TtsProvider, TtsProviderId

log = logging.getLogger(__name__)

_TTS_URL = "https://www.kurdishtts.com/api/tts-proxy"

# Free-tier defaults straight from the official docs. Paid-tier users
# pick their own per-language pool in Settings → Anki → TTS.
_DEFAULT_VOICE_BY_DIALECT = {
    "kmr": "kurmanji_236",
    "ckb": "sorani_1",
    "ku": "kurmanji_236",
}


class KurdishTtsProvider(TtsProvider):
    PROVIDER_ID: ClassVar[TtsProviderId] = "kurdishtts"
    DISPLAY_NAME: ClassVar[str] = "kurdishtts.com"
    SUPPORTED_LANGUAGES: ClassVar[list[str] | Literal["*"]] = ["kmr", "ckb", "ku"]
    REQUIRES_NETWORK: ClassVar[bool] = True
    AVAILABLE: ClassVar[bool] = True
    OUTPUT_EXT: ClassVar[str] = "wav"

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
    def _provider_cfg(settings: dict[str, Any]) -> dict[str, Any]:
        return (settings.get("ttsProviderConfig") or {}).get("kurdishtts") or {}

    @staticmethod
    def _default_voice_for(locale: str) -> str:
        return _DEFAULT_VOICE_BY_DIALECT.get(
            locale.split("-", 1)[0], "kurmanji_236"
        )

    def config_schema(self) -> list[ConfigField]:
        return [
            {
                "key": "modelVersion",
                "label": "Model version",
                "type": "select",
                "options": ["v4", "v3"],
                "required": False,
                "help": (
                    "v4 (latest) has 664 voices on Pro plans and better quality. "
                    "v3 has 198 voices. Each version has its own speaker_id pool — "
                    "switching versions usually means picking different voices."
                ),
            },
            {
                "key": "speed",
                "label": "Speed",
                "type": "string",
                "placeholder": "1.0",
                "required": False,
                "help": (
                    "Speech speed multiplier (0.25–4.0). 1.0 is normal, 0.75 is "
                    "good for language learners, 0.5 is half-speed. Native-quality "
                    "slow speech, not playback-rate slowdown."
                ),
            },
        ]

    def _build_body(
        self,
        text: str,
        locale: str,
        settings: dict[str, Any],
        voice: str | None,
    ) -> dict[str, Any]:
        cfg = self._provider_cfg(settings)
        body: dict[str, Any] = {
            "text": text,
            "speaker_id": voice or self._default_voice_for(locale),
        }
        model_version = cfg.get("modelVersion")
        if isinstance(model_version, str) and model_version.strip():
            body["model_version"] = model_version.strip()
        else:
            body["model_version"] = "v4"
        speed_raw = cfg.get("speed")
        if isinstance(speed_raw, (int, float)):
            body["speed"] = float(speed_raw)
        elif isinstance(speed_raw, str) and speed_raw.strip():
            try:
                body["speed"] = float(speed_raw)
            except ValueError:
                pass  # silently drop; UI will surface a malformed value
        return body

    def check_available(
        self, settings: dict[str, Any], language_code: str | None = None
    ) -> dict[str, Any]:
        api_key = self._api_key(settings)
        if not api_key:
            return {"available": False, "error": "No kurdishtts.com API key configured"}
        # No dedicated probe endpoint published. A one-character synthesis
        # is the cheapest way to confirm key + speaker_id work.
        try:
            resp = self._get_client().post(
                _TTS_URL,
                headers={"x-api-key": api_key, "Content-Type": "application/json"},
                json=self._build_body(".", language_code or "kmr", settings, None),
            )
            resp.raise_for_status()
            return {"available": True}
        except httpx.HTTPError as exc:
            return {"available": False, "error": format_http_error(exc)}

    def synthesize(
        self,
        text: str,
        locale: str,
        settings: dict[str, Any],
        voice: str | None = None,
    ) -> bytes:
        api_key = self._api_key(settings)
        if not api_key:
            raise ValueError("kurdishtts.com requires kurdishttsApiKey")
        resp = self._get_client().post(
            _TTS_URL,
            headers={"x-api-key": api_key, "Content-Type": "application/json"},
            json=self._build_body(text, locale, settings, voice),
        )
        resp.raise_for_status()
        return resp.content


PROVIDER = KurdishTtsProvider()
