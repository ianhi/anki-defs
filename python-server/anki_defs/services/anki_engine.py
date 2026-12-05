"""The one implementation of ``AnkiBackend``, shared by both Anki engines.

``anki_connect`` (HTTP to AnkiConnect) and the add-on's ``anki_service`` (direct ``mw.col``)
provide only an :class:`AnkiTransport`: find notes, read notes, write a note, note-type I/O.
Every decision -- which deck and fields a duplicate check searches, what "studied" means,
which tag guards deletion, how a card is built -- lives here, so the two engines cannot
drift apart.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Any, Protocol

import httpx

from . import language_resolver, lemma_index, note_type_sync
from .ai_circuit import AICircuitTripped
from .headwords import (
    KnownWords,
    deck_scope,
    deck_skips_ascii,
    headword,
    known_query,
    known_vocabulary,
    normalize_word,
    word_search_query,
    words_search_query,
)
from .known_check import Matcher, language_suffixes
from .note_type_sync import EnsuredModels, NoteTypeStore
from .note_types import CardType
from .word_cache import WordCache

log = logging.getLogger(__name__)

# Notes this tool created carry this tag, so the user can find them in the browser.
AUTO_GENERATED_TAG = "auto-generated"


class AnkiTransport(NoteTypeStore, Protocol):
    """The collection I/O an engine provides. No decisions, only reads and writes.

    An unreachable or closed collection raises ``RuntimeError`` (or ``httpx.HTTPError``).
    """

    def deck_names(self) -> list[str]: ...

    def find_notes(self, query: str) -> list[int]:
        """Note ids matching an Anki search, in Anki's order."""
        ...

    def notes_info(self, note_ids: list[int]) -> list[dict[str, Any]]:
        """``{"noteId", "modelName", "tags", "fields": {name: {"value", "order"}}}`` per
        existing note, in ``note_ids`` order; missing ids are skipped."""
        ...

    def add_note(self, deck: str, model_name: str, fields: dict[str, str], tags: list[str]) -> int:
        """Add a note (duplicates allowed: the user already confirmed) and return its id."""
        ...

    def store_media(self, filename: str, data: bytes) -> str:
        """Save a media file and return the name it was stored under (Anki or AnkiDroid may
        rename it)."""
        ...

    def sync(self) -> None: ...

    def is_connected(self) -> bool: ...


class AnkiEngine:
    """``AnkiBackend`` over a transport. Owns the engine's word cache and note-type cache."""

    def __init__(
        self, transport: AnkiTransport, get_settings: Callable[[], dict[str, Any]]
    ) -> None:
        self._t = transport
        self._get_settings = get_settings
        self._ensured: EnsuredModels = {}
        # Two concurrent card adds must not both create the same missing note type.
        self._ensure_lock = threading.Lock()
        self.word_cache = WordCache(
            self._deck_notes, lambda deck: self.known_words(deck, recent_first=False)
        )

    # --- reads ---

    def get_decks(self) -> list[str]:
        return self._t.deck_names()

    def get_models(self) -> list[str]:
        return self._t.model_names()

    def get_model_fields(self, model_name: str) -> list[str]:
        return self._t.field_names(model_name)

    def search_notes(self, query: str) -> list[dict[str, Any]]:
        ids = self._t.find_notes(query)
        return self._t.notes_info(ids) if ids else []

    def get_note(self, note_id: int) -> dict[str, Any] | None:
        notes = self._t.notes_info([note_id])
        return notes[0] if notes else None

    def search_word(self, word: str, deck_name: str) -> dict[str, Any] | None:
        """The first note whose headword field is ``word``, in any deck of ``deck_name``'s
        language (the top-level deck of every deck mapped to it).

        When no headword equals ``word``, an inflected form still counts: the note of its
        cached dictionary form, or of the studied word it is an inflectional suffix away
        from (``বইগুলো`` for ``বই``). Derived words are different words and never match.
        Free: nothing here calls AI.

        With Anki unreachable, falls back to the word cache and returns a stub note
        (``noteId`` 0) so duplicate detection still works offline.
        """
        roots = language_resolver.language_root_decks(deck_name)
        try:
            notes = self.search_notes(word_search_query(word, roots))
            if notes:
                return notes[0]
            candidates, _ = self._inflection_candidates(word, deck_name)
            if not candidates:
                return None
            notes = self.search_notes(words_search_query(candidates, roots))
            rank = {normalize_word(c): i for i, c in enumerate(candidates)}
            return min(
                notes,
                key=lambda n: rank.get(normalize_word(headword(n, roots) or ""), len(rank)),
                default=None,
            )
        except (httpx.HTTPError, RuntimeError):
            candidates, cached = self._inflection_candidates(word, deck_name)
            if normalize_word(word) in cached or any(
                normalize_word(c) in cached for c in candidates
            ):
                return {"noteId": 0, "modelName": "", "tags": [], "fields": {}}
            return None

    def _inflection_candidates(self, word: str, deck_name: str) -> tuple[list[str], frozenset[str]]:
        """Headwords ``word`` may be an inflected form of (cached lemma first, then the
        studied stem under an inflectional suffix), and the language's whole-deck word set
        (normalized)."""
        language = language_resolver.get_language_for_deck(deck_name)
        matcher = Matcher(
            self.word_cache.cached_words(deck_name), language_suffixes(language, "knownSuffixes")
        )
        key = normalize_word(word)
        candidates: list[str] = []
        lemma = lemma_index.cached_lemma(language["code"], word)
        if lemma and normalize_word(lemma) != key:
            candidates.append(lemma)
        hit = matcher.match(word)
        if hit is not None and hit[0] == "suffix" and hit[1] not in candidates:
            candidates.append(hit[1])
        return candidates, matcher.studied

    def known_words(self, deck: str, recent_first: bool = True) -> KnownWords:
        """Headwords of ``deck``'s language whose cards have left the new queue: every deck
        mapped to the language (``language_root_decks``), with subdecks.

        Recently reviewed (``rated:7``) first when ``recent_first``; deduplicated; plus the
        most frequent words that appear only in sentences (``headwords.known_vocabulary``).
        Free (no AI).
        """
        roots = language_resolver.language_root_decks(deck)
        ids = self._t.find_notes(known_query(roots, recent_only=True)) if recent_first else []
        seen = set(ids)
        ids = ids + [i for i in self._t.find_notes(known_query(roots)) if i not in seen]
        if not ids:
            return KnownWords([], [])
        return known_vocabulary(self._t.notes_info(ids), roots, deck_skips_ascii(deck))

    def _deck_notes(self, root_deck: str) -> list[dict[str, Any]]:
        """Notes of ``root_deck`` and all its descendants (the ``WordCache`` fetcher)."""
        return self.search_notes(deck_scope(root_deck))

    def get_status(self) -> dict[str, bool]:
        """Whether the collection is reachable; refreshes the word cache when it is.

        Free refresh only: this is the status poll, which must never start a paid
        lemma-index build. The build runs from the comprehensibility route.
        """
        try:
            connected = self._t.is_connected()
        except (httpx.HTTPError, RuntimeError):
            connected = False
        if connected:
            try:
                self.word_cache.refresh()
            except (httpx.HTTPError, RuntimeError, AICircuitTripped) as e:
                log.warning("Word cache refresh failed: %s", e)
        return {"connected": connected}

    # --- writes ---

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
    ) -> tuple[int, str]:
        """Create a note from a domain payload; returns ``(note_id, model_name)``.

        Resolves the deck's language, ensures its note type exists (auto-created on first
        use), builds the fields and embeds TTS audio. Runs on the calling thread: the slow,
        paid TTS synthesis must not block Anki's main thread (the add-on transport hops to
        main per call).
        """
        prepared = note_type_sync.prepare_card(
            self._get_settings(),
            self.ensure_language_models,
            self._t.store_media,
            deck,
            card_type,
            word,
            definition,
            native_definition,
            example,
            translation,
            vocab_templates,
            distractors,
        )
        log.info("Creating %s card with model: %s", card_type, prepared.model_name)
        note_id = self._t.add_note(
            deck, prepared.model_name, prepared.fields, tags or [AUTO_GENERATED_TAG]
        )
        if word:
            self.word_cache.add_word(word, deck)  # visible to the next comprehensibility check
        return note_id, prepared.model_name

    def sync(self) -> None:
        self._t.sync()

    # --- note types ---

    def ensure_language_models(
        self,
        language: dict[str, Any],
        note_type_prefix: str,
        tts_locale: str,
        card_types: list[CardType] | None = None,
    ) -> dict[str, str]:
        """Ensure the language's note types exist (``{card_type: model_name}``)."""
        with self._ensure_lock:
            return note_type_sync.ensure_language_models(
                self._t, self._ensured, language, note_type_prefix, tts_locale, card_types
            )

    def check_migrations_for_deck(
        self, deck: str, card_types: list[CardType] | None = None
    ) -> list[dict[str, Any]]:
        return note_type_sync.check_migrations_for_deck(
            self._t, self._ensured, self._get_settings(), deck, card_types
        )

    def check_template_versions(self, note_type_prefix: str) -> list[dict[str, Any]]:
        return note_type_sync.check_template_versions(
            self._t, self._get_settings(), note_type_prefix
        )

    def update_model_templates(
        self,
        model_name: str,
        note_type_prefix: str,
        template_overrides: dict[str, dict[str, str]] | None = None,
        css_override: str | None = None,
    ) -> dict[str, Any]:
        return note_type_sync.update_model_templates(
            self._t,
            self._get_settings(),
            model_name,
            note_type_prefix,
            template_overrides,
            css_override,
        )

    def reset_ensured_models_cache(self) -> None:
        """Drop the ensured-models cache (used by tests)."""
        self._ensured.clear()
