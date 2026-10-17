"""Graded reader: POST /api/reader/story (one paid call) and the story library."""

from __future__ import annotations

import json
from typing import Any

import pytest
from bottle import Bottle
from webtest import TestApp

from anki_defs.services import ai, ai_circuit, tts
from anki_defs.services.routes import common, settings, story

VALID = {"deck": "Spanish", "lengthWords": 150}


class FakeAnki:
    def __init__(self, words: list[str]) -> None:
        self.words = words
        self.decks: list[str] = []

    def known_words(self, deck: str, recent_first: bool = True) -> list[str]:
        self.decks.append(deck)
        return self.words


def _client(words: list[str], anki: FakeAnki | None = None) -> Any:
    app = Bottle()
    common.register(app, "web")
    story.register(app, anki or FakeAnki(words))  # type: ignore[arg-type]
    settings.register(app)
    client: Any = TestApp(app, extra_environ={"REMOTE_ADDR": "127.0.0.1"})
    return client


def _events(resp: Any) -> list[dict[str, Any]]:
    return [
        json.loads(line[len("data: ") :])
        for line in resp.text.splitlines()
        if line.startswith("data: ")
    ]


class _Calls:
    """Stands in for ``ai.get_json_completion`` and counts the paid calls."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.n = 0

    def __call__(self, *_a: Any, **_k: Any) -> dict[str, Any]:
        self.n += 1
        usage = {"inputTokens": 10, "outputTokens": 20, "provider": "openrouter", "model": "m"}
        return {"text": self.text, "usage": usage}


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> _Calls:
    long_sentence = "Era una tarde muy tranquila en el pueblo. "
    long_paragraph = (long_sentence * 20).strip()  # 840 chars, over one TTS clip
    reply = {
        "title": "La tarde",
        "titleTranslation": "The afternoon",
        "paragraphs": ["Hola.", long_paragraph],
        "newWords": [{"word": "tranquila", "gloss": "calm"}],
    }
    fake = _Calls(json.dumps(reply))
    monkeypatch.setattr(ai, "get_json_completion", fake)
    return fake


KNOWN = [f"palabra{i}" for i in range(40)]


@pytest.mark.parametrize(
    "body",
    [
        {"lengthWords": 150},
        {"deck": "  ", "lengthWords": 150},
        {"deck": "Spanish", "lengthWords": 200},
        {**VALID, "targetKnownPct": 60},
        {**VALID, "targetKnownPct": 99},
        {**VALID, "targetKnownPct": "90"},
        {**VALID, "topic": "x" * 1000},
        {**VALID, "targetWords": [f"w{i}" for i in range(11)]},
        {**VALID, "targetWords": "perro"},
    ],
)
def test_invalid_request_is_400_before_any_ai_call(calls: _Calls, body: dict[str, Any]) -> None:
    resp = _client(KNOWN).post_json("/api/reader/story", body, expect_errors=True)

    assert resp.status_int == 400
    [event] = _events(resp)
    assert event["type"] == "error" and event["data"]
    assert calls.n == 0


def test_small_deck_is_400_and_makes_no_ai_call(calls: _Calls) -> None:
    resp = _client(KNOWN[:5]).post_json("/api/reader/story", VALID, expect_errors=True)

    assert resp.status_int == 400
    [event] = _events(resp)
    assert event["type"] == "error" and "at least" in event["data"]
    assert calls.n == 0


def test_story_is_one_call_saved_and_split_to_fit_tts(calls: _Calls) -> None:
    client = _client(KNOWN)
    resp = client.post_json("/api/reader/story", {**VALID, "topic": "market"})

    events = _events(resp)
    assert [e["type"] for e in events] == ["story", "usage", "done"]
    saved = events[0]["data"]
    assert calls.n == 1
    assert saved["deck"] == "Spanish" and saved["lengthWords"] == 150
    assert saved["targetKnownPct"] == 90  # the setting's default
    assert saved["topic"] == "market"
    assert len(saved["paragraphs"]) > 2
    assert all(len(p) <= tts.MAX_SPEAK_CHARS for p in saved["paragraphs"])
    assert client.get(f"/api/reader/stories/{saved['id']}").json["story"] == saved


def test_known_words_come_from_the_whole_language_deck(calls: _Calls) -> None:
    # New cards go to a subdeck; the story still draws on everything studied in the language.
    anki = FakeAnki(KNOWN)
    client = _client(KNOWN, anki)
    resp = client.post_json("/api/reader/story", {**VALID, "deck": "Spanish::immersion"})

    assert anki.decks == ["Spanish"]
    assert _events(resp)[0]["data"]["deck"] == "Spanish"


def test_tripped_breaker_is_circuit_open_and_saves_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    trip = ai_circuit.AICircuitTripped("long", 201, 200, 3600, ai_circuit.LATCH)

    def _trip(*_a: Any, **_k: Any) -> None:
        raise trip

    monkeypatch.setattr(ai_circuit, "record_and_check", _trip)
    client = _client(KNOWN)

    events = _events(client.post_json("/api/reader/story", VALID))

    assert [e["type"] for e in events] == ["circuit_open"]
    assert events[0]["data"] == trip.to_notice()
    assert client.get("/api/reader/stories").json == {"stories": []}


def test_unusable_reply_is_an_error_and_saves_nothing(
    calls: _Calls,
) -> None:
    calls.text = json.dumps({"title": "x", "paragraphs": []})
    client = _client(KNOWN)

    events = _events(client.post_json("/api/reader/story", VALID))

    assert [e["type"] for e in events] == ["usage", "error"]
    assert calls.n == 1
    assert client.get("/api/reader/stories").json == {"stories": []}


def test_library_lists_newest_first_and_deletes(calls: _Calls) -> None:
    client = _client(KNOWN)
    first = _events(client.post_json("/api/reader/story", VALID))[0]["data"]
    second = _events(client.post_json("/api/reader/story", {**VALID, "lengthWords": 80}))[0]["data"]

    listed = client.get("/api/reader/stories").json["stories"]
    assert [s["id"] for s in listed] == [second["id"], first["id"]]
    assert set(listed[0]) == {"id", "deck", "title", "lengthWords", "createdAt"}

    assert client.delete(f"/api/reader/stories/{first['id']}").json == {"success": True}
    assert client.delete(f"/api/reader/stories/{first['id']}", expect_errors=True).status_int == 404
    assert client.get(f"/api/reader/stories/{first['id']}", expect_errors=True).status_int == 404


def test_story_target_setting_is_clamped_on_save() -> None:
    client = _client(KNOWN)

    assert client.get("/api/settings").json["storyTargetKnownPct"] == 90
    assert (
        client.put_json("/api/settings", {"storyTargetKnownPct": 120}).json["storyTargetKnownPct"]
        == 98
    )
    assert (
        client.put_json("/api/settings", {"storyTargetKnownPct": 10}).json["storyTargetKnownPct"]
        == 70
    )
