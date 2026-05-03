"""Base class and shared helpers for TTS providers.

Every provider is a subclass of ``TtsProvider`` and exposes a single
``PROVIDER`` instance from its module. Class-based (rather than module-as-
protocol) so pyright can statically verify that each provider satisfies
the contract.

Capabilities
------------
A provider declares which languages it can synthesize via either:
- ``SUPPORTED_LANGUAGES = "*"`` — claims support for any BCP-47 code, OR
- ``SUPPORTED_LANGUAGES = ["kmr", "ckb"]`` — explicit allowlist of base
  codes (region subtags fall back: ``es-MX`` matches ``es``).

Config schema
-------------
Each provider returns a list of ``ConfigField`` describing the inputs it
needs (sidecar URLs, voice/model selectors). The frontend uses this to
render a settings form per-provider; the dispatcher passes the resolved
config dict into ``synthesize()``.

Secrets are NOT in ``config_schema()`` — they are stored as top-level
settings fields (e.g. ``kurdishttsApiKey``) and pulled from settings by
the provider's own code. This mirrors how the AI providers each pull
``geminiApiKey``, ``claudeApiKey``, etc. directly from settings.
"""

from __future__ import annotations

import hashlib
from abc import ABC, abstractmethod
from typing import Any, ClassVar, Literal, TypedDict


class ConfigField(TypedDict, total=False):
    """Descriptor for a single config field rendered in the settings UI."""

    key: str  # field id within ttsProviderConfig[provider_id]
    label: str  # human-readable label
    type: Literal["string", "url", "secret", "select"]
    placeholder: str
    options: list[str]  # for type='select'
    required: bool
    help: str  # short help text


class TtsProvider(ABC):
    """Base class every provider implementation extends."""

    # Identity (set as class attributes on subclasses)
    PROVIDER_ID: ClassVar[str]
    DISPLAY_NAME: ClassVar[str]
    # Either "*" (any BCP-47 code) or an explicit allowlist of base codes.
    SUPPORTED_LANGUAGES: ClassVar[list[str] | Literal["*"]]
    REQUIRES_NETWORK: ClassVar[bool]
    # ``False`` for stubs not yet implemented — UI hides them or marks as
    # "coming soon" so users know the slot exists but isn't wired.
    AVAILABLE: ClassVar[bool]

    @abstractmethod
    def config_schema(self) -> list[ConfigField]:
        """Describe per-provider settings fields the UI should render."""

    @abstractmethod
    def check_available(
        self, settings: dict[str, Any], language_code: str | None = None
    ) -> dict[str, Any]:
        """Probe whether the provider is reachable + configured correctly.

        Returns ``{"available": True, ...}`` or ``{"available": False, "error": "..."}``.
        """

    @abstractmethod
    def synthesize(
        self,
        text: str,
        locale: str,
        settings: dict[str, Any],
        voice: str | None = None,
    ) -> bytes:
        """Generate MP3 bytes for *text* in *locale*.

        Raises provider-specific exceptions (httpx errors, ValueError for
        misconfiguration, NotImplementedError for stubs).
        """

    def reset_client(self) -> None:
        """Reset any cached HTTP client / loaded model. Default: no-op."""
        return

    # ------------------------------------------------------------------ #
    # Capability helpers — implemented on the base class so subclasses   #
    # don't have to re-derive them from SUPPORTED_LANGUAGES every time.  #
    # ------------------------------------------------------------------ #

    def supports_language(self, language_code: str) -> bool:
        """True iff this provider claims to handle *language_code* (BCP-47).

        Falls back from ``es-MX`` to ``es`` when the wildcard isn't in the list.
        """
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
        """Render static metadata for the /api/tts/providers endpoint."""
        return {
            "id": self.PROVIDER_ID,
            "displayName": self.DISPLAY_NAME,
            "supportedLanguages": self.SUPPORTED_LANGUAGES,
            "requiresNetwork": self.REQUIRES_NETWORK,
            "available": self.AVAILABLE,
            "configSchema": self.config_schema(),
        }


# ---------------------------------------------------------------------------
# Module-level helpers
# ---------------------------------------------------------------------------


def audio_filename(text: str, locale: str, provider_id: str) -> str:
    """Deterministic filename for media-folder dedup.

    Including ``provider_id`` in the hash means switching providers
    re-generates audio rather than reusing a different provider's file.
    """
    digest = hashlib.md5(f"{provider_id}|{locale}|{text}".encode()).hexdigest()
    return f"anki-defs-{digest}.mp3"
