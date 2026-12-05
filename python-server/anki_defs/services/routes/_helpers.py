"""Shared helpers for route modules — SSE, cost computation, error formatting."""

from __future__ import annotations

import json
import logging
import queue
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, Any

import httpx
from bottle import request, response

from .. import ai_circuit, card_extraction, shared_files, text_files

# Re-export utilities from services/_utils.py so existing route imports
# (`from ._helpers import format_http_error`) keep working. The redundant
# `as X` form is required for Pyright/PEP 484 to treat these as
# re-exports rather than private imports.
from .._utils import format_http_error as format_http_error
from .._utils import parse_json_with_healing as parse_json_with_healing
from ..ai_circuit import AICircuitTripped
from ..gateway import AICancelled
from ..http_errors import ClientError
from ..limits import CHAT, STREAM
from ..models import ModelCapabilityError
from ._limits import MAX_PHOTO_BYTES, too_large

if TYPE_CHECKING:
    from ._protocol import AnkiBackend

log = logging.getLogger(__name__)

# A streaming response holds its HTTP connection open until the worker
# finishes. Cap the total lifetime so a bug elsewhere can't park a
# connection forever. Generous: even 30 sentences × 2s of AI = under 5
# minutes.
STREAM_MAX_SECONDS: float = STREAM["maxSeconds"]
# How long _generate waits on the queue before writing a heartbeat comment. A
# threaded WSGI server only notices a closed client socket on a write, so a long
# silent AI call would otherwise keep spending until its first event; the periodic
# write makes the disconnect raise GeneratorExit promptly (which sets ``cancel``).
STREAM_HEARTBEAT_SECONDS: float = STREAM["heartbeatSeconds"]
SSE_HEARTBEAT = ": ping\n\n"  # SSE comment line; clients ignore it


def read_upload(
    upload: Any, limit: int, what: str, sniff: Callable[[bytes], str | None], bad: str
) -> tuple[bytes, str]:
    """An uploaded file's bytes and its media type, sniffed from the bytes (never the
    client's Content-Type). A missing, oversize or unrecognized file raises ``ClientError``
    (400) before anything is stored or any AI call is made."""
    if not upload:
        raise ClientError(400, f"{what} file is required")
    data = upload.file.read(limit + 1)
    if len(data) > limit:
        raise ClientError(400, too_large(what, len(data), limit, "bytes")["error"])
    mime = sniff(data)
    if mime is None:
        raise ClientError(400, bad)
    return data, mime


def read_photos(field: str = "image", max_count: int = 1) -> list[tuple[bytes, str]]:
    """THE photo upload reader: every multipart file under ``field`` as ``(bytes, mime)``,
    in order. Each must be a JPEG, PNG or WebP of at most ``MAX_PHOTO_BYTES``; all are
    checked before the caller sees any, so a bad one refuses the whole request (400)."""
    uploads = request.files.getall(field)  # type: ignore[attr-defined]
    if not uploads:
        raise ClientError(400, f"{field} file is required")
    if len(uploads) > max_count:
        raise ClientError(400, too_large("photos", len(uploads), max_count, "photos")["error"])
    return [
        read_upload(
            u,
            MAX_PHOTO_BYTES,
            "photo",
            text_files.sniff_image,
            "each photo must be a JPEG, PNG or WebP image",
        )
        for u in uploads
    ]


def require_confirmation(body: dict[str, Any], estimated_calls: int) -> dict[str, Any] | None:
    """Server-side half of estimate-and-confirm for a bulk paid job.

    Returns None when the job may start. Above ``CONFIRM_ABOVE_CALLS`` the request
    must carry ``confirmedCalls`` >= this server's own estimate for the same input;
    otherwise sets HTTP 409 and returns ``{error, estimatedCalls}``. Makes no AI call.
    """
    if estimated_calls <= ai_circuit.CONFIRM_ABOVE_CALLS:
        return None
    confirmed = body.get("confirmedCalls")
    if (
        isinstance(confirmed, int)
        and not isinstance(confirmed, bool)
        and confirmed >= estimated_calls
    ):
        return None
    response.status = 409
    return {
        "error": (
            f"This job will make about {estimated_calls} AI calls and needs "
            "confirmation before it starts."
        ),
        "estimatedCalls": estimated_calls,
    }


def sse_event(event: dict[str, Any]) -> str:
    return f"data: {json.dumps(event)}\n\n"


def sse_refusal(response_obj: Any, status: int, message: str) -> Iterator[str]:
    """An SSE route's answer to a request it refuses before any work: [status] and one
    ``error`` event, served as an event stream like the route's other answers."""
    response_obj.status = status
    response_obj.content_type = "text/event-stream"
    return iter([sse_event({"type": "error", "data": message})])


def strip_article(word: str, language: dict[str, Any]) -> str | None:
    """Strip a leading article/particle, return stripped form or None."""
    particles_str = language.get("sentenceAnalysis", {}).get("skipParticles", "")
    if not particles_str:
        return None
    particles = [p.strip().lower() for p in particles_str.split(",")][:20]
    lower = word.lower()
    for p in particles:
        prefix = p + " "
        if lower.startswith(prefix) and len(word) > len(prefix):
            return word[len(prefix) :]
    return None


def check_words_parallel(
    anki: AnkiBackend,
    words: list[str],
    target_deck: str,
) -> dict[str, Any | None]:
    """Search Anki for multiple words concurrently."""
    results: dict[str, Any | None] = {}

    def _check(word: str) -> None:
        try:
            results[word] = anki.search_word(word, target_deck)
        except (RuntimeError, ValueError, httpx.HTTPError) as e:
            log.error("Anki search failed for %s: %s", word, e)
            results[word] = None

    with ThreadPoolExecutor(max_workers=CHAT["maxParallelLookups"]) as pool:
        list(pool.map(shared_files.bind(_check), words))
    return results


def parse_cards_with_healing(
    raw: str,
    usage_cb: Callable[[dict[str, Any]], None] | None = None,
    *,
    cancel: threading.Event | None = None,
    plan: ai_circuit.Plan | None = None,
) -> list[dict[str, Any]]:
    """Parse AI JSON into validated card dicts, healing once on failure."""
    parsed = parse_json_with_healing(raw, usage_cb, cancel=cancel, plan=plan)
    return card_extraction.validate_card_responses(parsed)


def sse_stream(
    response_obj: Any,
    worker_fn: Callable[[queue.Queue[str | None], threading.Event], None],
) -> Iterator[str]:
    """Run ``worker_fn`` in a daemon thread, streaming SSE events via a queue.

    The worker receives a ``threading.Event`` that becomes set when the
    client disconnects (the bottle generator's ``GeneratorExit`` triggers
    the cleanup). Workers should check ``cancel.is_set()`` before doing
    expensive work (e.g. before calling the AI) so that a disconnected
    request doesn't keep burning paid API time.

    Plain (non-SSE) routes get no such event: a threaded WSGI handler cannot
    observe a client disconnect, and ``gateway.call`` checks ``cancel`` only
    before a call starts. So they pass none; they are bounded instead by
    making at most one call plus one JSON heal retry (``parse_json_with_healing``),
    with the breaker metering both. Anything beyond that belongs in an SSE
    route with a ``work_plan``.
    """
    response_obj.content_type = "text/event-stream"
    response_obj.set_header("Cache-Control", "no-cache")

    q: queue.Queue[str | None] = queue.Queue()
    cancel = threading.Event()

    def _wrapper() -> None:
        try:
            worker_fn(q, cancel)
        except AICancelled:
            log.info("SSE worker stopped: client disconnected before a paid call")
        except AICircuitTripped as e:
            # The one place a stream reports a tripped breaker: an actionable
            # notice, never a generic error string.
            log.warning("SSE worker blocked by circuit breaker: %s", e)
            q.put(sse_event({"type": "circuit_open", "data": e.to_notice()}))
        except ModelCapabilityError as e:
            q.put(sse_event({"type": "error", "data": e.message}))
        finally:
            q.put(None)

    # The worker reads the request's prompt and language files, not ones reloaded meanwhile.
    worker_thread = threading.Thread(target=shared_files.bind(_wrapper), daemon=True)
    worker_thread.start()

    def _generate() -> Iterator[str]:
        # Bounded loop: poll the queue with a timeout so a worker that
        # dies without putting the None sentinel (or hangs in an external
        # call past our deadline) can't leave the generator blocked
        # forever. Each idle timeout writes a heartbeat comment (see
        # STREAM_HEARTBEAT_SECONDS). We also break if the overall lifetime is exceeded.
        deadline = time.monotonic() + STREAM_MAX_SECONDS
        try:
            while time.monotonic() < deadline:
                try:
                    item = q.get(timeout=STREAM_HEARTBEAT_SECONDS)
                except queue.Empty:
                    if not worker_thread.is_alive():
                        # Worker died without signalling; surface as
                        # error and exit.
                        log.warning("SSE worker exited without sentinel")
                        yield sse_event({"type": "error", "data": "stream worker died"})
                        return
                    yield SSE_HEARTBEAT
                    continue
                if item is None:
                    return
                yield item
            log.warning("SSE stream exceeded max lifetime; closing")
            yield sse_event({"type": "error", "data": "stream timeout"})
        finally:
            cancel.set()

    return _generate()
