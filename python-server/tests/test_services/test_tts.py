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


def _langs(**providers: str | None) -> dict[str, Any]:
    """Settings with one `languages` entry per `code=provider` (underscores read as dashes)."""
    return {
        "languages": [
            {"code": code.replace("_", "-"), "tts": {"provider": pid, "voices": []}}
            for code, pid in providers.items()
        ]
    }


# ---------------------------------------------------------------------------
# select_provider_id / resolve_provider: exactly what the language entry says
# ---------------------------------------------------------------------------


def test_select_provider_reads_the_language_entry(
    fake_registry: dict[str, FakeProvider],
) -> None:
    settings = _langs(kmr="fake", es="fake", bn_IN=None)
    assert tts.select_provider_id(settings, "kmr") == "fake"
    assert tts.select_provider_id(settings, "es-MX") == "fake"  # base-code entry serves a region
    assert tts.select_provider_id(settings, "bn-IN") is None  # null = browser voice
    assert tts.select_provider_id(settings, "ja") is None  # not in languages[]: no fallback
    assert tts.select_provider_id(settings, None) is None


def test_unavailable_provider_gives_none_and_a_reason(
    fake_registry: dict[str, FakeProvider],
) -> None:
    # "fake" only serves kmr/es; "nope" is not a registered provider.
    reason = tts.resolve_provider(_langs(bn_IN="fake"), "bn-IN")[1]
    assert reason == "Fake Provider does not support bn-IN"
    assert tts.resolve_provider(_langs(bn_IN="nope"), "bn-IN") == (None, "nope is not available")
    assert tts.resolve_provider(_langs(kmr=None), "kmr") == (None, "no provider set")


def test_openrouter_needs_a_key() -> None:
    settings = _langs(bn_IN="openrouter")
    assert tts.resolve_provider(settings, "bn-IN") == (None, "no OpenRouter key")
    assert tts.select_provider_id({**settings, "openRouterApiKey": "k"}, "bn-IN") == "openrouter"


def test_effective_providers_is_keyed_by_languages_only(
    fake_registry: dict[str, FakeProvider],
) -> None:
    settings = _langs(kmr="fake", bn_IN="nope")
    settings["languages"][0]["tts"]["voices"] = ["a", "b"]
    eff = tts.effective_providers(settings)
    assert set(eff) == {"kmr", "bn-IN"}
    assert eff["kmr"]["provider"] == "fake" and eff["kmr"]["voiceCount"] == 2
    assert eff["kmr"]["locale"] == "tr-TR" and eff["kmr"]["sample"]
    assert eff["bn-IN"]["provider"] is None and eff["bn-IN"]["reason"] == "nope is not available"


# ---------------------------------------------------------------------------
# resolve_locale: the single source
# ---------------------------------------------------------------------------


def test_resolve_locale_override_then_file_then_code() -> None:
    assert tts.resolve_locale({}, "kmr") == "tr-TR"  # language file
    assert tts.resolve_locale({}, "xx-YY") == "xx-YY"  # custom/unknown: the code
    override = {"languages": [{"code": "kmr", "ttsLocale": "ku_TR"}]}
    assert tts.resolve_locale(override, "kmr") == "ku-TR"  # entry wins, hyphenated


def test_anki_tag_derives_from_resolve_locale() -> None:
    from anki_defs.services.note_types import locale_for_anki

    settings = {"languages": [{"code": "es-MX", "ttsLocale": "es-US"}]}
    assert locale_for_anki(tts.resolve_locale(settings, "es-MX")) == "es_US"


# ---------------------------------------------------------------------------
# synthesize() routing
# ---------------------------------------------------------------------------


def test_synthesize_routes_to_the_language_provider(
    fake_registry: dict[str, FakeProvider],
) -> None:
    fake = fake_registry["fake"]
    out = tts.synthesize("silav", "tr-TR", _langs(kmr="fake"), language_code="kmr")
    assert out == b"FAKE_MP3"
    assert fake.calls == [("silav", "tr-TR", None)]


def test_synthesize_raises_when_no_provider_configured(
    fake_registry: dict[str, FakeProvider],
) -> None:
    with pytest.raises(ValueError, match="No TTS provider configured"):
        tts.synthesize("hola", "es-MX", _langs(kmr="fake"), language_code="es-MX")


# ---------------------------------------------------------------------------
# audio_filename — provider id is part of the hash; None when no provider
# ---------------------------------------------------------------------------


def test_audio_filename_includes_provider_id(
    fake_registry: dict[str, FakeProvider],
) -> None:
    """Switching provider should change the filename so cached audio doesn't get reused."""
    name_a = tts.audio_filename("silav", "tr-TR", _langs(kmr="fake"), language_code="kmr")
    name_b = tts.audio_filename("silav", "tr-TR", _langs(kmr="wild"), language_code="kmr")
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


def _pool(*voices: str) -> dict[str, Any]:
    tts_cfg = {"provider": "openrouter", "voices": list(voices)}
    return {"languages": [{"code": "bn-IN", "tts": tts_cfg}]}


def test_pick_voice_returns_none_when_pool_empty() -> None:
    assert tts.pick_voice({}, "bn-IN") is None
    assert tts.pick_voice(_pool(), "bn-IN") is None


def test_pick_voice_is_deterministic_per_note_and_rotates() -> None:
    settings = _pool("a", "b")
    pick = lambda text: tts.pick_voice(settings, "bn-IN", text)  # noqa: E731
    assert pick("বাড়ি") == pick("বাড়ি")
    assert {pick(w) for w in ("বাড়ি", "জল", "ভাত", "নদী", "আকাশ", "মাছ")} == {"a", "b"}


def test_get_voices_filters_blanks() -> None:
    assert tts.get_voices(_pool("", " ", "eve"), "bn-IN") == ["eve"]


def test_list_available_voices_returns_empty_for_unknown_provider() -> None:
    assert tts.list_available_voices("bogus", "es-US", {}) == []


def test_google_list_voices_returns_empty_without_api_key() -> None:
    from anki_defs.services.tts_providers.google import PROVIDER

    assert PROVIDER.list_voices({}, "es-US") == []
