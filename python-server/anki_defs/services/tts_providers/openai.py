"""OpenAI TTS provider (multilingual ``tts-1`` / ``tts-1-hd``).

Stub. Once implemented:
- Use top-level ``ttsOpenaiApiKey`` setting (separate from any future
  OpenAI chat key — keeps concerns isolated).
- Endpoint: POST https://api.openai.com/v1/audio/speech
- Model: ``tts-1`` (fast) or ``tts-1-hd`` (higher quality)
- Voices: alloy, echo, fable, onyx, nova, shimmer
- Output: MP3 by default, no extra config needed.

Caveat: OpenAI does not officially list Kurmanji as supported. Useful as
a paid fallback for major Latin/Cyrillic/CJK languages where Cloud TTS
is unavailable, but not a real solution for Kurmanji.
"""

from __future__ import annotations

from typing import Any, ClassVar, Literal

from .base import ConfigField, TtsProvider


class OpenAiTtsProvider(TtsProvider):
    PROVIDER_ID: ClassVar[str] = "openai"
    DISPLAY_NAME: ClassVar[str] = "OpenAI TTS"
    SUPPORTED_LANGUAGES: ClassVar[list[str] | Literal["*"]] = "*"
    REQUIRES_NETWORK: ClassVar[bool] = True
    AVAILABLE: ClassVar[bool] = False  # stub

    def config_schema(self) -> list[ConfigField]:
        return [
            {
                "key": "model",
                "label": "Model",
                "type": "select",
                "options": ["tts-1", "tts-1-hd"],
                "required": False,
                "help": "tts-1 is faster and cheaper; tts-1-hd is higher fidelity.",
            },
            {
                "key": "voice",
                "label": "Voice",
                "type": "select",
                "options": ["alloy", "echo", "fable", "onyx", "nova", "shimmer"],
                "required": False,
                "help": "Default: alloy.",
            },
        ]

    def check_available(
        self, settings: dict[str, Any], language_code: str | None = None
    ) -> dict[str, Any]:
        return {
            "available": False,
            "error": "OpenAI TTS provider is not yet implemented.",
        }

    def synthesize(
        self,
        text: str,
        locale: str,
        settings: dict[str, Any],
        voice: str | None = None,
    ) -> bytes:
        raise NotImplementedError("OpenAI TTS provider is not wired up yet.")


PROVIDER = OpenAiTtsProvider()
