"""Persistent surface→lemma cache, one per language, and the paid lemmatize paths that feed it.

What a surface lemmatizes to does not depend on the deck, so the cache is keyed by
``(language code, surface)`` in SQLite (``session.language_lemmas``) and survives restarts.
Every paid lemmatize call writes here and every lemmatize path reads here first, so a
surface is paid for at most once per language:

- :func:`lemmatize` -- the passage paths (the comprehensibility route and
  ``/api/chat/lemmatize-batch``): cached surfaces cost nothing, only misses go to the AI.
- :func:`lemmatize_new_surfaces` -- the opt-in deck-side build: lemmatizes a deck's headwords
  so a deck that stores *inflected* headwords still matches a passage lemma. The lemmas it
  finds are unioned into the whole-deck word cache (:func:`lemmas_of`).

Surfaces are keyed by ``headwords.normalize_word`` (NFC, case-folded).
"""

from __future__ import annotations

import logging
import math
import threading
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx

from . import ai, ai_circuit, language_resolver
from ._utils import UsageAccumulator
from .gateway import AICancelled
from .headwords import normalize_word
from .session import (
    add_lemmas_to_db_cache,
    add_names,
    drop_legacy_deck_lemmas,
    load_lemma_cache,
    load_names,
    remove_name,
    take_legacy_deck_lemmas,
)

log = logging.getLogger(__name__)

# Surfaces per lemmatize AI call.
_LEMMATIZE_CHUNK = 150

# Persisted surface→lemma per language code, loaded on first use (not at import: a
# destructive one-shot migration must not run while a test or a tool merely imports us).
_index: dict[str, dict[str, str]] = {}
# Surfaces per language code that are not words to learn: names the lemmatizer flagged and
# words the user marked. Neither known nor new (see known_check.classify).
_names: dict[str, set[str]] = {}
_loaded = False
_load_lock = threading.Lock()

# Decks whose last lemma-indexing attempt was incomplete.
_degraded: set[str] = set()

# Decks whose build is waiting for the user to confirm its AI-call count
# (more than ai_circuit.CONFIRM_ABOVE_CALLS); deck -> calls it is waiting on.
_pending: dict[str, int] = {}


# After a failed (or partial) build, the deck is not retried automatically for this long;
# only an explicit user confirmation (``confirmed=True``) overrides it. Without it a
# persistent provider error would re-spend up to ~5 calls on every word-cache refresh.
FAILURE_BACKOFF_S = 30 * 60.0
_failed_at: dict[str, float] = {}  # deck -> time.monotonic() of the last failed build


def _ensure_loaded() -> None:
    """Load the persisted cache once; convert the old per-deck table if it is still there."""
    global _loaded
    with _load_lock:
        if _loaded:
            return
        for code, mapping in load_lemma_cache().items():
            _index.setdefault(code, {}).update(mapping)
        for code, surfaces in load_names().items():
            _names.setdefault(code, set()).update(surfaces)
        # One-shot: lemmas from before the cache was keyed by language, keyed by deck.
        legacy = take_legacy_deck_lemmas()
        converted: dict[str, dict[str, str]] = {}
        for deck, surface, lemma in legacy:
            code = language_resolver.get_language_for_deck(deck)["code"]
            converted.setdefault(code, {})[normalize_word(surface)] = lemma
        for code, mapping in converted.items():
            add_lemmas_to_db_cache(code, mapping)
            _index.setdefault(code, {}).update(mapping)
        drop_legacy_deck_lemmas()
        _loaded = True


def language_code(language: dict[str, Any] | None) -> str:
    """The cache key for ``language`` (the primary language when ``None``)."""
    return (language or language_resolver.get_default_language())["code"]


def _store(code: str, mapping: dict[str, str], names: Iterable[str] = ()) -> None:
    """Persist ``mapping`` (surface -> lemma) and the flagged ``names``; update the cache."""
    flagged = {normalize_word(n) for n in names if n}
    if flagged:
        add_names(code, flagged)
        _names.setdefault(code, set()).update(flagged)
    normalized = {normalize_word(s): lemma for s, lemma in mapping.items() if s and lemma}
    if not normalized:
        return
    # Persist before mutating in-memory: a process death between the
    # two should leave the on-disk state authoritative.
    add_lemmas_to_db_cache(code, normalized)
    _index.setdefault(code, {}).update(normalized)


def cached_lemma(code: str, surface: str) -> str | None:
    """The cached dictionary form of ``surface``, or ``None`` when it was never lemmatized."""
    _ensure_loaded()
    return _index.get(code, {}).get(normalize_word(surface))


def is_name(code: str, surface: str) -> bool:
    """Whether ``surface`` is a name or an ignored word in this language (never new)."""
    _ensure_loaded()
    return normalize_word(surface) in _names.get(code, ())


def set_name(code: str, surface: str, flag: bool) -> None:
    """Mark (or unmark) ``surface`` as a name for the language. Free; no AI."""
    _ensure_loaded()
    key = normalize_word(surface)
    if not key:
        return
    if flag:
        add_names(code, [key])
        _names.setdefault(code, set()).add(key)
    else:
        remove_name(code, key)
        _names.get(code, set()).discard(key)


def lemmas_of(code: str, surfaces: Iterable[str]) -> set[str]:
    """Normalized lemmas of those ``surfaces`` that are cached (the rest are skipped)."""
    _ensure_loaded()
    cache = _index.get(code, {})
    return {normalize_word(cache[k]) for k in (normalize_word(s) for s in surfaces) if k in cache}


class PassageTooLarge(ValueError):
    """A passage needs more lemmatize calls than one tap may make without confirmation."""


def lemmatize(
    forms: list[dict[str, str]],
    language: dict[str, Any] | None,
    cancel: threading.Event | None = None,
) -> tuple[dict[str, str], dict[str, Any] | None]:
    """Lemmatize passage forms, paying only for surfaces never lemmatized in this language.

    ``forms`` are ``{"surface", "sentence"}`` entries. Returns ``(lemmas, usage)`` mapping
    every input surface to its dictionary form; ``usage`` (summed) is ``None`` when the cache
    covered everything (no AI call). Misses go to ``ai.lemmatize_batch`` in chunks of
    ``_LEMMATIZE_CHUNK`` (several chunks run under one declared work plan; more than
    ``ai_circuit.CONFIRM_ABOVE_CALLS`` raises :class:`PassageTooLarge` before any call).
    Each chunk's result is persisted as it lands, so a failed chunk loses only itself.
    """
    code = language_code(language)
    _ensure_loaded()
    cache = _index.get(code, {})
    misses: dict[str, dict[str, str]] = {}
    for entry in forms:
        surface = entry.get("surface", "")
        key = normalize_word(surface)
        if surface and key not in cache and key not in misses:
            misses[key] = entry
    entries = list(misses.values())
    chunks = [entries[i : i + _LEMMATIZE_CHUNK] for i in range(0, len(entries), _LEMMATIZE_CHUNK)]
    if len(chunks) > ai_circuit.CONFIRM_ABOVE_CALLS:
        limit = ai_circuit.CONFIRM_ABOVE_CALLS * _LEMMATIZE_CHUNK
        raise PassageTooLarge(
            f"This text has {len(entries):,} words not seen before; one check handles up to "
            f"{limit:,}. Split it into shorter parts."
        )
    acc = UsageAccumulator()
    if len(chunks) == 1:
        fresh, names, usage = ai.lemmatize_batch(chunks[0], language, cancel)
        _store(code, fresh, names)
        acc.add(usage)
    elif chunks:
        with ai_circuit.work_plan(ai_circuit.padded(len(chunks)), "Lemmatizing a passage") as plan:
            _lemmatize_chunks_into(code, chunks, language, cancel, plan, acc)
    cache = _index.get(code, {})
    lemmas = {
        entry["surface"]: cache[normalize_word(entry["surface"])]
        for entry in forms
        if entry.get("surface") and normalize_word(entry["surface"]) in cache
    }
    return lemmas, acc.total()


def _lemmatize_chunks_into(
    code: str,
    chunks: list[list[dict[str, str]]],
    language: dict[str, Any] | None,
    cancel: threading.Event | None,
    plan: ai_circuit.Plan,
    acc: UsageAccumulator,
) -> None:
    """Run the chunks concurrently, storing each result; re-raise the first failure."""
    fn: Callable[..., Any] = ai.lemmatize_batch
    with ThreadPoolExecutor(max_workers=min(ai_circuit.BULK_WORKERS, len(chunks))) as pool:
        futures = [pool.submit(fn, chunk, language, cancel, plan) for chunk in chunks]
        error: BaseException | None = None
        for f in futures:
            try:
                fresh, names, usage = f.result()
            except (httpx.HTTPError, RuntimeError, ValueError, AICancelled) as e:
                error = error or e
                continue
            _store(code, fresh, names)
            acc.add(usage)
    if error is not None:
        raise error


def pending_calls(deck: str) -> int:
    """AI calls the deck's skipped index build is waiting to make (0 = none)."""
    return _pending.get(deck, 0)


def planned_calls(deck: str, surfaces: set[str]) -> int:
    """AI calls indexing ``surfaces`` would take now. Pure: no AI, no I/O."""
    return math.ceil(len(_uncached(deck, surfaces)) / _LEMMATIZE_CHUNK)


def _uncached(
    deck: str, surfaces: Iterable[str], language: dict[str, Any] | None = None
) -> list[str]:
    _ensure_loaded()
    code = language_code(language or language_resolver.get_language_for_deck(deck))
    cache = _index.get(code, {})
    return sorted({s for s in surfaces if normalize_word(s) not in cache})


def is_degraded(deck: str) -> bool:
    """Whether the last indexing pass for ``deck`` was incomplete."""
    return deck in _degraded


def lemmatize_new_surfaces(
    deck: str,
    surfaces: set[str],
    language: dict[str, Any] | None,
    cancel: threading.Event | None = None,
    confirmed: bool = False,
    retry: bool = False,
) -> dict[str, str]:
    """Lemmatize deck headword surfaces not already in the language's cache.

    A build of more than ``ai_circuit.CONFIRM_ABOVE_CALLS`` calls is NOT started unless
    ``confirmed``: the deck is marked degraded and the call count is left in
    :func:`pending_calls` for the caller to report. ``retry`` (an explicit user Retry)
    bypasses only the failure backoff, never that size gate. Otherwise the build runs
    under a declared work plan, refused up front if it does not fit.

    Persists new (surface, lemma) pairs and updates the in-memory cache.
    Returns the newly-added mapping. If indexing fails (partially or
    fully) the deck is marked degraded so callers can surface that fact
    to the user.
    """
    code = language_code(language or language_resolver.get_language_for_deck(deck))
    new = _uncached(deck, surfaces, language)
    if not new:
        _degraded.discard(deck)
        _pending.pop(deck, None)
        return {}

    calls = math.ceil(len(new) / _LEMMATIZE_CHUNK)
    if calls > ai_circuit.CONFIRM_ABOVE_CALLS and not confirmed:
        log.info("Lemma index for %s needs ~%d AI calls; waiting for confirmation", deck, calls)
        _pending[deck] = calls
        _degraded.add(deck)
        return {}
    _pending.pop(deck, None)
    if not (confirmed or retry) and _in_backoff(deck):
        log.info("Lemma index for %s failed recently; not retrying until the backoff ends", deck)
        _degraded.add(deck)
        return {}

    try:
        with ai_circuit.work_plan(ai_circuit.padded(calls), f"Indexing deck {deck}") as plan:
            new_lemmas, new_names, partial = _lemmatize_in_chunks(new, language, cancel, plan)
    except AICancelled:
        raise
    except (httpx.HTTPError, RuntimeError, ValueError, OSError) as e:
        log.warning("Lemma indexing failed for %s: %s", deck, e)
        _failed_at[deck] = time.monotonic()
        _degraded.add(deck)
        return {}

    _store(code, new_lemmas, new_names)

    if partial:
        _failed_at[deck] = time.monotonic()
        _degraded.add(deck)
    else:
        _failed_at.pop(deck, None)
        _degraded.discard(deck)
    return new_lemmas


def _in_backoff(deck: str) -> bool:
    failed = _failed_at.get(deck)
    return failed is not None and time.monotonic() - failed < FAILURE_BACKOFF_S


def _lemmatize_in_chunks(
    surfaces: list[str],
    language: dict[str, Any] | None,
    cancel: threading.Event | None = None,
    plan: ai_circuit.Plan | None = None,
) -> tuple[dict[str, str], set[str], bool]:
    """Run ``ai.lemmatize_batch`` over chunks, returning (mapping, names, partial)."""
    result: dict[str, str] = {}
    names: set[str] = set()
    chunks = [
        [{"surface": s, "sentence": ""} for s in surfaces[i : i + _LEMMATIZE_CHUNK]]
        for i in range(0, len(surfaces), _LEMMATIZE_CHUNK)
    ]
    if not chunks:
        return result, names, False
    partial = False
    max_workers = min(ai_circuit.BULK_WORKERS, len(chunks))
    fn: Callable[..., Any] = ai.lemmatize_batch
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = [pool.submit(fn, chunk, language, cancel, plan) for chunk in chunks]
        for f in futures:
            try:
                chunk_map, chunk_names, _ = f.result()
                result.update(chunk_map)
                names.update(chunk_names)
            except AICancelled:
                raise
            except (httpx.HTTPError, RuntimeError, ValueError) as e:
                log.warning("Lemma chunk failed: %s", e)
                partial = True
    return result, names, partial
