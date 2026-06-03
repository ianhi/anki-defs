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
    settings = {"ttsProviderByLanguage": {"kmr": "fake"}}
    assert tts.select_provider_id(settings, "kmr") == "fake"


def test_select_provider_returns_none_when_language_missing() -> None:
    """No global default — unmapped languages get no audio."""
    settings = {"ttsProviderByLanguage": {"kmr": "fake"}}
    assert tts.select_provider_id(settings, "es-MX") is None


def test_select_provider_strips_region_subtag() -> None:
    """es-MX should match an explicit `es` mapping when es-MX itself isn't listed."""
    settings = {"ttsProviderByLanguage": {"es": "fake"}}
    assert tts.select_provider_id(settings, "es-MX") == "fake"


def test_select_provider_returns_none_when_no_language() -> None:
    settings = {"ttsProviderByLanguage": {"kmr": "fake"}}
    assert tts.select_provider_id(settings, None) is None


def test_select_provider_returns_none_for_empty_settings() -> None:
    assert tts.select_provider_id({}, "kmr") is None


# ---------------------------------------------------------------------------
# synthesize() routing
# ---------------------------------------------------------------------------


def test_synthesize_routes_to_per_language_provider(
    fake_registry: dict[str, FakeProvider],
) -> None:
    fake = fake_registry["fake"]
    settings = {"ttsProviderByLanguage": {"kmr": "fake"}}
    out = tts.synthesize("silav", "tr-TR", settings, language_code="kmr")
    assert out == b"FAKE_MP3"
    assert fake.calls == [("silav", "tr-TR", None)]


def test_synthesize_raises_when_no_provider_configured(
    fake_registry: dict[str, FakeProvider],
) -> None:
    settings = {"ttsProviderByLanguage": {}}
    with pytest.raises(ValueError, match="No TTS provider configured"):
        tts.synthesize("hola", "es-MX", settings, language_code="es-MX")


def test_synthesize_raises_for_unknown_provider_id(
    fake_registry: dict[str, FakeProvider],
) -> None:
    settings = {"ttsProviderByLanguage": {"en": "nope"}}
    with pytest.raises(ValueError, match="Unknown TTS provider: 'nope'"):
        tts.synthesize("x", "en", settings, language_code="en")


# ---------------------------------------------------------------------------
# audio_filename — provider id is part of the hash; None when no provider
# ---------------------------------------------------------------------------


def test_audio_filename_includes_provider_id(
    fake_registry: dict[str, FakeProvider],
) -> None:
    """Switching provider should change the filename so cached audio doesn't get reused."""
    settings_a = {"ttsProviderByLanguage": {"kmr": "fake"}}
    settings_b = {"ttsProviderByLanguage": {"kmr": "wild"}}
    name_a = tts.audio_filename("silav", "tr-TR", settings_a, language_code="kmr")
    name_b = tts.audio_filename("silav", "tr-TR", settings_b, language_code="kmr")
    assert name_a is not None and name_b is not None
    assert name_a != name_b
    assert name_a.startswith("anki-defs-") and name_a.endswith(".mp3")


def test_audio_filename_none_when_no_provider() -> None:
    """No mapping means no audio means no filename."""
    assert tts.audio_filename("silav", "tr-TR", {}, language_code="kmr") is None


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
    """Remaining stubs (mms, openai) MUST advertise AVAILABLE=False."""
    from anki_defs.services.tts_providers import stubs

    assert stubs.MMS_PROVIDER.AVAILABLE is False
    assert stubs.OPENAI_PROVIDER.AVAILABLE is False


def test_stub_synthesize_raises_not_implemented() -> None:
    from anki_defs.services.tts_providers import stubs

    with pytest.raises(NotImplementedError):
        stubs.MMS_PROVIDER.synthesize("text", "kmr", {})


# ---------------------------------------------------------------------------
# Multi-voice random selection
# ---------------------------------------------------------------------------


def test_pick_voice_returns_none_when_pool_empty() -> None:
    assert tts.pick_voice("kurdishtts", "kmr", {}) is None


def test_pick_voice_returns_only_voice_when_pool_has_one() -> None:
    settings = {
        "ttsVoicesByProviderLanguage": {"kurdishtts": {"kmr": ["kurmanji_236"]}}
    }
    assert tts.pick_voice("kurdishtts", "kmr", settings) == "kurmanji_236"


def test_pick_voice_falls_back_to_base_locale() -> None:
    """A `kmr` pool should serve `kmr-IQ` (region subtag fallback)."""
    settings = {"ttsVoicesByProviderLanguage": {"kurdishtts": {"kmr": ["kurmanji_3"]}}}
    assert tts.pick_voice("kurdishtts", "kmr-IQ", settings) == "kurmanji_3"


def test_pick_voice_random_across_pool(monkeypatch: pytest.MonkeyPatch) -> None:
    """All configured voices should be reachable; selection isn't pinned to one."""
    settings = {
        "ttsVoicesByProviderLanguage": {
            "kurdishtts": {"kmr": ["kurmanji_1", "kurmanji_2", "kurmanji_3"]}
        }
    }
    seen: set[str] = set()
    # Force random.choice to walk the pool deterministically.
    pool_iter = iter(["kurmanji_1", "kurmanji_2", "kurmanji_3"])
    monkeypatch.setattr(
        "anki_defs.services.tts.random.choice",
        lambda items: next(pool_iter),
    )
    for _ in range(3):
        seen.add(tts.pick_voice("kurdishtts", "kmr", settings) or "")
    assert seen == {"kurmanji_1", "kurmanji_2", "kurmanji_3"}


def test_get_voices_filters_blanks() -> None:
    settings = {
        "ttsVoicesByProviderLanguage": {"kurdishtts": {"kmr": ["", " ", "kurmanji_1"]}}
    }
    assert tts.get_voices("kurdishtts", "kmr", settings) == ["kurmanji_1"]


def test_kurdishtts_is_now_implemented() -> None:
    """kurdishtts.com graduated from stub to real provider."""
    from anki_defs.services.tts_providers import kurdishtts

    assert kurdishtts.PROVIDER.PROVIDER_ID == "kurdishtts"
    assert kurdishtts.PROVIDER.AVAILABLE is True


def test_list_available_voices_returns_empty_for_unknown_provider() -> None:
    assert tts.list_available_voices("bogus", "es-US", {}) == []


def test_list_available_voices_returns_empty_for_kurdishtts() -> None:
    """Providers without a discovery endpoint default to empty (UI falls back to text input)."""
    assert tts.list_available_voices("kurdishtts", "kmr", {}) == []


def test_google_voice_category_chirp3_hd() -> None:
    from anki_defs.services.tts_providers.google import _voice_category

    assert _voice_category("es-US-Chirp3-HD-Kore") == "Chirp3 HD"
    assert _voice_category("en-US-Neural2-A") == "Neural2"
    assert _voice_category("en-US-Wavenet-B") == "WaveNet"
    assert _voice_category("en-US-Standard-A") == "Standard"
    assert _voice_category("en-US-Studio-B") == "Studio"
    assert _voice_category("en-US-Polyglot-1") == "Polyglot"
    assert _voice_category("xx-YY-Unknown-A") == "Other"


def test_google_voice_display_name_extracts_variant() -> None:
    from anki_defs.services.tts_providers.google import _voice_display_name

    assert _voice_display_name("es-US-Chirp3-HD-Kore") == "Kore"
    assert _voice_display_name("en-US-Wavenet-B") == "B"


def test_google_list_voices_returns_empty_without_api_key() -> None:
    from anki_defs.services.tts_providers.google import PROVIDER

    assert PROVIDER.list_voices({}, "es-US") == []
