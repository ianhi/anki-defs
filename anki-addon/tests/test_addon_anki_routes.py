"""Anki routes served by the add-on, driven through the real app with a stubbed collection."""

import types

import aqt
import pytest
from anki.errors import NotFoundError
from anki_defs._services import ai
from anki_defs.handlers import register_routes
from anki_defs.server.app import app
from webtest import TestApp

HEADERS = {"Host": "localhost:28735"}


@pytest.fixture
def client():
    register_routes()
    return TestApp(app, extra_environ={"REMOTE_ADDR": "127.0.0.1"})


def test_missing_note_is_404_with_exact_body(client, monkeypatch):
    def get_note(note_id):
        raise NotFoundError("no such note")

    monkeypatch.setattr(aqt.mw, "col", types.SimpleNamespace(get_note=get_note))

    resp = client.get("/api/anki/notes/123", headers=HEADERS, expect_errors=True)

    assert resp.status_int == 404
    assert resp.json == {"error": "Note not found"}


def test_comprehensibility_is_501_and_makes_no_ai_calls(client, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("AI must not be called")

    monkeypatch.setattr(ai, "lemmatize_batch", forbidden)

    resp = client.post_json(
        "/api/anki/comprehensibility",
        {"forms": [{"surface": "word"}], "deck": "Bangla"},
        headers=HEADERS,
        expect_errors=True,
    )

    assert resp.status_int == 501
    assert "not available in the Anki add-on" in resp.text
