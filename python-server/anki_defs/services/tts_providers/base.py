"""Base classes and shared helpers for TTS providers.

Every provider is a subclass of ``TtsProvider`` and exposes a single
``PROVIDER`` instance from its module. Class-based (rather than module-as-
protocol) so pyright can statically verify that each provider satisfies
the contract.

Capabilities
------------
``SUPPORTED_LANGUAGES`` is either ``"*"`` (any BCP-47 code) or an explicit
allowlist of base codes — region subtags fall back (``es-MX`` matches ``es``).

Config schema
-------------
``config_schema()`` returns ``ConfigField`` descriptors the UI uses to
render a per-provider settings form. Secrets are NOT in this schema:
they live as top-level settings fields (e.g. ``kurdishttsApiKey``) so
they round-trip through the existing keyring path, mirroring how the AI
transport pulls ``openRouterApiKey`` directly from settings.
"""

from __future__ import annotations

import hashlib
from abc import ABC, abstractmethod
from typing import Any, ClassVar, Literal, TypedDict

# Source-of-truth literal for provider ids. Keep in sync with
# `TtsProviderId` in shared/types.ts so the API contract narrows on both
# ends and adding a new provider forces updates everywhere it's used.
TtsProviderId = Literal["google", "mms", "kurdishtts", "openrouter"]


class TtsUsage(TypedDict):
    """What the gateway records for one synthesis call."""

    model: str
    cost: float | None  # USD; ``None`` = unpriced
    estimated: bool  # True when cost comes from a price table, not the vendor


class ConfigField(TypedDict, total=False):
    """Descriptor for a single config field rendered in the settings UI."""

    key: str  # field id within ttsProviderConfig[provider_id]
    label: str
    type: Literal["string", "url", "secret", "select"]
    placeholder: str
    options: list[str]  # for type='select'
    optionLabels: dict[str, str]  # optional display text per option value
    required: bool
    help: str


class TtsProvider(ABC):
    """Base class every provider implementation extends."""

    PROVIDER_ID: ClassVar[TtsProviderId]
    DISPLAY_NAME: ClassVar[str]
    SUPPORTED_LANGUAGES: ClassVar[list[str] | Literal["*"]]
    REQUIRES_NETWORK: ClassVar[bool]
    # Stubs set this to ``False`` so the UI can hide them or mark
    # "coming soon" without invoking ``synthesize`` (which would raise).
    AVAILABLE: ClassVar[bool]
    # File extension of the bytes returned by ``synthesize`` (no leading dot).
    # Anki plays wav and mp3 directly; other formats need conversion before
    # we can store them in the media folder.
    OUTPUT_EXT: ClassVar[str] = "mp3"

    @abstractmethod
    def config_schema(self) -> list[ConfigField]: ...

    @abstractmethod
    def check_available(
        self, settings: dict[str, Any], language_code: str | None = None
    ) -> dict[str, Any]: ...

    def list_voices(self, settings: dict[str, Any], locale: str) -> list[dict[str, Any]]:
        """Available voices for *locale* as ``[{id, displayName, gender, category}]``.

        Default: empty list. Providers with a discovery endpoint (Google
        Cloud TTS's ``/v1/voices``) override this so the UI can show
        checkboxes instead of free-form text. ``category`` is a coarse
        tier tag (``"Chirp3 HD"``, ``"Neural2"``, …) the UI uses to group;
        ``gender`` is ``"female" | "male" | "neutral"`` or absent.
        """
        return []

    @abstractmethod
    def synthesize(
        self,
        text: str,
        locale: str,
        settings: dict[str, Any],
        voice: str | None = None,
    ) -> bytes:
        """Generate MP3 bytes for *text* in *locale*.

        ``voice`` is the specific voice id the dispatcher picked for this
        call (random selection from the user's configured pool, see
        ``services/tts.pick_voice``). Providers that don't support voice
        selection (or ignore it) can leave the param unused.
        """

    def usage_for(self, text: str, settings: dict[str, Any], voice: str | None) -> TtsUsage:
        """Model label and cost to record after a successful synthesis.

        Default: unpriced (``cost=None``), model column carries the voice.
        Providers with a known price table override this (see ``openrouter``).
        """
        return {"model": voice or "", "cost": None, "estimated": False}

    def price_per_char(self, settings: dict[str, Any]) -> float | None:
        """USD per input character for what this provider will use now; ``None`` if unpriced."""
        return None

    def reset_client(self) -> None:
        return

    def label(self, settings: dict[str, Any]) -> str:
        """Human label for what this provider will use now (e.g. the configured model)."""
        return self.DISPLAY_NAME

    def allowed_voices(self, settings: dict[str, Any]) -> list[str] | None:
        """Voice ids an explicit request may name, or ``None`` if not restricted."""
        return None

    def supports_language(self, language_code: str) -> bool:
        supported = self.SUPPORTED_LANGUAGES
        if supported == "*":
            return True
        if language_code in supported:
            return True
        if "-" in language_code:
            base_code = language_code.split("-", 1)[0]
            if base_code in supported:
                return True
        return False

    def metadata(self) -> dict[str, Any]:
        return {
            "id": self.PROVIDER_ID,
            "displayName": self.DISPLAY_NAME,
            "supportedLanguages": self.SUPPORTED_LANGUAGES,
            "requiresNetwork": self.REQUIRES_NETWORK,
            "available": self.AVAILABLE,
            "configSchema": self.config_schema(),
        }


class StubTtsProvider(TtsProvider):
    """Placeholder for providers we've designed but not implemented yet.

    Concrete stub modules subclass this and supply only the metadata
    (``PROVIDER_ID``, ``DISPLAY_NAME``, ``SUPPORTED_LANGUAGES``, etc.) plus
    a ``config_schema()`` describing the fields the eventual UI will need.
    The stub gives a uniform ``"X is not yet implemented"`` response and a
    matching ``NotImplementedError`` for any caller that bypasses the
    ``AVAILABLE = False`` flag.
    """

    AVAILABLE: ClassVar[bool] = False

    def check_available(
        self, settings: dict[str, Any], language_code: str | None = None
    ) -> dict[str, Any]:
        return {
            "available": False,
            "error": f"{self.DISPLAY_NAME} provider is not yet implemented.",
        }

    def synthesize(
        self,
        text: str,
        locale: str,
        settings: dict[str, Any],
        voice: str | None = None,
    ) -> bytes:
        raise NotImplementedError(f"{self.DISPLAY_NAME} provider is not wired up yet.")


def audio_filename(
    text: str,
    locale: str,
    provider_id: str,
    voice: str | None = None,
    ext: str = "mp3",
) -> str:
    """Deterministic filename for media-folder dedup.

    Hash inputs: provider_id, locale, voice, text. Voice is included so
    a multi-voice random pool produces a different file per chosen voice
    (otherwise the second random pick would silently reuse the first
    voice's audio under the same name). Provider id is included so
    switching providers re-generates rather than reusing another
    provider's file. The extension is per-provider (some return wav,
    some mp3) and is intentionally NOT in the hash — same audio, same
    name regardless of how it's served.
    """
    voice_part = voice or ""
    digest = hashlib.md5(
        f"{provider_id}|{voice_part}|{locale}|{text}".encode(), usedforsecurity=False
    ).hexdigest()
    return f"anki-defs-{digest}.{ext}"
