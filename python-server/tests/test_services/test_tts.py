"""The multi-provider TTS dispatcher where a registry or provider is involved.

The pure rules (locale, voice choice, provider selection, spoken text) are conformance
fixtures: ``shared/conformance/tts/``.
"""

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
# resolve_provider: why a language has no provider
# ---------------------------------------------------------------------------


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


def test_list_available_voices_returns_empty_for_unknown_provider() -> None:
    assert tts.list_available_voices("bogus", "es-US", {}) == []


def test_google_list_voices_returns_empty_without_api_key() -> None:
    from anki_defs.services.tts_providers.google import PROVIDER

    assert PROVIDER.list_voices({}, "es-US") == []


def test_provider_metadata_matches_the_shared_catalog() -> None:
    """``shared/data/tts-providers.json`` is what the Kotlin backend lists; it must not drift."""
    import json

    from anki_defs.config import DATA_DIR
    from anki_defs.services.tts_providers import openrouter

    shared = json.loads((DATA_DIR / "tts-providers.json").read_text(encoding="utf-8"))["providers"]
    for entry in shared:  # the model field's options come from shared/data/tts-models.json
        for field in entry["configSchema"]:
            if field.pop("optionsFromModels", False):
                field["options"] = list(openrouter.TTS_MODELS)
                field["optionLabels"] = {
                    m.id: f"{m.name} · ${m.price_per_char * 1_000_000:g}/M chars"
                    for m in openrouter.TTS_MODELS.values()
                }
    listed = [{k: v for k, v in m.items() if k != "available"} for m in tts.list_providers()]
    assert listed == shared
