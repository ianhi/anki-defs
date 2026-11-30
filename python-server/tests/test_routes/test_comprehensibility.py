"""Comprehensibility route and the lemma index."""

from __future__ import annotations

from tests.helpers import sse_body_events


class TestComprehensibility:
    def test_cache_hits_skip_ai(self, client, monkeypatch):
        from anki_defs.services import ai, anki_connect

        monkeypatch.setattr(anki_connect.engine.word_cache, "refresh_for", lambda *a, **k: None)
        monkeypatch.setattr(
            anki_connect.engine.word_cache,
            "studied_words",
            lambda deck, force=False: frozenset({"বাজার", "যাওয়া"}),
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
        events = sse_body_events(resp.body)
        assert any(e["type"] == "cache_check" and e["data"]["cacheKnown"] == 2 for e in events)
        done = next(e for e in events if e["type"] == "done")
        assert done["data"]["total"] == 2
        assert done["data"]["knownCount"] == 2
        assert done["data"]["unknownSurfaces"] == []

    def test_lemmatizes_misses_then_rechecks_cache(self, client, monkeypatch):
        from anki_defs.services import ai, anki_connect

        monkeypatch.setattr(anki_connect.engine.word_cache, "refresh_for", lambda *a, **k: None)
        monkeypatch.setattr(anki_connect.engine.word_cache, "cached_words", lambda deck: set())
        monkeypatch.setattr(
            anki_connect.engine.word_cache,
            "studied_words",
            lambda deck, force=False: frozenset({"বাজার"}),
        )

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
        events = sse_body_events(resp.body)
        cache = next(e for e in events if e["type"] == "cache_check")
        # বাজারে = studied বাজার + the suffix ে: known by code, so only যাচ্ছি goes to the AI.
        assert cache["data"]["cacheKnown"] == 1
        assert cache["data"]["needingAi"] == 1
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

        def fake_lemmatize_batch(forms, language, cancel=None, plan=None):
            # Map each surface to surface + "_l" so we can tell apart.
            return {f["surface"]: f["surface"] + "_l" for f in forms}, set(), None

        monkeypatch.setattr(ai, "lemmatize_batch", fake_lemmatize_batch)

        # First pass: index two new surfaces.
        new = lemma_index.lemmatize_new_surfaces("Bangla", {"a", "b"}, None)
        assert new == {"a": "a_l", "b": "b_l"}
        assert captured_persisted == [{"a": "a_l", "b": "b_l"}]
        assert lemma_index.lemmas_of("bn-IN", ["a", "b"]) == {"a_l", "b_l"}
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

        def fake_lemmatize_batch(forms, language, cancel=None, plan=None):
            calls["n"] += 1
            if calls["n"] == 2:
                raise RuntimeError("simulated chunk failure")
            return {f["surface"]: f["surface"] for f in forms}, set(), None

        monkeypatch.setattr(ai, "lemmatize_batch", fake_lemmatize_batch)
        # Force 3 chunks of 150.
        big = {f"s{i}" for i in range(300)}
        lemma_index.lemmatize_new_surfaces("X", big, None)
        assert lemma_index.is_degraded("X")


class TestLemmaIndexBackoff:
    def test_failed_build_is_not_retried_within_backoff_unless_confirmed(self, monkeypatch):
        from anki_defs.services import ai, lemma_index

        lemma_index._index.clear()
        lemma_index._failed_at.clear()
        monkeypatch.setattr(lemma_index, "add_lemmas_to_db_cache", lambda *a, **k: None)
        calls = {"n": 0}

        def failing(forms, language, cancel=None, plan=None):
            calls["n"] += 1
            raise RuntimeError("provider down")

        monkeypatch.setattr(ai, "lemmatize_batch", failing)
        clock = {"t": 1000.0}
        monkeypatch.setattr(lemma_index.time, "monotonic", lambda: clock["t"])

        lemma_index.lemmatize_new_surfaces("D", {"a"}, None)
        lemma_index.lemmatize_new_surfaces("D", {"a"}, None)  # every word-cache refresh
        assert calls["n"] == 1
        lemma_index.lemmatize_new_surfaces("D", {"a"}, None, confirmed=True)
        assert calls["n"] == 2
        clock["t"] += lemma_index.FAILURE_BACKOFF_S + 1
        lemma_index.lemmatize_new_surfaces("D", {"a"}, None)
        assert calls["n"] == 3

    def test_retry_lifts_the_backoff_but_never_the_size_gate(self, monkeypatch):
        from anki_defs.services import ai, ai_circuit, lemma_index

        lemma_index._index.clear()
        lemma_index._failed_at.clear()
        lemma_index._pending.clear()
        monkeypatch.setattr(lemma_index, "add_lemmas_to_db_cache", lambda *a, **k: None)
        calls = {"n": 0}

        def failing(forms, language, cancel=None, plan=None):
            calls["n"] += 1
            raise RuntimeError("provider down")

        monkeypatch.setattr(ai, "lemmatize_batch", failing)

        lemma_index.lemmatize_new_surfaces("small", {"a"}, None)  # fails, starts the backoff
        assert calls["n"] == 1
        lemma_index.lemmatize_new_surfaces("small", {"a"}, None, retry=True)
        assert calls["n"] == 2  # an explicit Retry runs inside the backoff

        big = {f"w{i}" for i in range((ai_circuit.CONFIRM_ABOVE_CALLS + 1) * 150)}
        assert lemma_index.planned_calls("big", big) > ai_circuit.CONFIRM_ABOVE_CALLS
        lemma_index.lemmatize_new_surfaces("big", big, None, retry=True)
        assert calls["n"] == 2  # still waiting for confirmation: no paid call
        assert lemma_index.pending_calls("big") > ai_circuit.CONFIRM_ABOVE_CALLS
