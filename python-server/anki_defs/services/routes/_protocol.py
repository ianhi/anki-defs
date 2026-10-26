"""Protocol defining the Anki backend interface used by route modules.

``anki_engine.AnkiEngine`` is the one implementation (both servers run it, each over its own
transport); tests pass small fakes. Routes accept an ``AnkiBackend`` parameter instead of
``Any`` so that pyright can verify call signatures.
"""

from __future__ import annotations

import threading
from typing import Any, Protocol

from ..headwords import KnownWords
from ..note_types import CardType


class WordCacheBackend(Protocol):
    """The per-deck word cache / lemma index behind the comprehensibility route.

    Both engines own one (``word_cache.WordCache`` over their own notes fetcher). ``None``
    (no cache) makes the comprehensibility route answer 501.
    """

    def refresh_for(
        self,
        deck_name: str,
        force: bool = False,
        cancel: threading.Event | None = None,
        confirm_index: bool = False,
        retry_index: bool = False,
    ) -> None: ...

    def pending_index_calls(self, deck_name: str) -> int: ...

    def cached_words(self, deck_name: str) -> set[str]: ...

    def studied_words(self, deck_name: str, force: bool = False) -> frozenset[str]: ...

    def is_index_degraded(self, deck_name: str) -> bool: ...


class AnkiBackend(Protocol):
    """Minimal Anki backend interface consumed by shared route handlers."""

    def get_decks(self) -> list[str]: ...

    def get_models(self) -> list[str]: ...

    def get_model_fields(self, model_name: str) -> list[str]: ...

    def search_notes(self, query: str) -> list[dict[str, Any]]: ...

    def search_word(
        self, word: str, deck_name: str
    ) -> dict[str, Any] | None: ...

    def known_words(self, deck: str, recent_first: bool = True) -> KnownWords:
        """Studied vocabulary of ``deck`` (and subdecks): notes with a card out of the new queue.

        ``headwords`` deduplicated, recently reviewed first when ``recent_first``; ``forms``
        the most frequent words seen only inside sentences. Free (no AI).
        """
        ...

    def get_note(self, note_id: int) -> dict[str, Any] | None: ...

    def create_card(
        self,
        deck: str,
        card_type: CardType,
        word: str,
        definition: str,
        native_definition: str,
        example: str,
        translation: str,
        vocab_templates: dict[str, bool] | None = None,
        tags: list[str] | None = None,
        distractors: list[dict[str, str]] | None = None,
    ) -> tuple[int, str]: ...

    def delete_note(self, note_id: int) -> None: ...

    def sync(self) -> None: ...

    def get_status(self) -> dict[str, Any]: ...

    def check_migrations_for_deck(
        self,
        deck: str,
        card_types: list[CardType] | None = None,
    ) -> list[dict[str, Any]]: ...

    def check_template_versions(
        self,
        note_type_prefix: str,
    ) -> list[dict[str, Any]]: ...

    def update_model_templates(
        self,
        model_name: str,
        note_type_prefix: str,
        template_overrides: dict[str, dict[str, str]] | None = None,
        css_override: str | None = None,
    ) -> dict[str, Any]: ...
