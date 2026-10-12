"""Integration tests for Bottle routes using WebTest."""

from __future__ import annotations

import pytest
from webtest import TestApp

from anki_defs.main import app


@pytest.fixture
def client():
    return TestApp(app, extra_environ={"REMOTE_ADDR": "127.0.0.1"})


class TestHealthAndPlatform:
    def test_health(self, client):
        resp = client.get("/api/health")
        assert resp.status_code == 200
        assert resp.json == {"status": "ok"}

    def test_platform(self, client):
        resp = client.get("/api/platform")
        assert resp.status_code == 200
        assert resp.json == {"platform": "web"}


class TestSettings:
    def test_get_settings(self, client):
        resp = client.get("/api/settings")
        assert resp.status_code == 200
        data = resp.json
        assert "aiProvider" not in data
        assert data["defaultDeck"] == "Bangla"
        assert data["ttsGoogleApiKey"] == ""
        assert data["openRouterVisionModel"] == "google/gemini-3.8-flash"

    def test_put_settings(self, client):
        resp = client.put_json(
            "/api/settings", {"openRouterVisionModel": "google/gemma-4-31b-it"}
        )
        assert resp.status_code == 200
        data = resp.json
        assert data["openRouterVisionModel"] == "google/gemma-4-31b-it"

    def test_masked_keys_ignored(self, client):
        client.put_json("/api/settings", {"ttsGoogleApiKey": "sk-test-1234"})
        masked = "\u2022" * 8 + "1234"
        client.put_json("/api/settings", {"ttsGoogleApiKey": masked})
        resp = client.get("/api/settings")
        assert resp.json["ttsGoogleApiKey"] == masked


class TestSession:
    def test_get_empty_session(self, client):
        resp = client.get("/api/session")
        assert resp.status_code == 200
        data = resp.json
        assert data["cards"] == []
        assert data["pendingQueue"] == []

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

    def test_usage(self, client):
        resp = client.get("/api/session/usage")
        assert resp.status_code == 200
        data = resp.json
        assert data["requestCount"] == 0

    def test_history(self, client):
        resp = client.get("/api/session/history")
        assert resp.status_code == 200
        data = resp.json
        assert data["total"] == 0
        assert data["items"] == []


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

    def test_preview_focused(self, client):
        resp = client.post_json(
            "/api/prompts/preview",
            {
                "newMessage": "সে বাজারে গেল",
                "highlightedWords": ["\u09ac\u09be\u099c\u09be\u09b0\u09c7"],
            },
        )
        assert resp.status_code == 200
        assert resp.json["mode"] == "focused-words"

    def test_preview_english_to_bangla(self, client):
        resp = client.post_json(
            "/api/prompts/preview",
            {"newMessage": "market", "mode": "english-to-target"},
        )
        assert resp.status_code == 200
        assert resp.json["mode"] == "english-to-target"

    def test_preview_missing_message(self, client):
        resp = client.post_json("/api/prompts/preview", {}, expect_errors=True)
        assert resp.status_code == 400


class TestTranslate:
    def test_passage_translates(self, client, monkeypatch):
        # Mock the AI provider to return a deterministic JSON response.
        from anki_defs.services import ai

        def fake_json(system, user, **_kw):
            return {
                "text": '{"translations": ["The first sentence.", "The second sentence."]}',
                "usage": {"inputTokens": 100, "outputTokens": 20, "provider": "test"},
            }

        monkeypatch.setattr(ai, "get_json_completion", fake_json)
        resp = client.post_json(
            "/api/translate/passage",
            {
                "sentences": ["প্রথম বাক্য।", "দ্বিতীয় বাক্য।"],
                "passage": "প্রথম বাক্য। দ্বিতীয় বাক্য।",
                "language": "bn-IN",
            },
        )
        assert resp.status_code == 200
        assert resp.json["translations"] == [
            "The first sentence.",
            "The second sentence.",
        ]
        assert resp.json["usage"]["provider"] == "test"

    def test_passage_pads_short_responses(self, client, monkeypatch):
        from anki_defs.services import ai

        def fake_json(system, user, **_kw):
            # AI returned 1 translation for 2 sentences — should be padded.
            return {"text": '{"translations": ["Only one."]}', "usage": None}

        monkeypatch.setattr(ai, "get_json_completion", fake_json)
        resp = client.post_json(
            "/api/translate/passage",
            {"sentences": ["প্রথম।", "দ্বিতীয়।"], "language": "bn-IN"},
        )
        assert resp.status_code == 200
        assert resp.json["translations"] == ["Only one.", ""]

    def test_passage_truncates_long_responses(self, client, monkeypatch):
        from anki_defs.services import ai

        def fake_json(system, user, **_kw):
            return {
                "text": '{"translations": ["A.", "B.", "C.", "D."]}',
                "usage": None,
            }

        monkeypatch.setattr(ai, "get_json_completion", fake_json)
        resp = client.post_json(
            "/api/translate/passage",
            {"sentences": ["এক।", "দুই।"], "language": "bn-IN"},
        )
        assert resp.status_code == 200
        assert resp.json["translations"] == ["A.", "B."]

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


class TestLemmatizeBatch:
    def test_returns_map(self, client, monkeypatch):
        from anki_defs.services import ai

        def fake_json(system, user, **_kw):
            return {
                "text": '{"lemmas": {"বাজারে": "বাজার", "যাচ্ছি": "যাওয়া"}}',
                "usage": {"inputTokens": 50, "outputTokens": 10, "provider": "test"},
            }

        monkeypatch.setattr(ai, "get_json_completion", fake_json)
        resp = client.post_json(
            "/api/chat/lemmatize-batch",
            {
                "forms": [
                    {"surface": "বাজারে", "sentence": "সে বাজারে যাচ্ছি।"},
                    {"surface": "যাচ্ছি", "sentence": "সে বাজারে যাচ্ছি।"},
                ],
                "deck": "Bangla",
            },
        )
        assert resp.status_code == 200
        assert resp.json["lemmas"] == {"বাজারে": "বাজার", "যাচ্ছি": "যাওয়া"}

    def test_falls_back_to_surface_when_ai_drops_a_form(self, client, monkeypatch):
        from anki_defs.services import ai

        def fake_json(system, user, **_kw):
            return {
                "text": '{"lemmas": {"বাজারে": "বাজার"}}',  # missing যাচ্ছি
                "usage": None,
            }

        monkeypatch.setattr(ai, "get_json_completion", fake_json)
        resp = client.post_json(
            "/api/chat/lemmatize-batch",
            {
                "forms": [{"surface": "বাজারে"}, {"surface": "যাচ্ছি"}],
                "deck": "Bangla",
            },
        )
        assert resp.status_code == 200
        assert resp.json["lemmas"]["বাজারে"] == "বাজার"
        assert resp.json["lemmas"]["যাচ্ছি"] == "যাচ্ছি"  # fell back to surface

    def test_rejects_oversized(self, client):
        resp = client.post_json(
            "/api/chat/lemmatize-batch",
            {"forms": [{"surface": str(i)} for i in range(200)], "deck": "Bangla"},
            expect_errors=True,
        )
        assert resp.status_code == 400


def _parse_sse_events(body: bytes | str) -> list[dict]:
    """Parse an SSE response body into a list of {type, data} events."""
    import json as _json

    text = body.decode() if isinstance(body, bytes) else body
    events: list[dict] = []
    for chunk in text.split("\n\n"):
        chunk = chunk.strip()
        if not chunk.startswith("data:"):
            continue
        payload = chunk[len("data:"):].strip()
        if payload:
            events.append(_json.loads(payload))
    return events


class TestComprehensibility:
    def test_cache_hits_skip_ai(self, client, monkeypatch):
        from anki_defs.services import ai, anki_connect

        monkeypatch.setattr(anki_connect, "refresh_word_cache_for", lambda *a, **k: None)
        monkeypatch.setattr(
            anki_connect, "get_cached_words", lambda deck: {"বাজার", "যাওয়া"}
        )
        called = {"ai": False}

        def fake_json(system, user, **_kw):
            called["ai"] = True
            return {"text": "{}", "usage": None}

        monkeypatch.setattr(ai, "get_json_completion", fake_json)
        resp = client.post_json(
            "/api/anki/comprehensibility",
            {
                "forms": [{"surface": "বাজার"}, {"surface": "যাওয়া"}],
                "deck": "Bangla",
            },
        )
        assert resp.status_code == 200
        assert called["ai"] is False
        events = _parse_sse_events(resp.body)
        assert any(e["type"] == "cache_check" and e["data"]["cacheKnown"] == 2 for e in events)
        done = next(e for e in events if e["type"] == "done")
        assert done["data"]["total"] == 2
        assert done["data"]["knownCount"] == 2
        assert done["data"]["unknownSurfaces"] == []

    def test_lemmatizes_misses_then_rechecks_cache(self, client, monkeypatch):
        from anki_defs.services import ai, anki_connect

        monkeypatch.setattr(anki_connect, "refresh_word_cache_for", lambda *a, **k: None)
        monkeypatch.setattr(anki_connect, "get_cached_words", lambda deck: {"বাজার"})

        def fake_json(system, user, **_kw):
            return {
                "text": '{"lemmas": {"বাজারে": "বাজার", "যাচ্ছি": "যাওয়া"}}',
                "usage": {"inputTokens": 50, "outputTokens": 10, "provider": "test"},
            }

        monkeypatch.setattr(ai, "get_json_completion", fake_json)
        resp = client.post_json(
            "/api/anki/comprehensibility",
            {
                "forms": [
                    {"surface": "বাজারে", "sentence": "সে বাজারে যাচ্ছি।"},
                    {"surface": "যাচ্ছি", "sentence": "সে বাজারে যাচ্ছি।"},
                ],
                "deck": "Bangla",
            },
        )
        assert resp.status_code == 200
        events = _parse_sse_events(resp.body)
        cache = next(e for e in events if e["type"] == "cache_check")
        assert cache["data"]["cacheKnown"] == 0
        assert cache["data"]["needingAi"] == 2
        done = next(e for e in events if e["type"] == "done")
        assert done["data"]["total"] == 2
        assert done["data"]["knownCount"] == 1
        assert done["data"]["unknownSurfaces"] == ["যাচ্ছি"]
        assert done["data"]["lemmas"]["বাজারে"] == "বাজার"

    def test_rejects_empty_forms(self, client):
        resp = client.post_json(
            "/api/anki/comprehensibility",
            {"forms": [], "deck": "Bangla"},
            expect_errors=True,
        )
        assert resp.status_code == 400


class TestLemmaIndex:
    def test_lemmatize_new_surfaces_persists_and_skips_known(self, monkeypatch):
        from anki_defs.services import ai, lemma_index

        # Empty out the per-process state for an isolated assertion.
        lemma_index._index.clear()
        lemma_index._degraded.discard("Bangla")

        captured_persisted: list[dict[str, str]] = []
        monkeypatch.setattr(
            lemma_index,
            "add_lemmas_to_db_cache",
            lambda deck, mapping: captured_persisted.append(dict(mapping)),
        )

        def fake_lemmatize_batch(forms, language, cancel=None):
            # Map each surface to surface + "_l" so we can tell apart.
            return {f["surface"]: f["surface"] + "_l" for f in forms}, None

        monkeypatch.setattr(ai, "lemmatize_batch", fake_lemmatize_batch)

        # First pass: index two new surfaces.
        new = lemma_index.lemmatize_new_surfaces("Bangla", {"a", "b"}, None)
        assert new == {"a": "a_l", "b": "b_l"}
        assert captured_persisted == [{"a": "a_l", "b": "b_l"}]
        assert lemma_index.lemma_values("Bangla") == {"a_l", "b_l"}
        assert not lemma_index.is_degraded("Bangla")

        # Second pass: only 'c' is new; 'a' is skipped.
        captured_persisted.clear()
        new = lemma_index.lemmatize_new_surfaces("Bangla", {"a", "b", "c"}, None)
        assert new == {"c": "c_l"}
        assert captured_persisted == [{"c": "c_l"}]

    def test_partial_chunk_failure_marks_degraded(self, monkeypatch):
        from anki_defs.services import ai, lemma_index

        lemma_index._index.clear()
        lemma_index._degraded.discard("X")
        monkeypatch.setattr(lemma_index, "add_lemmas_to_db_cache", lambda *a, **k: None)

        calls = {"n": 0}

        def fake_lemmatize_batch(forms, language, cancel=None):
            calls["n"] += 1
            if calls["n"] == 2:
                raise RuntimeError("simulated chunk failure")
            return {f["surface"]: f["surface"] for f in forms}, None

        monkeypatch.setattr(ai, "lemmatize_batch", fake_lemmatize_batch)
        # Force 3 chunks of 150.
        big = {f"s{i}" for i in range(300)}
        lemma_index.lemmatize_new_surfaces("X", big, None)
        assert lemma_index.is_degraded("X")


class TestLanguages:
    def test_get_languages(self, client):
        resp = client.get("/api/anki/languages")
        assert resp.status_code == 200
        data = resp.json
        assert "languages" in data
        assert isinstance(data["languages"], list)
        codes = [lang["code"] for lang in data["languages"]]
        assert "bn-IN" in codes
