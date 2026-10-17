"""Tests for anki_connect: ensure_language_models + create_card orchestration.

The AnkiConnect HTTP calls are mocked at the ``_invoke`` layer so these tests
never hit a real Anki instance.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

import pytest

from anki_defs.services import anki_connect


@pytest.fixture(autouse=True)
def _reset_caches():
    anki_connect.reset_ensured_models_cache()
    yield
    anki_connect.reset_ensured_models_cache()


class FakeAnki:
    """Tracks AnkiConnect calls for assertions."""

    def __init__(self, existing_models: list[str] | None = None) -> None:
        self.existing_models: list[str] = list(existing_models or [])
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.next_note_id = 1001

    def invoke(self, action: str, **params: Any) -> Any:
        self.calls.append((action, params))
        if action == "modelNames":
            return list(self.existing_models)
        if action == "createModel":
            self.existing_models.append(params["modelName"])
            return None
        if action == "addNote":
            note_id = self.next_note_id
            self.next_note_id += 1
            return note_id
        if action == "findNotes":
            return []
        return None


@pytest.fixture
def fake_anki():
    return FakeAnki()


@pytest.fixture
def patched(fake_anki):
    with patch.object(anki_connect, "_invoke", side_effect=fake_anki.invoke):
        yield fake_anki


BN_LANG = {
    "code": "bn-IN",
    "name": "Bangla (India)",
    "ttsLocale": "bn-IN",
}


class TestEnsureLanguageModels:
    def test_creates_missing_models(self, patched):
        result = anki_connect.ensure_language_models(BN_LANG, "anki-defs", "bn-IN", ["vocab"])
        assert result["vocab"] == "anki-defs-bn-IN"
        create_calls = [c for c in patched.calls if c[0] == "createModel"]
        assert len(create_calls) == 1
        created = create_calls[0][1]
        assert created["modelName"] == "anki-defs-bn-IN"
        assert "Word" in created["inOrderFields"]
        assert created["isCloze"] is False
        # Templates use AnkiConnect shape
        assert set(created["cardTemplates"][0].keys()) == {"Name", "Front", "Back"}
        # Locale substituted
        assert "tts bn_IN:Word" in created["cardTemplates"][0]["Back"]

    def test_idempotent_when_model_already_exists(self, patched):
        patched.existing_models = ["anki-defs-bn-IN"]
        anki_connect.ensure_language_models(BN_LANG, "anki-defs", "bn-IN", ["vocab"])
        create_calls = [c for c in patched.calls if c[0] == "createModel"]
        assert create_calls == []

    def test_caches_across_calls(self, patched):
        anki_connect.ensure_language_models(BN_LANG, "anki-defs", "bn-IN", ["vocab"])
        first_call_count = len(patched.calls)
        # Second call: cache hit → no additional AnkiConnect calls at all.
        anki_connect.ensure_language_models(BN_LANG, "anki-defs", "bn-IN", ["vocab"])
        assert len(patched.calls) == first_call_count

    def test_all_three_defaults(self, patched):
        result = anki_connect.ensure_language_models(BN_LANG, "anki-defs", "bn-IN")
        assert set(result.keys()) == {"vocab", "cloze", "mcCloze"}
        created_names = [
            c[1]["modelName"] for c in patched.calls if c[0] == "createModel"
        ]
        assert "anki-defs-bn-IN" in created_names
        assert "anki-defs-bn-IN-cloze" in created_names
        assert "anki-defs-bn-IN-mc-cloze" in created_names


class TestCreateCardVocab:
    def test_builds_fields_and_calls_addnote(self, patched, monkeypatch):
        # Stub the language resolver so we don't depend on settings state.
        monkeypatch.setattr(
            anki_connect.ai, "get_language_for_deck", lambda deck: BN_LANG
        )
        # Stub settings for noteTypePrefix + vocabCardTemplates defaults.
        monkeypatch.setattr(
            anki_connect,
            "get_settings",
            lambda: {
                "noteTypePrefix": "anki-defs",
                "vocabCardTemplates": {
                    "recognition": True,
                    "production": False,
                    "listening": True,
                },
            },
        )
        note_id, model_name = anki_connect.create_card(
            deck="Bangla",
            card_type="vocab",
            word="বাজার",
            definition="market",
            native_definition="বাজার হলো",
            example="আমি বাজারে যাচ্ছি",
            translation="I am going",
        )
        assert note_id == 1001
        assert model_name == "anki-defs-bn-IN"
        add_calls = [c for c in patched.calls if c[0] == "addNote"]
        assert len(add_calls) == 1
        note = add_calls[0][1]["note"]
        assert note["deckName"] == "Bangla"
        assert note["modelName"] == "anki-defs-bn-IN"
        fields = note["fields"]
        assert fields["Word"] == "বাজার"
        assert fields["EnableRecognition"] == "1"
        assert fields["EnableProduction"] == ""
        assert fields["EnableListening"] == "1"
        # Ensures model was created on the way.
        create_calls = [c for c in patched.calls if c[0] == "createModel"]
        assert len(create_calls) == 1

class TestCreateCardCloze:
    def test_cloze_builds_text_and_uses_cloze_model(self, patched, monkeypatch):
        monkeypatch.setattr(
            anki_connect.ai, "get_language_for_deck", lambda deck: BN_LANG
        )
        monkeypatch.setattr(
            anki_connect,
            "get_settings",
            lambda: {"noteTypePrefix": "anki-defs"},
        )
        anki_connect.create_card(
            deck="Bangla",
            card_type="cloze",
            word="বাজার",
            definition="market",
            native_definition="",
            example="আমি {{c1::বাজার}}ে যাচ্ছি",
            translation="I am going to the market",
        )
        note = [c for c in patched.calls if c[0] == "addNote"][0][1]["note"]
        assert note["modelName"] == "anki-defs-bn-IN-cloze"
        assert note["fields"]["Text"] == "আমি {{c1::বাজার}}ে যাচ্ছি"
        assert note["fields"]["English"] == "I am going to the market"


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

        def fake_lemmatize(deck, surfaces, language, cancel=None, confirmed=False):  # noqa: ANN001
            called["count"] += 1
            return {}

        monkeypatch.setattr(anki_connect, "_invoke", fake_invoke)
        monkeypatch.setattr(anki_connect, "get_settings", lambda: {"aiDeckLemmatization": enabled})
        monkeypatch.setattr(anki_connect.ai, "get_language_for_deck", lambda deck: BN_LANG)
        monkeypatch.setattr(anki_connect.lemma_index, "lemmatize_new_surfaces", fake_lemmatize)
        monkeypatch.setattr(anki_connect.lemma_index, "lemma_values", lambda deck: set())
        monkeypatch.setattr(anki_connect, "replace_deck_cache", lambda deck, words: None)
        anki_connect._do_refresh_locked("Bangla", index_build=True)
        return called["count"]

    def test_off_skips_ai_lemmatization(self, monkeypatch):
        assert self._refresh(monkeypatch, enabled=False) == 0

    def test_on_runs_ai_lemmatization(self, monkeypatch):
        assert self._refresh(monkeypatch, enabled=True) == 1


class TestWordCacheRefreshStamp:
    def test_failed_refresh_does_not_stamp_the_ttl(self, monkeypatch):
        import httpx

        anki_connect._last_cache_refresh_per_deck.pop("StampDeck", None)
        calls = {"n": 0}

        def flaky_invoke(action: str, **params: Any) -> Any:
            calls["n"] += 1
            if calls["n"] == 1:
                raise httpx.ConnectError("anki is down")
            return []  # findNotes: empty deck

        monkeypatch.setattr(anki_connect, "_invoke", flaky_invoke)
        monkeypatch.setattr(anki_connect, "replace_deck_cache", lambda deck, words: None)

        anki_connect.refresh_word_cache_for("StampDeck")  # fails, swallowed
        assert "StampDeck" not in anki_connect._last_cache_refresh_per_deck

        anki_connect.refresh_word_cache_for("StampDeck")  # next request retries, once
        assert calls["n"] == 2
        assert anki_connect._last_cache_refresh_per_deck["StampDeck"] > 0


def test_status_poll_never_calls_the_ai_but_comprehensibility_refresh_does(monkeypatch):
    from anki_defs.services import ai, lemma_index

    lemma_index._index.clear()
    lemma_index._failed_at.clear()
    anki_connect._last_cache_refresh_per_deck.clear()
    anki_connect._index_attempted.clear()
    monkeypatch.setattr(lemma_index, "add_lemmas_to_db_cache", lambda *a, **k: None)
    monkeypatch.setattr(
        anki_connect,
        "get_settings",
        lambda: {"defaultDeck": "Bangla", "aiDeckLemmatization": True},
    )
    monkeypatch.setattr(anki_connect, "_get_root_deck", lambda d: d)
    monkeypatch.setattr(anki_connect.ai, "get_language_for_deck", lambda d: None)
    ai_calls: list[int] = []

    def fake_lemmatize_batch(forms, language, cancel=None, plan=None):
        ai_calls.append(len(forms))
        return {f["surface"]: f["surface"] for f in forms}, None

    monkeypatch.setattr(ai, "lemmatize_batch", fake_lemmatize_batch)

    def invoke(action: str, **params: Any) -> Any:
        if action == "findNotes":
            return [1]
        if action == "notesInfo":
            return [{"fields": {"Word": {"value": "বাজারে"}}}]
        return 6

    with patch.object(anki_connect, "_invoke", side_effect=invoke):
        for _ in range(3):
            assert anki_connect.test_connection() is True
        assert ai_calls == []  # the 10 s status poll is free
        anki_connect.refresh_word_cache_for("Bangla")  # TTL-fresh, yet the index still builds
    assert ai_calls == [1]
