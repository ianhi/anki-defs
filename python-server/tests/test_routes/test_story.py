"""Graded reader: POST /api/reader/story (one paid call) and the story library."""

from __future__ import annotations

import json
from typing import Any

import pytest
from bottle import Bottle
from webtest import TestApp

from anki_defs.services import ai, ai_circuit, graded_story, tts
from anki_defs.services.headwords import KnownWords
from anki_defs.services.routes import common, settings, story, texts

VALID = {"deck": "Spanish", "lengthWords": 150}


class FakeAnki:
    def __init__(self, words: list[str]) -> None:
        self.words = words
        self.decks: list[str] = []

    def known_words(self, deck: str, recent_first: bool = True) -> KnownWords:
        self.decks.append(deck)
        return KnownWords(self.words, [])


def _client(words: list[str], anki: FakeAnki | None = None) -> Any:
    app = Bottle()
    common.register(app, "web")
    story.register(app, anki or FakeAnki(words))  # type: ignore[arg-type]
    texts.register(app)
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
        {**VALID, "level": "A3"},
        {**VALID, "level": 2},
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
    assert saved["source"] == "story" and saved["language"] and saved["pageCount"] == 1
    assert saved["story"]["lengthWords"] == 150
    assert saved["story"]["targetKnownPct"] == 90  # the setting's default
    assert saved["story"]["topic"] == "market"
    paragraphs = saved["pages"][0]["content"].split("\n\n")
    assert len(paragraphs) > 2
    assert all(len(p) <= tts.MAX_SPEAK_CHARS for p in paragraphs)
    assert client.get(f"/api/reader/texts/{saved['id']}").json["text"] == saved


def test_known_words_come_from_the_whole_language_deck(calls: _Calls) -> None:
    # New cards go to a subdeck; the story still draws on everything studied in the language.
    anki = FakeAnki(KNOWN)
    client = _client(KNOWN, anki)
    client.post_json("/api/reader/story", {**VALID, "deck": "Spanish::immersion"})

    assert anki.decks == ["Spanish"]
    assert anki.decks == ["Spanish"]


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
    assert client.get("/api/reader/texts").json == {"texts": []}


def test_unusable_reply_is_an_error_and_saves_nothing(
    calls: _Calls,
) -> None:
    calls.text = json.dumps({"title": "x", "paragraphs": []})
    client = _client(KNOWN)

    events = _events(client.post_json("/api/reader/story", VALID))

    assert [e["type"] for e in events] == ["usage", "error"]
    assert calls.n == 1
    assert client.get("/api/reader/texts").json == {"texts": []}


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


def test_level_and_target_words_are_saved_and_default_from_the_setting(calls: _Calls) -> None:
    client = _client(KNOWN)

    default = _events(client.post_json("/api/reader/story", VALID))[0]["data"]
    assert default["story"]["level"] == "A2" and "targetWords" not in default["story"]

    client.put_json("/api/settings", {"storyLevel": "B1"})
    from_setting = _events(client.post_json("/api/reader/story", VALID))[0]["data"]
    assert from_setting["story"]["level"] == "B1"

    chosen = _events(
        client.post_json("/api/reader/story", {**VALID, "level": "C1", "targetWords": ["perro"]})
    )[0]["data"]
    assert chosen["story"]["level"] == "C1" and chosen["story"]["targetWords"] == ["perro"]
    assert client.get(f"/api/reader/texts/{chosen['id']}").json["text"] == chosen
    assert calls.n == 3


def test_unknown_story_level_setting_falls_back_to_a2() -> None:
    client = _client(KNOWN)

    assert client.put_json("/api/settings", {"storyLevel": "Z9"}).json["storyLevel"] == "A2"


def test_code_decides_the_new_words_and_the_model_only_glosses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reply = {
        "title": "t",
        "titleTranslation": "t",
        "paragraphs": ["Era una tarde muy tranquila en el pueblo."],
        # The model claims a studied word is new, and forgets one that is.
        "newWords": [{"word": "tranquila", "gloss": "calm"}, {"word": "era", "gloss": "was"}],
    }
    monkeypatch.setattr(ai, "get_json_completion", _Calls(json.dumps(reply)))
    studied = KNOWN + ["era", "una", "tarde", "muy", "en", "el"]

    saved = _events(_client(studied).post_json("/api/reader/story", VALID))[0]["data"]

    assert saved["story"]["newWords"] == [
        {"word": "tranquila", "gloss": "calm"},
        {"word": "pueblo", "gloss": ""},
    ]


def test_prompt_lists_every_studied_word_sorted_before_the_request() -> None:
    known = KnownWords(["zeta", "alfa", "Beta"], ["alfa", "gamma"])
    words = graded_story.prompt_words(known)
    _, user = ai.prompt_builder.get_graded_story_prompt(words, 150, 90, "A2", topic="mercado")

    assert words == ["alfa", "Beta", "gamma", "zeta"]  # all of them, deduplicated, sorted
    assert user.index("alfa, Beta, gamma, zeta") < user.index("mercado")


def test_level_descriptor_reaches_the_prompt() -> None:
    system, user = ai.prompt_builder.get_graded_story_prompt(["a"], 150, 90, "C1")

    assert "C1 (advanced)" in user and "CEFR level: C1" in user
    assert "{{" not in system
