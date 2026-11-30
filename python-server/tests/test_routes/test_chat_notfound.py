"""Chat stream: a meaning that is not found."""

from __future__ import annotations

from tests.helpers import sse_body_events


class TestChatNotFound:
    @staticmethod
    def _stream(client, monkeypatch, model_json: str, mode: str | None = None) -> list[dict]:
        from anki_defs.services import ai
        from anki_defs.services.routes import chat

        monkeypatch.setattr(chat, "check_words_parallel", lambda *a, **k: {})
        monkeypatch.setattr(
            ai, "get_json_completion", lambda *a, **k: {"text": model_json, "usage": None}
        )
        resp = client.post_json(
            "/api/chat/stream", {"newMessage": "serendipity", "deck": "Bangla", "mode": mode}
        )
        return sse_body_events(resp.body)

    def test_meaning_not_found_emits_notice_and_no_card(self, client, monkeypatch):
        events = self._stream(
            client,
            monkeypatch,
            '{"word": "serendipity", "meaningFound": false, "definition": "invented"}',
            mode="english-to-target",
        )
        assert not [e for e in events if e["type"] in ("card_preview", "error")]
        notice = next(e for e in events if e["type"] == "not_found")
        assert notice["data"]["word"] == "serendipity"
        assert "no card generated" in notice["data"]["message"]

    def test_missing_meaning_found_is_treated_as_found(self, client, monkeypatch):
        events = self._stream(client, monkeypatch, '{"word": "বাজার", "definition": "market"}')
        assert [e["data"]["word"] for e in events if e["type"] == "card_preview"] == ["বাজার"]
        assert not [e for e in events if e["type"] == "not_found"]

    def test_spelling_candidates_emit_suggestion_and_no_card(self, client, monkeypatch):
        events = self._stream(
            client,
            monkeypatch,
            '{"word": "", "misspelledWord": "প্ররিখা", "spellingCandidates": ['
            '{"word": "পরীক্ষা", "meaning": "test"}, {"word": "পরিখা", "meaning": "trench"}]}',
        )
        assert not [e for e in events if e["type"] in ("card_preview", "error")]
        suggestion = next(e for e in events if e["type"] == "not_found")["data"][
            "spellingSuggestion"
        ]
        assert suggestion["misspelled"] == "প্ররিখা"
        assert [c["word"] for c in suggestion["candidates"]] == ["পরীক্ষা", "পরিখা"]
