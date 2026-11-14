"""Tests for word_cache: deck-lemmatization gating, TTL stamping and the free status poll.

AnkiConnect is mocked at ``anki_connect._invoke`` (or a fake fetcher), so nothing hits Anki.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

from anki_defs.services import anki_connect, word_cache
from anki_defs.services.headwords import KnownWords

BN_LANG = {"code": "bn-IN", "name": "Bangla (India)", "ttsLocale": "bn-IN"}


class TestDeckLemmatizationGating:
    """settings.aiDeckLemmatization gates the deck-side AI lemmatization."""

    def _refresh(self, monkeypatch, *, enabled: bool):
        notes = {
            1: {"fields": {"Word": {"value": "বাজারে"}}},
        }

        def fake_invoke(action: str, **params: Any) -> Any:
            if action == "findNotes":
                return list(notes)
            if action == "notesInfo":
                return [notes[n] for n in params["notes"]]
            return None

        called = {"count": 0}

        def fake_lemmatize(deck, surfaces, language, cancel=None, confirmed=False, retry=False):  # noqa: ANN001
            called["count"] += 1
            return {}

        cache = word_cache.WordCache(
            lambda deck: list(notes.values()), lambda deck: KnownWords([], [])
        )
        monkeypatch.setattr(word_cache, "get_settings", lambda: {"aiDeckLemmatization": enabled})
        monkeypatch.setattr(
            word_cache.language_resolver, "get_language_for_deck", lambda deck: BN_LANG
        )
        monkeypatch.setattr(word_cache.lemma_index, "lemmatize_new_surfaces", fake_lemmatize)
        monkeypatch.setattr(word_cache.lemma_index, "lemmas_of", lambda code, words: set())
        monkeypatch.setattr(word_cache, "replace_deck_cache", lambda deck, words: None)
        cache._do_refresh_locked("Bangla", BN_LANG, index_build=True)
        return called["count"]

    def test_off_skips_ai_lemmatization(self, monkeypatch):
        assert self._refresh(monkeypatch, enabled=False) == 0

    def test_on_runs_ai_lemmatization(self, monkeypatch):
        assert self._refresh(monkeypatch, enabled=True) == 1


class TestWordCacheRefreshStamp:
    def test_failed_refresh_does_not_stamp_the_ttl(self, monkeypatch):
        import httpx

        anki_connect.engine.word_cache._last_refresh_per_deck.pop("StampDeck", None)
        calls = {"n": 0}

        def flaky_invoke(action: str, **params: Any) -> Any:
            calls["n"] += 1
            if calls["n"] == 1:
                raise httpx.ConnectError("anki is down")
            return []  # findNotes: empty deck

        monkeypatch.setattr(anki_connect, "_invoke", flaky_invoke)
        monkeypatch.setattr(word_cache, "replace_deck_cache", lambda deck, words: None)

        anki_connect.engine.word_cache.refresh_for("StampDeck")  # fails, swallowed
        assert "StampDeck" not in anki_connect.engine.word_cache._last_refresh_per_deck

        anki_connect.engine.word_cache.refresh_for("StampDeck")  # next request retries, once
        assert calls["n"] == 2
        assert anki_connect.engine.word_cache._last_refresh_per_deck["StampDeck"] > 0


def test_status_poll_never_calls_the_ai_but_comprehensibility_refresh_does(monkeypatch):
    from anki_defs.services import ai, lemma_index

    lemma_index._index.clear()
    lemma_index._failed_at.clear()
    anki_connect.engine.word_cache._last_refresh_per_deck.clear()
    anki_connect.engine.word_cache._index_attempted.clear()
    monkeypatch.setattr(lemma_index, "add_lemmas_to_db_cache", lambda *a, **k: None)
    monkeypatch.setattr(
        word_cache,
        "get_settings",
        lambda: {"defaultDeck": "Bangla", "aiDeckLemmatization": True},
    )
    monkeypatch.setattr(word_cache, "get_root_deck", lambda d: d)
    monkeypatch.setattr(word_cache.language_resolver, "get_language_for_deck", lambda d: BN_LANG)
    ai_calls: list[int] = []

    def fake_lemmatize_batch(forms, language, cancel=None, plan=None):
        ai_calls.append(len(forms))
        return {f["surface"]: f["surface"] for f in forms}, set(), None

    monkeypatch.setattr(ai, "lemmatize_batch", fake_lemmatize_batch)

    def invoke(action: str, **params: Any) -> Any:
        if action == "findNotes":
            return [1]
        if action == "notesInfo":
            word = {"Word": {"value": "বাজারে"}}
            return [{"noteId": 1, "modelName": "M", "tags": [], "fields": word}]
        return 6

    with patch.object(anki_connect, "_invoke", side_effect=invoke):
        for _ in range(3):
            assert anki_connect.engine.get_status()["connected"] is True
        assert ai_calls == []  # the 10 s status poll is free
        # TTL-fresh, yet the index still builds
        anki_connect.engine.word_cache.refresh_for("Bangla")
    assert ai_calls == [1]


def test_sentence_forms_are_known_but_never_sent_to_the_paid_index(monkeypatch):
    notes = [
        {"fields": {"Word": {"value": "চারখানা বই"}, "Definition": {"value": "four books"}}},
        {
            "fields": {
                "Word": {"value": "বই"},
                "Definition": {"value": "book"},
                "Ex": {"value": "তার বই"},
            }
        },
        {"fields": {"Word": {"value": "কলম"}, "Ex": {"value": "তার কলম"}}},
    ]

    sent: list[set[str]] = []

    def fake_lemmatize(deck, surfaces, language, cancel=None, confirmed=False, retry=False):  # noqa: ANN001
        sent.append(set(surfaces))
        return {}

    cache = word_cache.WordCache(lambda deck: notes, lambda deck: KnownWords([], []))
    monkeypatch.setattr(word_cache, "get_settings", lambda: {"aiDeckLemmatization": True})
    monkeypatch.setattr(
        word_cache.language_resolver,
        "get_language_for_deck",
        lambda d: {"script": "bengali", "code": "bn-IN"},
    )
    monkeypatch.setattr(word_cache.lemma_index, "lemmatize_new_surfaces", fake_lemmatize)
    monkeypatch.setattr(word_cache.lemma_index, "lemmas_of", lambda code, words: set())
    monkeypatch.setattr(word_cache, "replace_deck_cache", lambda deck, words: None)

    cache._do_refresh_locked("Bangla", {"script": "bengali", "code": "bn-IN"}, index_build=True)

    words = cache.cached_words("Bangla")
    assert "তার" in words  # only ever inside sentences
    assert "four" not in words and "চারখানা বই" in words
    # Deck-side lemmatization (opt-in, paid) sees headwords only, not thousands of forms.
    assert sent == [{"চারখানা বই", "বই", "কলম"}]
