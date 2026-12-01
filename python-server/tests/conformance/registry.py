"""``"module.function"`` → a callable taking the case ``input``; neutral error kinds.

Every fixture's ``function`` must be here, and every entry must have a fixture file. The Kotlin
runner keeps the same registry (``android/core/src/test/.../conformance/Registry.kt``).
"""

from __future__ import annotations

from anki_defs.services import headwords
from anki_defs.services.http_errors import ClientError

from .runner import ErrorMapper, Function, Json


def _client_error(e: Exception) -> dict[str, Json]:
    assert isinstance(e, ClientError)
    return {"kind": "client_error", "status": e.status}


def _known_vocabulary(i: Json) -> Json:
    known = headwords.known_vocabulary(i["notes"], i["rootDecks"], i["skipAscii"])
    return {"headwords": known.headwords, "forms": known.forms}


def _studied_words(i: Json) -> Json:
    return headwords.studied_words(headwords.KnownWords(i["headwords"], i["forms"]))


def _sentence_forms(i: Json) -> Json:
    return headwords.sentence_forms(
        i["notes"],
        min_notes=i.get("minNotes", headwords.SENTENCE_FORM_MIN_NOTES),
        skip_ascii=i.get("skipAscii", False),
    )


FUNCTIONS: dict[str, Function] = {
    # headwords
    "headwords.normalize_word": lambda i: headwords.normalize_word(i["text"]),
    "headwords.is_definition_field": lambda i: headwords.is_definition_field(i["name"]),
    "headwords.get_root_deck": lambda i: headwords.get_root_deck(i["deck"]),
    "headwords.escape_search_term": lambda i: headwords.escape_search_term(i["text"]),
    "headwords.deck_scope": lambda i: headwords.deck_scope(i["deck"]),
    "headwords.decks_scope": lambda i: headwords.decks_scope(i["decks"]),
    "headwords.known_query": lambda i: headwords.known_query(i["decks"], i["recentOnly"]),
    "headwords.headword_fields": lambda i: headwords.headword_fields(i["rootDecks"]),
    "headwords.headword": lambda i: headwords.headword(i["note"], i["rootDecks"]),
    "headwords.word_search_query": lambda i: headwords.word_search_query(i["word"], i["rootDecks"]),
    "headwords.ordered_unique_headwords": lambda i: headwords.ordered_unique_headwords(
        i["notes"], i["rootDecks"]
    ),
    "headwords._field_text": lambda i: headwords._field_text(i["value"]),  # pyright: ignore[reportPrivateUsage]
    "headwords.tokenize": lambda i: headwords.tokenize(i["text"]),
    "headwords.sentence_forms": _sentence_forms,
    "headwords.known_vocabulary": _known_vocabulary,
    "headwords.studied_words": _studied_words,
}

# First match wins: list subclasses before their bases. ``value_error`` stays last because
# ``ValueError`` is a base of many library errors.
ERRORS: list[tuple[type[Exception], ErrorMapper]] = [
    (ClientError, _client_error),
    (ValueError, lambda e: {"kind": "value_error"}),
]
