"""Multiple-choice cloze notes get their wrong options at creation, in the deck's language."""

from __future__ import annotations

from typing import Any, cast

import pytest
from bottle import Bottle
from webtest import TestApp

from anki_defs.services import ai
from anki_defs.services.routes import anki, common
from anki_defs.services.settings import save_settings

BODY = {
    "deck": "Español::Verbos",
    "cardType": "mcCloze",
    "word": "mercado",
    "definition": "market",
    "example": "Voy al **mercado** hoy.",
}
GOOD_REPLY = (
    '{"distractors": [{"word": "mercado", "definition": "same as the answer"},'
    ' {"word": "puente", "definition": "bridge"}, {"word": "río", "definition": "river"},'
    ' {"word": "bosque", "definition": "forest"}, {"word": "cielo", "definition": "sky"}]}'
)


class _Backend:
    def __init__(self) -> None:
        self.created: list[dict[str, Any]] = []

    def check_migrations_for_deck(self, deck: str, card_types: Any = None) -> list:
        return []

    def create_card(self, **kwargs: Any) -> tuple[int, str]:
        self.created.append(kwargs)
        return 7, "model"


@pytest.fixture
def backend() -> _Backend:
    return _Backend()


@pytest.fixture
def client(backend: _Backend) -> Any:
    save_settings({"deckLanguages": {"Español": "es-MX"}})
    app = Bottle()
    common.register(app, "web")
    anki.register(app, cast(Any, backend))
    return TestApp(app, extra_environ={"REMOTE_ADDR": "127.0.0.1"})


def _reply(monkeypatch: pytest.MonkeyPatch, text: str) -> list[str]:
    prompts: list[str] = []

    def fake_json(system: str, user: str, **_kw: Any) -> dict[str, Any]:
        prompts.append(system)
        return {"text": text, "usage": None}

    monkeypatch.setattr(ai, "get_json_completion", fake_json)
    return prompts


def test_note_is_created_with_three_distractors(
    client: Any, backend: _Backend, monkeypatch: pytest.MonkeyPatch
) -> None:
    prompts = _reply(monkeypatch, GOOD_REPLY)

    resp = client.post_json("/api/anki/notes", BODY)

    assert resp.json == {"noteId": 7, "modelName": "model"}
    # One AI call, naming the deck's language (inherited from the parent deck).
    assert len(prompts) == 1
    assert "Mexican Spanish" in prompts[0]
    assert "{{" not in prompts[0]
    # The answer itself is never offered as a wrong option; extras are dropped.
    assert backend.created[0]["distractors"] == [
        {"word": "puente", "definition": "bridge"},
        {"word": "río", "definition": "river"},
        {"word": "bosque", "definition": "forest"},
    ]


def test_too_few_distractors_creates_no_note(
    client: Any, backend: _Backend, monkeypatch: pytest.MonkeyPatch
) -> None:
    _reply(monkeypatch, '{"distractors": [{"word": "puente", "definition": "bridge"}]}')

    resp = client.post_json("/api/anki/notes", BODY, expect_errors=True)

    assert resp.status_code == 502
    assert "distractors" in resp.json["error"]
    assert backend.created == []


def test_unmarked_sentence_is_refused_before_any_ai_call(
    client: Any, backend: _Backend, monkeypatch: pytest.MonkeyPatch
) -> None:
    prompts = _reply(monkeypatch, GOOD_REPLY)

    resp = client.post_json(
        "/api/anki/notes", {**BODY, "example": "Voy al mercado hoy."}, expect_errors=True
    )

    assert resp.status_code == 400
    assert prompts == []
    assert backend.created == []
