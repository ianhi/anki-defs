"""Reader names: words the learner marks as "not a word to learn" (a name, a place).

``PUT /api/reader/names`` sets or clears one surface for the deck's language. Free: it only
writes the per-language name list in ``lemma_index``, never an AI call. Marked surfaces are
neither known nor new (``known_check.classify``).
"""

from __future__ import annotations

from typing import Any

from bottle import Bottle, request, response

from .. import language_resolver, lemma_index
from ._limits import MAX_DECK_NAME_CHARS, MAX_NAME_SURFACE_CHARS, too_large


def _fail(message: str) -> dict[str, str]:
    response.status = 400
    return {"error": message}


def register(app: Bottle) -> None:
    @app.put("/api/reader/names")
    def set_name() -> dict[str, Any]:
        """Body ``{deck, surface, isName}``. Returns ``{surface, isName}``."""
        body = request.json or {}
        deck, surface, flag = body.get("deck"), body.get("surface"), body.get("isName")
        if not isinstance(deck, str) or not deck.strip():
            return _fail("deck is required")
        if not isinstance(surface, str) or not surface.strip():
            return _fail("surface is required")
        if not isinstance(flag, bool):
            return _fail("isName must be true or false")
        if len(deck) > MAX_DECK_NAME_CHARS:
            return _fail(too_large("deck name", len(deck), MAX_DECK_NAME_CHARS)["error"])
        if len(surface) > MAX_NAME_SURFACE_CHARS:
            return _fail(too_large("word", len(surface), MAX_NAME_SURFACE_CHARS)["error"])
        language = language_resolver.get_language_for_deck(deck.strip())
        lemma_index.set_name(lemma_index.language_code(language), surface.strip(), flag)
        return {"surface": surface.strip(), "isName": flag}
