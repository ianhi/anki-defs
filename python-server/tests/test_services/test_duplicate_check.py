"""The duplicate check (``AnkiEngine.search_word``) finds inflected forms of a deck headword.

Free: nothing here may call AI. A cached lemma or an inflectional suffix over the deck's word set
decides; a derived word (``সতর্কতা`` from ``সতর্ক``) is a different word and is not a duplicate.
"""

from __future__ import annotations

import pytest

from anki_defs.services import lemma_index
from anki_defs.services.anki_engine import AnkiEngine
from anki_defs.services.settings import get_settings, save_settings

from ..scenario_fakes import FakeTransport

_BASIC = {
    "name": "Basic",
    "fields": ["Front", "Back"],
    "templates": [{"name": "Card 1", "front": "{{Front}}", "back": "{{Back}}"}],
}


def _note(note_id: int, front: str) -> dict[str, object]:
    return {
        "noteId": note_id,
        "deck": "Bangla::Reading",
        "model": "Basic",
        "tags": [],
        "fields": {"Front": front, "Back": ""},
    }


@pytest.fixture
def transport() -> FakeTransport:
    return FakeTransport(
        {
            "decks": ["Bangla::Chat", "Bangla::Reading"],
            "models": [_BASIC],
            "notes": [_note(1, "বই"), _note(2, "যাওয়া"), _note(3, "সতর্ক")],
        }
    )


@pytest.fixture
def engine(transport: FakeTransport) -> AnkiEngine:
    save_settings({"languages": [{"code": "bn-IN", "chatDeck": "Bangla::Chat"}]})
    engine = AnkiEngine(transport, get_settings)
    engine.get_status()  # fills the whole-deck word cache, as the client's status poll does
    return engine


def _unreachable(transport: FakeTransport) -> None:
    def down(query: str) -> list[int]:
        raise RuntimeError("Anki is not reachable")

    transport.find_notes = down  # type: ignore[method-assign]


def _id(engine: AnkiEngine, word: str) -> int | None:
    note = engine.search_word(word, "Bangla::Chat")
    return note["noteId"] if note else None


def test_an_exact_headword_is_found_as_before(engine: AnkiEngine) -> None:
    assert _id(engine, "বই") == 1


def test_an_inflected_form_finds_the_headword_note(engine: AnkiEngine) -> None:
    assert _id(engine, "বইগুলো") == 1


def test_an_inflected_form_is_a_duplicate_with_anki_unreachable(
    engine: AnkiEngine, transport: FakeTransport
) -> None:
    _unreachable(transport)
    assert _id(engine, "বইগুলো") == 0
    assert _id(engine, "কলম") is None


def test_a_cached_lemma_finds_the_headword_note(engine: AnkiEngine) -> None:
    lemma_index._store("bn-IN", {"গেলাম": "যাওয়া"})
    assert _id(engine, "গেলাম") == 2


def test_a_cached_lemma_is_a_duplicate_with_anki_unreachable(
    engine: AnkiEngine, transport: FakeTransport
) -> None:
    lemma_index._store("bn-IN", {"গেলাম": "যাওয়া"})
    _unreachable(transport)
    assert _id(engine, "গেলাম") == 0


def test_a_derived_word_is_not_a_duplicate(engine: AnkiEngine) -> None:
    assert _id(engine, "সতর্ক") == 3
    assert _id(engine, "সতর্কতা") is None


def test_a_word_that_only_ends_like_a_suffix_is_not_a_duplicate(engine: AnkiEngine) -> None:
    assert _id(engine, "টেবিলে") is None  # ে is a suffix, but টেবিল is not in the deck
