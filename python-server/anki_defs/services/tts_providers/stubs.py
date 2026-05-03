"""Stub providers — designed but not yet wired to a real backend.

Each subclass declares its metadata and config schema so the UI knows
the slot exists and what fields it would need; ``StubTtsProvider``
supplies the not-implemented ``check_available`` / ``synthesize`` bodies.

When implementing one for real:
1. Move it into its own module (e.g. ``mms.py``).
2. Inherit ``TtsProvider`` directly instead of ``StubTtsProvider``.
3. Set ``AVAILABLE = True`` and replace the stub method bodies.
"""

from __future__ import annotations

from typing import ClassVar, Literal

from .base import ConfigField, StubTtsProvider, TtsProviderId


class MmsTtsProvider(StubTtsProvider):
    """Meta MMS-TTS via a local Python sidecar.

    The plan: run MMS-TTS as a separate process loading
    ``facebook/mms-tts-{kmr|ckb|ku}-script_{latin|arabic}`` via
    transformers; this provider posts text to it and receives WAV which
    we convert to MP3. Particularly relevant for Kurmanji where no
    commercial vendor offers a native voice.
    """

    PROVIDER_ID: ClassVar[TtsProviderId] = "mms"
    DISPLAY_NAME: ClassVar[str] = "MMS-TTS (self-hosted, local sidecar)"
    SUPPORTED_LANGUAGES: ClassVar[list[str] | Literal["*"]] = ["kmr", "ckb", "ku"]
    REQUIRES_NETWORK: ClassVar[bool] = False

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


class KurdishTtsProvider(StubTtsProvider):
    """kurdishtts.com — commercial Kurdish-specific TTS.

    Awaiting confirmation of API endpoint paths, auth, pricing, and
    output format. The API key is read from the top-level
    ``kurdishttsApiKey`` setting (stored via the keyring like other
    secrets), not from this provider's config blob.
    """

    PROVIDER_ID: ClassVar[TtsProviderId] = "kurdishtts"
    DISPLAY_NAME: ClassVar[str] = "kurdishtts.com"
    SUPPORTED_LANGUAGES: ClassVar[list[str] | Literal["*"]] = ["kmr", "ckb", "ku"]
    REQUIRES_NETWORK: ClassVar[bool] = True

    def config_schema(self) -> list[ConfigField]:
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


class OpenAiTtsProvider(StubTtsProvider):
    """OpenAI ``tts-1`` / ``tts-1-hd``.

    Caveat: OpenAI does not officially list Kurmanji as supported.
    Useful as a paid fallback for major Latin/Cyrillic/CJK languages
    where Cloud TTS is unavailable, but not a real solution for
    Kurmanji. API key lives in top-level ``ttsOpenaiApiKey``.
    """

    PROVIDER_ID: ClassVar[TtsProviderId] = "openai"
    DISPLAY_NAME: ClassVar[str] = "OpenAI TTS"
    SUPPORTED_LANGUAGES: ClassVar[list[str] | Literal["*"]] = "*"
    REQUIRES_NETWORK: ClassVar[bool] = True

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


MMS_PROVIDER = MmsTtsProvider()
KURDISHTTS_PROVIDER = KurdishTtsProvider()
OPENAI_PROVIDER = OpenAiTtsProvider()
