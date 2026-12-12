"""OpenRouter text-to-speech provider (``POST /api/v1/audio/speech``).

Uses the same ``openRouterApiKey`` as the AI transport; there is no separate
secret. The response body is raw MP3 bytes (not JSON).

Models, voices and per-character prices live in ``shared/data/tts-models.json``
so the Settings UI renders the same list. OpenRouter reports no per-request
cost for speech (``/generation`` 404s for ``gen-tts-*`` ids), so cost is
*estimated* as ``len(text) * pricePerChar`` (code points; Bengali ``বাড়ি`` is 5).
Gemini TTS models only emit raw PCM and are deliberately not offered.

Never call ``synthesize`` directly: ``services/gateway.synthesize_speech`` owns
the breaker and usage recording.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any, ClassVar, Literal

import httpx

from ...config import DATA_DIR
from .base import ConfigField, TtsProvider, TtsProviderId, TtsUsage

log = logging.getLogger(__name__)

SPEECH_URL = "https://openrouter.ai/api/v1/audio/speech"
_TIMEOUT = 60.0


@dataclass(frozen=True)
class TtsModel:
    id: str
    name: str
    price_per_char: float  # USD per input character
    voices: tuple[str, ...]
    default_voice: str


def _load() -> tuple[dict[str, TtsModel], str]:
    with open(DATA_DIR / "tts-models.json", encoding="utf-8") as f:
        raw = json.load(f)
    models = {
        m["id"]: TtsModel(
            id=m["id"],
            name=m["name"],
            price_per_char=float(m["pricePerChar"]),
            voices=tuple(m["voices"]),
            default_voice=m["defaultVoice"],
        )
        for m in raw["models"]
    }
    default = raw["default"]
    if default not in models:
        raise ValueError(f"default TTS model {default!r} not in tts-models.json")
    for m in models.values():
        if m.default_voice not in m.voices:
            raise ValueError(f"{m.id}: defaultVoice not in voices")
    return models, default


TTS_MODELS, DEFAULT_MODEL = _load()


def estimate_cost(model: TtsModel, text: str) -> float:
    return len(text) * model.price_per_char


def _label(m: TtsModel) -> str:
    return f"{m.name} · ${m.price_per_char * 1_000_000:g}/M chars"


class OpenRouterTtsProvider(TtsProvider):
    PROVIDER_ID: ClassVar[TtsProviderId] = "openrouter"
    DISPLAY_NAME: ClassVar[str] = "OpenRouter TTS"
    SUPPORTED_LANGUAGES: ClassVar[list[str] | Literal["*"]] = "*"
    REQUIRES_NETWORK: ClassVar[bool] = True
    AVAILABLE: ClassVar[bool] = True

    def __init__(self) -> None:
        self._client: httpx.Client | None = None

    def _get_client(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(timeout=_TIMEOUT)
        return self._client

    def reset_client(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    @staticmethod
    def _model(settings: dict[str, Any]) -> TtsModel:
        cfg = (settings.get("ttsProviderConfig") or {}).get("openrouter") or {}
        model_id = cfg.get("model") or DEFAULT_MODEL
        model = TTS_MODELS.get(model_id)
        if model is None:
            raise ValueError(f"Unknown OpenRouter TTS model: '{model_id}'")
        return model

    def price_per_char(self, settings: dict[str, Any]) -> float | None:
        try:
            return self._model(settings).price_per_char
        except ValueError:
            return None

    def config_schema(self) -> list[ConfigField]:
        return [
            {
                "key": "model",
                "label": "Model",
                "type": "select",
                "options": list(TTS_MODELS),
                "optionLabels": {m.id: _label(m) for m in TTS_MODELS.values()},
                "required": False,
                "help": "Billed per character. Each model has its own voices.",
            }
        ]

    def check_available(
        self, settings: dict[str, Any], language_code: str | None = None
    ) -> dict[str, Any]:
        # No paid probe: availability means the shared OpenRouter key exists.
        if not settings.get("openRouterApiKey"):
            return {"available": False, "error": "No OpenRouter API key configured"}
        return {"available": True}

    def list_voices(self, settings: dict[str, Any], locale: str) -> list[dict[str, Any]]:
        # Only the configured model's voices: a voice from another model is rejected.
        m = self._model(settings)
        return [
            {
                "id": v,
                "displayName": v,
                "gender": None,
                "category": m.name,
                "isDefault": v == m.default_voice,
            }
            for v in m.voices
        ]

    def label(self, settings: dict[str, Any]) -> str:
        try:
            return self._model(settings).name
        except ValueError:
            return self.DISPLAY_NAME

    def allowed_voices(self, settings: dict[str, Any]) -> list[str] | None:
        return list(self._model(settings).voices)

    def usage_for(self, text: str, settings: dict[str, Any], voice: str | None) -> TtsUsage:
        model = self._model(settings)
        return {"model": model.id, "cost": estimate_cost(model, text), "estimated": True}

    def synthesize(
        self,
        text: str,
        locale: str,
        settings: dict[str, Any],
        voice: str | None = None,
    ) -> bytes:
        api_key = settings.get("openRouterApiKey") or ""
        if not api_key:
            raise ValueError("OpenRouter TTS requires openRouterApiKey")
        model = self._model(settings)
        chosen = voice or model.default_voice
        if chosen not in model.voices:
            log.warning(
                "Voice %r is not offered by %s; using its default %r",
                chosen,
                model.id,
                model.default_voice,
            )
            chosen = model.default_voice
        resp = self._get_client().post(
            SPEECH_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": model.id,
                "input": text,
                "voice": chosen,
                "response_format": "mp3",
            },
        )
        resp.raise_for_status()
        if not resp.content:
            raise ValueError("OpenRouter TTS returned an empty audio body")
        return resp.content


PROVIDER = OpenRouterTtsProvider()
