"""Tests for anki_connect: ensure_language_models + create_card orchestration.

The AnkiConnect HTTP calls are mocked at the ``_invoke`` layer so these tests
never hit a real Anki instance.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

import pytest

from anki_defs.services import anki_connect, language_resolver


@pytest.fixture(autouse=True)
def _reset_caches():
    anki_connect.engine.reset_ensured_models_cache()
    yield
    anki_connect.engine.reset_ensured_models_cache()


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
    """Decisions are tested in test_note_type_sync; this checks the AnkiConnect mapping."""

    def test_creates_missing_models(self, patched):
        engine = anki_connect.engine
        result = engine.ensure_language_models(BN_LANG, "anki-defs", "bn-IN", ["vocab"])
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


class TestCreateCardVocab:
    def test_builds_fields_and_calls_addnote(self, patched, monkeypatch):
        # Stub the language resolver so we don't depend on settings state.
        monkeypatch.setattr(
            language_resolver, "get_language_for_deck", lambda deck: BN_LANG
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
        note_id, model_name = anki_connect.engine.create_card(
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
            language_resolver, "get_language_for_deck", lambda deck: BN_LANG
        )
        monkeypatch.setattr(
            anki_connect,
            "get_settings",
            lambda: {"noteTypePrefix": "anki-defs"},
        )
        anki_connect.engine.create_card(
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


class TestKnownWords:
    def test_recent_first_deduped_headwords_from_studied_cards(self):
        notes = {
            1: {"fields": {"Word": {"value": "Perro"}}},
            2: {"fields": {"Front": {"value": "gato"}}},
            3: {"fields": {"Spanish": {"value": "casa"}}},  # field named after the root deck
            4: {"fields": {"Word": {"value": "perro"}}},  # case-insensitive duplicate of 1
            5: {"fields": {"Other": {"value": "ignored"}}},  # no headword field
        }
        queries: list[str] = []

        def invoke(action: str, **params: Any) -> Any:
            if action == "findNotes":
                queries.append(params["query"])
                return [3, 4] if "rated:7" in params["query"] else [1, 2, 3, 4, 5]
            if action == "notesInfo":
                return [
                    {"noteId": n, "modelName": "M", "tags": [], **notes[n]}
                    for n in params["notes"]
                ]
            raise AssertionError(action)

        with patch.object(anki_connect, "_invoke", side_effect=invoke):
            words = anki_connect.engine.known_words("Spanish::Verbs")

        assert words.headwords == ["casa", "perro", "gato"]
        assert all("-is:new" in q for q in queries)
        assert queries[0].endswith("rated:7")
        assert '"deck:Spanish::*"' in queries[0]  # the language's top-level deck

    def test_known_words_merge_across_every_deck_of_the_language(self):
        # Spanish is studied in two top-level decks; a card made from the Reader deck sees both.
        settings = {
            "deckLanguages": {"Spanish": "es-MX", "Immersion": "es-MX", "Bangla": "bn-IN"},
            "languages": [{"code": "es-MX"}, {"code": "bn-IN"}],
        }
        notes = {
            1: {"fields": {"Word": {"value": "casa"}}},  # studied in Spanish
            2: {"fields": {"Word": {"value": "perro"}}},  # studied in Immersion
        }
        queries: list[str] = []

        def invoke(action: str, **params: Any) -> Any:
            if action == "findNotes":
                queries.append(params["query"])
                return [1, 2]
            if action == "notesInfo":
                return [
                    {"noteId": n, "modelName": "M", "tags": [], **notes[n]}
                    for n in params["notes"]
                ]
            raise AssertionError(action)

        with (
            patch.object(anki_connect, "_invoke", side_effect=invoke),
            patch("anki_defs.services.language_resolver.get_settings", return_value=settings),
        ):
            words = anki_connect.engine.known_words("Immersion::Reading", recent_first=False)

        assert words.headwords == ["casa", "perro"]
        assert '"deck:Spanish::*"' in queries[0] and '"deck:Immersion::*"' in queries[0]
        assert "Bangla" not in queries[0]  # another language's deck is not known vocabulary
