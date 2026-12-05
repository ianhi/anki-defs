"""Chat-preview audio (POST /api/tts/speak): paid once, then shared with card creation."""

from __future__ import annotations

from pathlib import Path
from typing import Any, ClassVar, cast

import httpx
import pytest
from bottle import Bottle
from webtest import TestApp

from anki_defs.services import language_resolver, tts, tts_providers
from anki_defs.services.routes import common
from anki_defs.services.routes import settings as settings_routes
from anki_defs.services.tts_providers import TtsProvider, TtsProviderId
from anki_defs.services.tts_providers.base import ConfigField

SETTINGS = {
    "ttsEnabled": True,
    "languages": [
        {"code": "kmr", "tts": {"provider": "fake", "voices": ["v1", "v2", "v3"]}},
    ],
}


class FakeProvider(TtsProvider):
    PROVIDER_ID: ClassVar[TtsProviderId] = cast(TtsProviderId, "fake")
    DISPLAY_NAME: ClassVar[str] = "Fake"
    SUPPORTED_LANGUAGES: ClassVar[Any] = "*"
    REQUIRES_NETWORK: ClassVar[bool] = False
    AVAILABLE: ClassVar[bool] = True

    def __init__(self) -> None:
        self.calls: list[tuple[str, str | None]] = []
        self.fail = False

    def config_schema(self) -> list[ConfigField]:
        return []

    def check_available(self, settings: dict[str, Any], language_code: str | None = None):
        return {"available": True}

    def allowed_voices(self, settings: dict[str, Any]) -> list[str] | None:
        return ["v1", "v2"]

    def synthesize(
        self, text: str, locale: str, settings: dict[str, Any], voice: str | None = None
    ):
        self.calls.append((text, voice))
        if self.fail:
            raise httpx.ConnectError("provider down")
        return b"MP3"


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FakeProvider:
    provider = FakeProvider()
    monkeypatch.setattr(tts_providers, "PROVIDERS_BY_ID", {"fake": provider})
    monkeypatch.setattr(settings_routes, "get_settings", lambda: SETTINGS)
    monkeypatch.setattr(language_resolver, "get_language_by_code", lambda code: {"code": "kmr"})
    monkeypatch.setattr(tts, "CONFIG_DIR", tmp_path / "cfg")
    return provider


def store_into(stored: dict[str, bytes]):
    """A ``store_fn`` that keeps the requested name, as desktop Anki does for a new file."""

    def store(filename: str, data: bytes) -> str:
        stored[filename] = data
        return filename

    return store


@pytest.fixture
def client() -> TestApp:
    app = Bottle()
    common.register(app, "web")
    settings_routes.register(app)
    return TestApp(app, extra_environ={"REMOTE_ADDR": "127.0.0.1"})


def test_preview_is_paid_once_and_card_creation_reuses_it(
    fake: FakeProvider, client: TestApp
) -> None:
    body: Any = {"text": "silav", "language": "kmr", "seedText": "silav"}
    first = client.post_json("/api/tts/speak", body)
    second = client.post_json("/api/tts/speak", body)
    assert first.body == second.body == b"MP3"
    assert first.content_type == "audio/mpeg"
    assert len(fake.calls) == 1

    # Adding the note: same word seed, so same voice and same filename -> cache hit.
    stored: dict[str, bytes] = {}
    generate = tts.make_audio_generator("tr-TR", "kmr", SETTINGS, store_into(stored))
    ref = generate("silav")
    assert ref and ref.startswith("[sound:anki-defs-")
    assert len(fake.calls) == 1
    assert list(stored.values()) == [b"MP3"]
    # The example sentence is new text: one more call, same voice as the word.
    generate("silav, tu çawa yî? **silav**")
    assert len(fake.calls) == 2
    assert fake.calls[1][1] == fake.calls[0][1]


def test_provider_failure_is_not_cached_or_retried(fake: FakeProvider, client: TestApp) -> None:
    fake.fail = True
    body: Any = {"text": "silav", "language": "kmr", "seedText": "silav"}
    resp = client.post_json("/api/tts/speak", body, expect_errors=True)
    assert resp.status_int == 502
    assert len(fake.calls) == 1  # one attempt per click, no internal retry
    assert not list((tts.cache_dir()).glob("*"))


def test_explicit_voice_must_be_in_the_models_list(fake: FakeProvider, client: TestApp) -> None:
    body: Any = {"text": "silav", "language": "kmr", "voice": "nope"}
    resp = client.post_json("/api/tts/speak", body, expect_errors=True)
    assert resp.status_int == 400
    assert fake.calls == []  # rejected before any provider call
    good: Any = {**body, "voice": "v2"}
    ok = client.post_json("/api/tts/speak", good)
    assert ok.body == b"MP3"
    assert fake.calls == [("silav", "v2")]


def test_over_cap_card_text_makes_no_tts_call_but_other_clips_still_work(
    fake: FakeProvider,
) -> None:
    stored: dict[str, bytes] = {}
    generate = tts.make_audio_generator("tr-TR", "kmr", SETTINGS, store_into(stored))
    assert generate("silav") is not None
    assert generate("x" * (tts.MAX_SPEAK_CHARS + 1)) is None  # skipped, card still creatable
    assert [c[0] for c in fake.calls] == ["silav"]


def test_sound_reference_names_the_file_as_stored(fake: FakeProvider) -> None:
    # AnkiDroid (and Anki on a name clash) store a file under another name than requested.
    generate = tts.make_audio_generator(
        "tr-TR", "kmr", SETTINGS, lambda filename, _data: "renamed_x1.mp3"
    )
    assert generate("silav") == "[sound:renamed_x1.mp3]"
