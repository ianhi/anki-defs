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


@pytest.mark.parametrize(
    "settings,language",
    [
        ({"ttsProviderByLanguage": {"kmr": "fake"}}, "es-MX"),  # unmapped: no global default
        ({"ttsProviderByLanguage": {"kmr": "fake"}}, None),
        ({}, "kmr"),
    ],
)
def test_select_provider_returns_none(settings: dict[str, Any], language: str | None) -> None:
    assert tts.select_provider_id(settings, language) is None


def test_select_provider_strips_region_subtag() -> None:
    """es-MX should match an explicit `es` mapping when es-MX itself isn't listed."""
    settings = {"ttsProviderByLanguage": {"es": "fake"}}
    assert tts.select_provider_id(settings, "es-MX") == "fake"


def test_default_provider_covers_unmapped_languages_and_overrides_win(
    fake_registry: dict[str, FakeProvider],
) -> None:
    settings = {"ttsDefaultProvider": "wild", "ttsProviderByLanguage": {"kmr": "fake"}}
    assert tts.select_provider_id(settings, "bn-IN") == "wild"  # no entry: default
    assert tts.select_provider_id(settings, "kmr") == "fake"  # override beats default
    # The default must support the language: "fake" only serves kmr/es.
    assert tts.select_provider_id({"ttsDefaultProvider": "fake"}, "bn-IN") is None
    # The client-facing summary comes from the same resolution.
    eff = tts.effective_providers(settings, {"bn-IN": "bn-IN", "kmr": "tr-TR"})
    assert eff["bn-IN"]["provider"] == "wild" and eff["bn-IN"]["source"] == "default"
    assert eff["kmr"]["provider"] == "fake" and eff["kmr"]["source"] == "language"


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


def test_supports_language() -> None:
    p = FakeProvider()
    assert p.supports_language("kmr")
    assert p.supports_language("es-MX")  # region falls back to `es`
    assert not p.supports_language("ja")
    assert WildcardProvider().supports_language("anything-XX")



# ---------------------------------------------------------------------------
# Multi-voice selection (deterministic per note)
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


def test_pick_voice_is_deterministic_per_note_and_rotates() -> None:
    settings = {"ttsVoicesByProviderLanguage": {"openrouter": {"bn": ["a", "b"]}}}
    pick = lambda text: tts.pick_voice("openrouter", "bn-IN", settings, text)  # noqa: E731
    assert pick("বাড়ি") == pick("বাড়ি")
    assert {pick(w) for w in ("বাড়ি", "জল", "ভাত", "নদী", "আকাশ", "মাছ")} == {"a", "b"}


def test_get_voices_filters_blanks() -> None:
    settings = {
        "ttsVoicesByProviderLanguage": {"kurdishtts": {"kmr": ["", " ", "kurmanji_1"]}}
    }
    assert tts.get_voices("kurdishtts", "kmr", settings) == ["kurmanji_1"]


def test_list_available_voices_returns_empty_for_unknown_provider() -> None:
    assert tts.list_available_voices("bogus", "es-US", {}) == []


def test_google_list_voices_returns_empty_without_api_key() -> None:
    from anki_defs.services.tts_providers.google import PROVIDER

    assert PROVIDER.list_voices({}, "es-US") == []
