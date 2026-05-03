"""Tests for the multi-provider TTS dispatcher."""

from __future__ import annotations

from typing import Any, ClassVar, Literal, cast

import pytest

from anki_defs.services import tts
from anki_defs.services.tts_providers import TtsProvider, TtsProviderId
from anki_defs.services.tts_providers.base import ConfigField


class FakeProvider(TtsProvider):
    """Test double that records calls and returns canned bytes."""

    # Test ids deliberately fall outside the production `TtsProviderId` union;
    # cast here so pyright accepts them while the production registry stays narrow.
    PROVIDER_ID: ClassVar[TtsProviderId] = cast(TtsProviderId, "fake")
    DISPLAY_NAME: ClassVar[str] = "Fake Provider"
    SUPPORTED_LANGUAGES: ClassVar[list[str] | Literal["*"]] = ["kmr", "es"]
    REQUIRES_NETWORK: ClassVar[bool] = False
    AVAILABLE: ClassVar[bool] = True

    def __init__(self, audio: bytes = b"FAKE_MP3") -> None:
        self.audio = audio
        self.calls: list[tuple[str, str, str | None]] = []

    def config_schema(self) -> list[ConfigField]:
        return []

    def check_available(
        self, settings: dict[str, Any], language_code: str | None = None
    ) -> dict[str, Any]:
        return {"available": True}

    def synthesize(
        self,
        text: str,
        locale: str,
        settings: dict[str, Any],
        voice: str | None = None,
    ) -> bytes:
        self.calls.append((text, locale, voice))
        return self.audio


class WildcardProvider(FakeProvider):
    PROVIDER_ID: ClassVar[TtsProviderId] = cast(TtsProviderId, "wild")
    SUPPORTED_LANGUAGES: ClassVar[list[str] | Literal["*"]] = "*"


@pytest.fixture
def fake_registry(monkeypatch: pytest.MonkeyPatch) -> dict[str, FakeProvider]:
    """Replace the real registry with two test doubles."""
    fake = FakeProvider()
    wild = WildcardProvider()
    by_id = {fake.PROVIDER_ID: fake, wild.PROVIDER_ID: wild}
    monkeypatch.setattr(tts.tts_providers, "ALL_PROVIDERS", [fake, wild])
    monkeypatch.setattr(tts.tts_providers, "PROVIDERS_BY_ID", by_id)
    return by_id


# ---------------------------------------------------------------------------
# _select_provider_id
# ---------------------------------------------------------------------------


def test_select_provider_explicit_per_language() -> None:
    settings = {
        "ttsDefaultProvider": "wild",
        "ttsProviderByLanguage": {"kmr": "fake"},
    }
    assert tts.select_provider_id(settings, "kmr") == "fake"


def test_select_provider_falls_back_to_default() -> None:
    settings = {
        "ttsDefaultProvider": "wild",
        "ttsProviderByLanguage": {"kmr": "fake"},
    }
    assert tts.select_provider_id(settings, "es-MX") == "wild"


def test_select_provider_strips_region_subtag() -> None:
    """es-MX should match an explicit `es` mapping when es-MX itself isn't listed."""
    settings = {
        "ttsDefaultProvider": "wild",
        "ttsProviderByLanguage": {"es": "fake"},
    }
    assert tts.select_provider_id(settings, "es-MX") == "fake"


def test_select_provider_default_when_no_language() -> None:
    settings = {
        "ttsDefaultProvider": "wild",
        "ttsProviderByLanguage": {"kmr": "fake"},
    }
    assert tts.select_provider_id(settings, None) == "wild"


def test_select_provider_hardcoded_google_when_default_missing() -> None:
    """Backward compat for installs that pre-date ttsDefaultProvider."""
    assert tts.select_provider_id({}, None) == "google"


# ---------------------------------------------------------------------------
# synthesize() routing
# ---------------------------------------------------------------------------


def test_synthesize_routes_to_per_language_provider(
    fake_registry: dict[str, FakeProvider],
) -> None:
    fake = fake_registry["fake"]
    settings = {
        "ttsDefaultProvider": "wild",
        "ttsProviderByLanguage": {"kmr": "fake"},
    }
    out = tts.synthesize("silav", "tr-TR", settings, language_code="kmr")
    assert out == b"FAKE_MP3"
    assert fake.calls == [("silav", "tr-TR", None)]


def test_synthesize_routes_to_default_when_language_missing(
    fake_registry: dict[str, FakeProvider],
) -> None:
    wild = fake_registry["wild"]
    settings = {"ttsDefaultProvider": "wild", "ttsProviderByLanguage": {}}
    tts.synthesize("hola", "es-MX", settings, language_code="es-MX")
    assert wild.calls == [("hola", "es-MX", None)]


def test_synthesize_unknown_provider_raises(
    fake_registry: dict[str, FakeProvider],
) -> None:
    settings = {"ttsDefaultProvider": "nope", "ttsProviderByLanguage": {}}
    with pytest.raises(ValueError, match="Unknown TTS provider: 'nope'"):
        tts.synthesize("x", "en", settings)


# ---------------------------------------------------------------------------
# audio_filename — provider id is part of the hash
# ---------------------------------------------------------------------------


def test_audio_filename_includes_provider_id(
    fake_registry: dict[str, FakeProvider],
) -> None:
    """Switching provider should change the filename so cached audio doesn't get reused."""
    settings_a = {"ttsDefaultProvider": "fake", "ttsProviderByLanguage": {}}
    settings_b = {"ttsDefaultProvider": "wild", "ttsProviderByLanguage": {}}
    name_a = tts.audio_filename("silav", "tr-TR", settings_a, language_code="kmr")
    name_b = tts.audio_filename("silav", "tr-TR", settings_b, language_code="kmr")
    assert name_a != name_b
    assert name_a.startswith("anki-defs-") and name_a.endswith(".mp3")


# ---------------------------------------------------------------------------
# check_available + list_providers + capability filtering
# ---------------------------------------------------------------------------


def test_check_available_picks_explicit_provider(
    fake_registry: dict[str, FakeProvider],
) -> None:
    out = tts.check_available({}, provider_id="fake")
    assert out == {"available": True}


def test_check_available_unknown_provider() -> None:
    out = tts.check_available({}, provider_id="does-not-exist")
    assert out["available"] is False
    assert "Unknown TTS provider" in out["error"]


def test_list_providers_returns_metadata(
    fake_registry: dict[str, FakeProvider],
) -> None:
    metas = tts.list_providers()
    ids = {m["id"] for m in metas}
    assert ids == {"fake", "wild"}
    assert all("supportedLanguages" in m for m in metas)


def test_supports_language_explicit_list() -> None:
    p = FakeProvider()
    assert p.supports_language("kmr")
    assert p.supports_language("es")
    assert not p.supports_language("ja")


def test_supports_language_wildcard() -> None:
    assert WildcardProvider().supports_language("anything-XX")


def test_supports_language_region_fallback() -> None:
    """A provider claiming `es` should also serve `es-MX`."""
    assert FakeProvider().supports_language("es-MX")


# ---------------------------------------------------------------------------
# Real registry sanity
# ---------------------------------------------------------------------------


def test_real_registry_contains_google() -> None:
    """The real registry should always include the implemented Google provider."""
    from anki_defs.services.tts_providers import google

    assert google.PROVIDER.PROVIDER_ID == "google"
    assert google.PROVIDER.AVAILABLE is True


def test_stub_providers_are_marked_unavailable() -> None:
    """MMS/kurdishtts/openai are stubs — they MUST advertise AVAILABLE=False."""
    from anki_defs.services.tts_providers import stubs

    assert stubs.MMS_PROVIDER.AVAILABLE is False
    assert stubs.KURDISHTTS_PROVIDER.AVAILABLE is False
    assert stubs.OPENAI_PROVIDER.AVAILABLE is False


def test_stub_synthesize_raises_not_implemented() -> None:
    from anki_defs.services.tts_providers import stubs

    with pytest.raises(NotImplementedError):
        stubs.MMS_PROVIDER.synthesize("text", "kmr", {})
