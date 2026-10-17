"""Per-deck word cache + lemma-index refresh (python-server only).

Offline duplicate detection and the comprehensibility route read from here. The cache
holds both the original Anki surface forms AND their AI-resolved lemmas, so a lookup by
either form hits. It is SQLite-backed (``session``) and refreshed from Anki through an
injected ``fetch_notes`` callable, which keeps this module free of any AnkiConnect
import (the engine owns the single ``WordCache`` instance).

Cost safety: the lemma-index build is paid AI work. ``refresh`` is free by default;
only ``refresh_for`` (the comprehensibility route) passes ``index_build=True``. The
status poll goes through ``refresh`` without it.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import defaultdict
from collections.abc import Callable
from typing import Any

import httpx

from . import language_resolver, lemma_index
from .gateway import AICancelled
from .session import add_word_to_db_cache, load_word_cache, replace_deck_cache
from .settings import get_settings

log = logging.getLogger(__name__)

_CACHE_TTL_MS = 5 * 60 * 1000  # 5 minutes


def get_root_deck(deck_name: str) -> str:
    """Get the top-level deck name (e.g. 'Bangla::Foo::Bar' -> 'Bangla')."""
    sep = deck_name.find("::")
    return deck_name[:sep] if sep != -1 else deck_name


class WordCache:
    """The word cache for one Anki engine.

    ``fetch_notes(root_deck)`` returns the notes-info dicts for the deck and all its
    descendants (empty list if none).
    """

    def __init__(self, fetch_notes: Callable[[str], list[dict[str, Any]]]) -> None:
        self._fetch_notes = fetch_notes
        self._words: dict[str, set[str]] = load_word_cache()
        for deck, words in self._words.items():
            # Merge lemma forms in at startup so a process restart doesn't
            # temporarily lose coverage while waiting for a TTL refresh.
            words |= lemma_index.lemma_values(deck)
            log.info('Loaded %d cached words for "%s" from disk', len(words), deck)

        self._last_refresh_per_deck: dict[str, int] = {}
        # Root decks whose lemma-index build was already considered this process (see refresh).
        self._index_attempted: set[str] = set()
        # Serializes concurrent refreshes for the same root deck. Two Bottle worker
        # threads can race into refresh; without this, both would
        # notesInfo + AI-lemmatize the same surfaces.
        self._refresh_locks: dict[str, threading.Lock] = defaultdict(threading.Lock)

    def refresh(
        self,
        deck_name: str | None = None,
        force: bool = False,
        cancel: threading.Event | None = None,
        confirm_index: bool = False,
        index_build: bool = False,
        retry_index: bool = False,
    ) -> None:
        """Refresh the word cache for ``deck_name`` (or the default deck).

        ``index_build`` allows the (paid) lemma-index build; only the comprehensibility route
        asks for it. The default is a free refresh, which is all the status poll gets.

        Per-deck TTL: a refresh for deck A doesn't suppress a needed refresh
        for deck B. Pass ``force=True`` to bypass the TTL (e.g. on
        comprehensibility request — the user wants accurate counts).
        """
        if deck_name is None:
            settings = get_settings()
            deck_name = settings.get("defaultDeck", "")
        if not deck_name:
            return

        root_deck = get_root_deck(deck_name)
        with self._refresh_locks[root_deck]:
            # Re-check the TTL after taking the lock: a sibling thread may
            # have just finished refreshing this deck while we waited.
            now = int(time.time() * 1000)
            last = self._last_refresh_per_deck.get(root_deck, 0)
            age_ms = now - last
            # A free refresh stamps the TTL too, so an index build that was never attempted
            # for this deck must not be skipped by it.
            needs_index = index_build and root_deck not in self._index_attempted
            if not force and not needs_index and last > 0 and age_ms < _CACHE_TTL_MS:
                log.debug(
                    'TTL hit for "%s" (age %dms < %dms), skip refresh',
                    root_deck,
                    age_ms,
                    _CACHE_TTL_MS,
                )
                return
            log.info(
                'Refreshing "%s" (force=%s, age=%s)',
                root_deck,
                force,
                "first-call" if last == 0 else f"{age_ms}ms",
            )
            self._do_refresh_locked(root_deck, cancel, confirm_index, index_build, retry_index)
            if index_build:
                self._index_attempted.add(root_deck)
            # Stamp only after a successful refresh: a failed one (AnkiConnect
            # down, breaker, cancel) raised above, so the next request retries
            # instead of serving stale/empty data for the whole TTL. One attempt
            # per request; nothing here loops.
            self._last_refresh_per_deck[root_deck] = int(time.time() * 1000)

    def _do_refresh_locked(
        self,
        root_deck: str,
        cancel: threading.Event | None = None,
        confirm_index: bool = False,
        index_build: bool = False,
        retry_index: bool = False,
    ) -> None:
        notes_info = self._fetch_notes(root_deck)
        if not notes_info:
            log.info('Word cache: no notes match deck:"%s"', root_deck)
            self._words[root_deck] = set()
            replace_deck_cache(root_deck, set())
            return

        words: set[str] = set()
        field_name_counts: dict[str, int] = {}
        for note in notes_info:
            if not note:
                continue
            fields = note.get("fields", {})
            # Track every field name we see so we can diagnose when the
            # heuristic below misses a non-standard note model.
            for fname in fields:
                field_name_counts[fname] = field_name_counts.get(fname, 0) + 1
            # Word-field name conventions, in priority order:
            #   "Word"            — auto-generated by this tool
            #   "Front"           — legacy / generic flashcard schemas
            #   <root_deck>       — common when a single deck per language
            #                       names the headword field after the deck
            #                       (e.g. deck "Bangla" has field "Bangla")
            value = (
                fields.get("Word", {}).get("value")
                or fields.get("Front", {}).get("value")
                or fields.get(root_deck, {}).get("value")
            )
            if value:
                words.add(value.lower())

        replace_deck_cache(root_deck, words)

        # Deck-side lemmatization is opt-in (settings.aiDeckLemmatization). It costs
        # one AI call per ~150 new surfaces and only helps decks whose headwords are
        # stored *inflected*. For a deck that already stores lemmas it maps each word
        # to itself — redundant paid work. When off we still union any lemmas already
        # cached from a previous run (already paid for), but make no new AI calls.
        # Passage words are lemmatized regardless, in the comprehensibility route.
        if index_build and get_settings().get("aiDeckLemmatization"):
            language = language_resolver.get_language_for_deck(root_deck)
            new_lemmas = lemma_index.lemmatize_new_surfaces(
                root_deck,
                words,
                language,
                cancel=cancel,
                confirmed=confirm_index,
                retry=retry_index,
            )
        else:
            new_lemmas = {}

        final_cache = words | lemma_index.lemma_values(root_deck)
        self._words[root_deck] = final_cache

        if len(words) < max(1, len(notes_info) // 4):
            log.warning(
                'Word cache: only %d/%d notes for "%s" yielded a Word/Front field. '
                "Field names seen: %s",
                len(words),
                len(notes_info),
                root_deck,
                sorted(field_name_counts.items(), key=lambda x: -x[1])[:10],
            )
        else:
            log.info(
                'Word cache refreshed for "%s": %d surfaces from %d notes '
                "(+%d new lemmas, %d total entries)",
                root_deck,
                len(words),
                len(notes_info),
                len(new_lemmas),
                len(final_cache),
            )

    def cached_words(self, deck_name: str) -> set[str]:
        """Return the lowercased word-cache set for a deck's root.

        Walks to the root deck (so sub-decks share their parent's cache).
        Returns an empty set if the deck has no cache yet.
        """
        return self._words.get(get_root_deck(deck_name), set())

    def is_index_degraded(self, deck_name: str) -> bool:
        """Whether the last lemma-indexing pass for ``deck_name`` was incomplete."""
        return lemma_index.is_degraded(get_root_deck(deck_name))

    def pending_index_calls(self, deck_name: str) -> int:
        """AI calls a skipped (unconfirmed) lemma-index build for the deck would make."""
        return lemma_index.pending_calls(get_root_deck(deck_name))

    def refresh_for(
        self,
        deck_name: str,
        force: bool = False,
        cancel: threading.Event | None = None,
        confirm_index: bool = False,
        retry_index: bool = False,
    ) -> None:
        """Refresh the cache for ``deck_name``, allowing the paid index build.

        ``retry_index`` (a user's explicit Retry) skips only the failure backoff of a small
        build; the size gate still needs ``confirm_index``.

        The connection-time refresh only covers the *default* deck, and for free.
        The comprehensibility route calls this to get a fresh count for any deck.
        """
        try:
            self.refresh(
                deck_name,
                force=force,
                cancel=cancel,
                confirm_index=confirm_index,
                index_build=True,
                retry_index=retry_index,
            )
        except AICancelled:
            raise
        except (httpx.HTTPError, RuntimeError) as e:
            log.warning("Word cache refresh failed for %s: %s", deck_name, e)

    def add_word(self, word: str, deck_name: str) -> None:
        """Add a word to the cache after successful card creation."""
        root_deck = get_root_deck(deck_name)
        lower = word.lower()
        self._words.setdefault(root_deck, set()).add(lower)
        add_word_to_db_cache(lower, root_deck)
