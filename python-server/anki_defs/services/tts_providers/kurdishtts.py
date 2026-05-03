"""kurdishtts.com provider (Kurdish-specific commercial TTS).

Stub. Awaiting confirmation of:
- API endpoint paths and auth model
- Pricing tier
- Output format (MP3 vs WAV) and sample rate

Once verified, implement ``synthesize()`` and flip ``AVAILABLE`` to True.
The API key is read from the top-level ``kurdishttsApiKey`` setting
(stored in the system keyring like other secrets).
"""

from __future__ import annotations

from typing import Any, ClassVar, Literal

from .base import ConfigField, TtsProvider


class KurdishTtsProvider(TtsProvider):
    PROVIDER_ID: ClassVar[str] = "kurdishtts"
    DISPLAY_NAME: ClassVar[str] = "kurdishtts.com"
    SUPPORTED_LANGUAGES: ClassVar[list[str] | Literal["*"]] = ["kmr", "ckb", "ku"]
    REQUIRES_NETWORK: ClassVar[bool] = True
    AVAILABLE: ClassVar[bool] = False  # stub

    def config_schema(self) -> list[ConfigField]:
        # API key is a top-level secret (kurdishttsApiKey), not in this blob.
        return [
            {
                "key": "voice",
                "label": "Voice",
                "type": "string",
                "placeholder": "(provider default)",
                "required": False,
                "help": "Optional voice name from the kurdishtts.com catalogue.",
            },
        ]

    def check_available(
        self, settings: dict[str, Any], language_code: str | None = None
    ) -> dict[str, Any]:
        return {
            "available": False,
            "error": "kurdishtts.com provider is not yet implemented.",
        }

    def synthesize(
        self,
        text: str,
        locale: str,
        settings: dict[str, Any],
        voice: str | None = None,
    ) -> bytes:
        raise NotImplementedError("kurdishtts.com provider is not wired up yet.")


PROVIDER = KurdishTtsProvider()
