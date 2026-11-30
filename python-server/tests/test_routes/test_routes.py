"""Integration tests for Bottle routes using WebTest."""

from __future__ import annotations

import pytest
from webtest import TestApp

from anki_defs.main import app


@pytest.fixture
def client():
    return TestApp(app, extra_environ={"REMOTE_ADDR": "127.0.0.1"})


class TestSettings:
    def test_masked_keys_ignored(self, client):
        client.put_json("/api/settings", {"ttsGoogleApiKey": "sk-test-1234"})
        masked = "\u2022" * 8 + "1234"
        client.put_json("/api/settings", {"ttsGoogleApiKey": masked})
        resp = client.get("/api/settings")
        assert resp.json["ttsGoogleApiKey"] == masked


class TestSession:
    def test_add_card(self, client):
        card = {
            "id": "c1",
            "word": "\u09ac\u09be\u099c\u09be\u09b0",
            "definition": "market",
            "nativeDefinition": "",
            "exampleSentence": "",
            "sentenceTranslation": "",
            "createdAt": 1000,
            "noteId": 42,
            "deckName": "Bangla",
            "modelName": "Test",
        }
        resp = client.post_json("/api/session/cards", card)
        assert resp.status_code == 200
        assert resp.json["success"] is True

        state = client.get("/api/session").json
        assert len(state["cards"]) == 1

    def test_add_card_validation(self, client):
        resp = client.post_json("/api/session/cards", {"word": "test"}, expect_errors=True)
        assert resp.status_code == 400


class TestPrompts:
    def test_preview_single_word(self, client):
        resp = client.post_json(
            "/api/prompts/preview", {"newMessage": "\u09ac\u09be\u099c\u09be\u09b0"}
        )
        assert resp.status_code == 200
        data = resp.json
        assert data["mode"] == "single-word"
        assert "\u09ac\u09be\u099c\u09be\u09b0" in data["userMessage"]
        assert data["systemPrompt"] != ""

    def test_preview_missing_message(self, client):
        resp = client.post_json("/api/prompts/preview", {}, expect_errors=True)
        assert resp.status_code == 400
