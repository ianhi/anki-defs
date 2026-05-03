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
providers each pull ``geminiApiKey`` etc. directly from settings.
"""

from __future__ import annotations

import hashlib
from abc import ABC, abstractmethod
from typing import Any, ClassVar, Literal, TypedDict

# Source-of-truth literal for provider ids. Keep in sync with
# `TtsProviderId` in shared/types.ts so the API contract narrows on both
# ends and adding a new provider forces updates everywhere it's used.
TtsProviderId = Literal["google", "mms", "kurdishtts", "openai"]


class ConfigField(TypedDict, total=False):
    """Descriptor for a single config field rendered in the settings UI."""

    key: str  # field id within ttsProviderConfig[provider_id]
    label: str
    type: Literal["string", "url", "secret", "select"]
    placeholder: str
    options: list[str]  # for type='select'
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

    @abstractmethod
    def config_schema(self) -> list[ConfigField]: ...

    @abstractmethod
    def check_available(
        self, settings: dict[str, Any], language_code: str | None = None
    ) -> dict[str, Any]: ...

    @abstractmethod
    def synthesize(
        self,
        text: str,
        locale: str,
        settings: dict[str, Any],
    ) -> bytes: ...

    def reset_client(self) -> None:
        return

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
    ) -> bytes:
        raise NotImplementedError(
            f"{self.DISPLAY_NAME} provider is not wired up yet."
        )


def audio_filename(text: str, locale: str, provider_id: str) -> str:
    """Deterministic filename for media-folder dedup, namespaced per provider.

    Including ``provider_id`` in the hash means switching providers
    re-generates audio rather than reusing a different provider's file.
    """
    digest = hashlib.md5(
        f"{provider_id}|{locale}|{text}".encode(), usedforsecurity=False
    ).hexdigest()
    return f"anki-defs-{digest}.mp3"
