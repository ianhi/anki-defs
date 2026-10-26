"""Words known only from sentences: tokenizer and the >= 2 notes rule (free, no AI)."""

from __future__ import annotations

from typing import Any

import pytest

from anki_defs.services import headwords


def _note(**fields: str) -> dict:
    return {"fields": {name: {"value": value} for name, value in fields.items()}}


def test_tokenize_keeps_bangla_vowel_signs_and_virama() -> None:
    assert headwords.tokenize("বাড়িতে তার, চাচার। ১২৩") == ["বাড়িতে", "তার", "চাচার"]
    assert headwords.tokenize("¿Dónde está el niño? Canción") == [
        "dónde",
        "está",
        "el",
        "niño",
        "canción",
    ]
    assert headwords.tokenize("ক্রিয়া") == ["ক্রিয়া"]  # virama inside a conjunct


def test_sentence_forms_need_two_notes_and_read_the_headword_field() -> None:
    notes = [
        _note(Word="চারখানা বই", Definition="four books"),
        _note(Word="বই", Definition="book"),
        _note(Word="তার", Definition="his"),
        _note(Word="কলম", Definition="pen", Example="তার <b>কলম</b> [sound:a.mp3] বাড়িতে"),
        _note(Word="x", Example="তার তার তার বাড়িতে"),  # repeats within one note count once
    ]

    forms = headwords.sentence_forms(notes)

    assert "বই" in forms  # from the phrase headword plus the "book" note
    assert forms.index("তার") < forms.index("বই")  # 3 notes before 2
    assert "বাড়িতে" in forms and "চারখানা" not in forms and "mp3" not in forms
    assert "four" not in forms  # one note only


def test_cloze_keeps_the_answer_and_drops_the_hint() -> None:
    notes = [_note(Text="Voy a {{c1::casa::house}} ahora"), _note(Text="Mi casa es grande")]

    forms = headwords.sentence_forms(notes)

    assert "casa" in forms and "house" not in forms


def test_skip_ascii_drops_english_glosses_for_non_latin_decks() -> None:
    notes = [_note(Word="বই", Ex="the book"), _note(Word="বই", Ex="the book")]

    assert "the" in headwords.sentence_forms(notes)
    assert headwords.sentence_forms(notes, skip_ascii=True) == ["বই"]


def test_known_vocabulary_excludes_headwords_from_forms(monkeypatch: pytest.MonkeyPatch) -> None:
    def skips(_deck: str) -> bool:
        return True

    monkeypatch.setattr(headwords, "deck_skips_ascii", skips)
    notes: list[Any] = [
        _note(Word="বই", Definition="book"),
        _note(Word="চারখানা বই", Definition="four books"),
        _note(Word="তার", Definition="his"),
        _note(Word="কলম", Example="তার কলম"),
    ]

    known = headwords.known_vocabulary(notes, "Bangla")

    assert known.headwords == ["বই", "চারখানা বই", "তার", "কলম"]
    assert known.forms == []  # বই, তার are headwords already


def test_word_search_query_spans_the_root_deck_and_every_headword_field() -> None:
    # The duplicate check from Bangla::Immersion must find a word studied in a sibling deck
    # (Bangla::Vocab) or a child (Bangla::Immersion::book), stored in a field named "Bangla".
    query = headwords.word_search_query('ঝো"লা', "Bangla::Immersion")
    assert query.startswith('("deck:Bangla" OR "deck:Bangla::*") (')
    assert '"Word:ঝো\\"লা"' in query
    assert '"Front:ঝো\\"লা"' in query
    assert '"Bangla:ঝো\\"লা"' in query
