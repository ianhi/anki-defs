"""Passage translation route."""

from __future__ import annotations

import json

import pytest


class TestTranslate:
    @pytest.mark.parametrize(
        ("model_translations", "sentences", "expected"),
        [
            # Fewer translations than sentences are padded with "".
            (["Only one."], ["প্রথম।", "দ্বিতীয়।"], ["Only one.", ""]),
            # More translations than sentences are truncated.
            (["A.", "B.", "C.", "D."], ["এক।", "দুই।"], ["A.", "B."]),
        ],
    )
    def test_passage_fits_responses_to_the_sentence_count(
        self, client, monkeypatch, model_translations, sentences, expected
    ):
        from anki_defs.services import ai

        def fake_json(system, user, **_kw):
            return {"text": json.dumps({"translations": model_translations}), "usage": None}

        monkeypatch.setattr(ai, "get_json_completion", fake_json)
        resp = client.post_json(
            "/api/translate/passage",
            {"sentences": sentences, "language": "bn-IN"},
        )
        assert resp.status_code == 200
        assert resp.json["translations"] == expected

    def test_passage_rejects_empty_sentences(self, client):
        resp = client.post_json(
            "/api/translate/passage",
            {"sentences": [], "language": "bn-IN"},
            expect_errors=True,
        )
        assert resp.status_code == 400

    def test_passage_rejects_oversized_batch(self, client):
        resp = client.post_json(
            "/api/translate/passage",
            {"sentences": ["x"] * 51, "language": "bn-IN"},
            expect_errors=True,
        )
        assert resp.status_code == 400

    def test_passage_handles_malformed_ai_response(self, client, monkeypatch):
        from anki_defs.services import ai

        def fake_json(system, user, **_kw):
            return {"text": "not json at all", "usage": None}

        monkeypatch.setattr(ai, "get_json_completion", fake_json)
        resp = client.post_json(
            "/api/translate/passage",
            {"sentences": ["x"], "language": "bn-IN"},
            expect_errors=True,
        )
        assert resp.status_code == 502
