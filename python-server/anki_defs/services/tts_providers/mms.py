"""Meta MMS-TTS provider (self-hosted via local sidecar).

Stub. The plan:
- Run MMS-TTS as a separate Python process loading
  facebook/mms-tts-{language}-script_latin via transformers.
- This module talks HTTP to that sidecar, receives WAV bytes, and
  converts to MP3 (ffmpeg or pydub).
- Particularly relevant for Kurmanji (kmr), where no commercial TTS
  vendor offers a native voice.

Once the sidecar is implemented, set ``AVAILABLE = True`` and replace
the stub body of ``synthesize()``.
"""

from __future__ import annotations

from typing import Any, ClassVar, Literal

from .base import ConfigField, TtsProvider


class MmsTtsProvider(TtsProvider):
    PROVIDER_ID: ClassVar[str] = "mms"
    DISPLAY_NAME: ClassVar[str] = "MMS-TTS (self-hosted, local sidecar)"
    # MMS-TTS ships per-language checkpoints — only claim what we'd
    # realistically run a sidecar for.
    SUPPORTED_LANGUAGES: ClassVar[list[str] | Literal["*"]] = ["kmr", "ckb", "ku"]
    REQUIRES_NETWORK: ClassVar[bool] = False
    AVAILABLE: ClassVar[bool] = False  # stub — flip when sidecar lands

    def config_schema(self) -> list[ConfigField]:
        return [
            {
                "key": "sidecarUrl",
                "label": "Sidecar URL",
                "type": "url",
                "placeholder": "http://localhost:5005",
                "required": True,
                "help": "URL of the local MMS-TTS sidecar process.",
            },
            {
                "key": "modelId",
                "label": "MMS model variant",
                "type": "select",
                "options": [
                    "kmr-script_latin",
                    "ckb-script_arabic",
                    "ku-script_latin",
                ],
                "required": False,
                "help": "Which MMS-TTS checkpoint to load (default: kmr-script_latin).",
            },
        ]

    def check_available(
        self, settings: dict[str, Any], language_code: str | None = None
    ) -> dict[str, Any]:
        return {
            "available": False,
            "error": "MMS-TTS sidecar provider is not yet implemented.",
        }

    def synthesize(
        self,
        text: str,
        locale: str,
        settings: dict[str, Any],
        voice: str | None = None,
    ) -> bytes:
        raise NotImplementedError("MMS-TTS sidecar is not wired up yet.")


PROVIDER = MmsTtsProvider()
