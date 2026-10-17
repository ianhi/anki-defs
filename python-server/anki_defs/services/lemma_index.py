"""Persistent surface→lemma index per deck.

The Anki word cache stores whatever surface form a card's headword field
holds (often inflected: ``বাজারে`` instead of the lemma ``বাজার``). When
the comprehensibility check encounters a surface in a passage, the
matching cache entry might exist under a different inflection, so a
strict surface-equality check would underreport "known" words.

This module lemmatizes Anki surfaces via the existing batch AI prompt and
persists the mapping. The lemma values are union'd into the in-memory
word cache so a lookup by either the surface OR its lemma hits. Only
*new* surfaces (not yet in the persisted index) are sent to the AI on
each refresh — the cost is paid once per deck.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx

from . import ai, ai_circuit
from .gateway import AICancelled
from .session import add_lemmas_to_db_cache, load_lemma_cache

log = logging.getLogger(__name__)

# Cap on surfaces per AI call. Mirrors MAX_LEMMA_BATCH_FORMS in
# shared/types.ts.
_LEMMATIZE_CHUNK = 150

# Persisted surface→lemma per deck, loaded once at import.
_index: dict[str, dict[str, str]] = load_lemma_cache()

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


def _in_backoff(deck: str) -> bool:
    failed = _failed_at.get(deck)
    return failed is not None and time.monotonic() - failed < FAILURE_BACKOFF_S


def pending_calls(deck: str) -> int:
    """AI calls the deck's skipped index build is waiting to make (0 = none)."""
    return _pending.get(deck, 0)


def planned_calls(deck: str, surfaces: set[str]) -> int:
    """AI calls indexing ``surfaces`` would take now. Pure: no AI, no I/O."""
    existing = _index.get(deck, {})
    new = sum(1 for s in surfaces if s not in existing)
    return math.ceil(new / _LEMMATIZE_CHUNK)


def lemma_values(deck: str) -> set[str]:
    """Lower-cased set of all lemma values currently indexed for the deck.

    Caller is expected to union this into their word-cache set so
    comprehensibility hits regardless of whether the lookup is for a
    surface or a lemma form.
    """
    return {lemma.lower() for lemma in _index.get(deck, {}).values()}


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
    """Lemmatize surfaces not already in the persisted index.

    A build of more than ``ai_circuit.CONFIRM_ABOVE_CALLS`` calls is NOT started unless
    ``confirmed``: the deck is marked degraded and the call count is left in
    :func:`pending_calls` for the caller to report. ``retry`` (an explicit user Retry)
    bypasses only the failure backoff, never that size gate. Otherwise the build runs
    under a declared work plan, refused up front if it does not fit.

    Persists new (surface, lemma) pairs and updates the in-memory index.
    Returns the newly-added mapping. If indexing fails (partially or
    fully) the deck is marked degraded so callers can surface that fact
    to the user.
    """
    existing = _index.setdefault(deck, {})
    new = sorted(s for s in surfaces if s not in existing)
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
            new_lemmas, partial = _lemmatize_in_chunks(new, language, cancel, plan)
    except AICancelled:
        raise
    except (httpx.HTTPError, RuntimeError, ValueError, OSError) as e:
        log.warning("Lemma indexing failed for %s: %s", deck, e)
        _failed_at[deck] = time.monotonic()
        _degraded.add(deck)
        return {}

    if new_lemmas:
        # Persist before mutating in-memory: a process death between the
        # two should leave the on-disk state authoritative.
        add_lemmas_to_db_cache(deck, new_lemmas)
        existing.update(new_lemmas)

    if partial:
        _failed_at[deck] = time.monotonic()
        _degraded.add(deck)
    else:
        _failed_at.pop(deck, None)
        _degraded.discard(deck)
    return new_lemmas


def _lemmatize_in_chunks(
    surfaces: list[str],
    language: dict[str, Any] | None,
    cancel: threading.Event | None = None,
    plan: ai_circuit.Plan | None = None,
) -> tuple[dict[str, str], bool]:
    """Run ``ai.lemmatize_batch`` over chunks, returning (mapping, partial)."""
    result: dict[str, str] = {}
    chunks = [
        [{"surface": s, "sentence": ""} for s in surfaces[i : i + _LEMMATIZE_CHUNK]]
        for i in range(0, len(surfaces), _LEMMATIZE_CHUNK)
    ]
    if not chunks:
        return result, False
    partial = False
    max_workers = min(ai_circuit.BULK_WORKERS, len(chunks))
    fn: Callable[..., Any] = ai.lemmatize_batch
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = [pool.submit(fn, chunk, language, cancel, plan) for chunk in chunks]
        for f in futures:
            try:
                chunk_map, _ = f.result()
                result.update(chunk_map)
            except AICancelled:
                raise
            except (httpx.HTTPError, RuntimeError, ValueError) as e:
                log.warning("Lemma chunk failed: %s", e)
                partial = True
    return result, partial
