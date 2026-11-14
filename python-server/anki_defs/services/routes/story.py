"""Graded-reader routes: generate a story from the deck's known words, and the story library.

Cost safety: ``POST /api/reader/story`` makes ONE paid call (plus at most one JSON heal)
per request, and only after validation and the free known-words read both passed. Nothing
here loops or retries; the client's "Try again" is a new, user-tapped request.
"""

from __future__ import annotations

import logging
import queue
import re
import sqlite3
import threading
import uuid
from collections.abc import Iterator
from typing import Any

import httpx
from bottle import request, response

from .. import ai, graded_story, known_check, language_resolver, lemma_index
from .. import session as session_service
from ..headwords import get_root_deck
from ..settings import get_settings
from ..settings_base import (
    STORY_LEVELS,
    STORY_PCT_MAX,
    STORY_PCT_MIN,
    clamp_story_pct,
    normalize_story_level,
)
from ._helpers import format_http_error, read_image_upload, sse_event, sse_stream
from ._limits import (
    MAX_DECK_NAME_CHARS,
    MAX_STORY_TARGET_WORD_CHARS,
    MAX_STORY_TARGET_WORDS,
    MAX_STORY_TOPIC_CHARS,
    too_large,
)
from ._protocol import AnkiBackend

log = logging.getLogger(__name__)


class _Request:
    def __init__(
        self,
        deck: str,
        length_words: int,
        target_known_pct: int,
        topic: str,
        target_words: list[str],
        level: str,
    ) -> None:
        self.deck = deck
        self.length_words = length_words
        self.target_known_pct = target_known_pct
        self.topic = topic
        self.target_words = target_words
        self.level = level


_PDF_HASH = re.compile(r"[0-9a-f]{64}")
_MAX_PDF_PAGE = 100_000


def _parse_pdf_page(pdf_hash: str, page: str) -> tuple[str, int] | str | None:
    """``(hash, page)`` for a PDF page, None when neither field is sent, else the 400 message."""
    if not pdf_hash and not page:
        return None
    if not _PDF_HASH.fullmatch(pdf_hash):
        return "pdfHash must be a SHA-256 hex digest"
    if not page.isdigit() or not 1 <= int(page) <= _MAX_PDF_PAGE:
        return "page must be a number from 1"
    return pdf_hash, int(page)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _parse_request(body: Any) -> _Request | str:
    """The validated request, or the 400 message. Makes no AI call and no Anki read."""
    if not isinstance(body, dict):
        return "request body must be a JSON object"
    deck = body.get("deck")
    if not isinstance(deck, str) or not deck.strip():
        return "deck is required"
    deck = deck.strip()
    if len(deck) > MAX_DECK_NAME_CHARS:
        return too_large("deck name", len(deck), MAX_DECK_NAME_CHARS)["error"]

    length_words = body.get("lengthWords")
    if not _is_int(length_words) or length_words not in graded_story.STORY_LENGTHS:
        allowed = ", ".join(str(n) for n in graded_story.STORY_LENGTHS)
        return f"lengthWords must be one of {allowed}"

    pct = body.get("targetKnownPct")
    if pct is None:
        pct = clamp_story_pct(get_settings().get("storyTargetKnownPct"))
    elif not _is_int(pct) or not STORY_PCT_MIN <= pct <= STORY_PCT_MAX:
        return f"targetKnownPct must be an integer from {STORY_PCT_MIN} to {STORY_PCT_MAX}"

    level = body.get("level")
    if level is None:
        level = normalize_story_level(get_settings().get("storyLevel"))
    elif not isinstance(level, str) or level not in STORY_LEVELS:
        return f"level must be one of {', '.join(STORY_LEVELS)}"

    topic = body.get("topic")
    if topic is None:
        topic = ""
    if not isinstance(topic, str):
        return "topic must be a string"
    topic = topic.strip()
    if len(topic) > MAX_STORY_TOPIC_CHARS:
        return too_large("topic", len(topic), MAX_STORY_TOPIC_CHARS)["error"]

    raw_words = body.get("targetWords")
    if raw_words is None:
        raw_words = []
    if not isinstance(raw_words, list) or not all(isinstance(w, str) for w in raw_words):
        return "targetWords must be a list of strings"
    target_words = [w.strip() for w in raw_words if w.strip()]
    if len(target_words) > MAX_STORY_TARGET_WORDS:
        return f"too many target words (got {len(target_words)}, max {MAX_STORY_TARGET_WORDS})"
    longest = max((len(w) for w in target_words), default=0)
    if longest > MAX_STORY_TARGET_WORD_CHARS:
        return too_large("a target word", longest, MAX_STORY_TARGET_WORD_CHARS)["error"]

    return _Request(deck, length_words, pct, topic, target_words, level)


def _error_stream(status: int, message: str) -> Iterator[str]:
    response.status = status
    return iter([sse_event({"type": "error", "data": message})])


def register(app: Any, anki: AnkiBackend) -> None:
    @app.post("/api/reader/story")
    def create_story() -> Iterator[str]:
        """Generate and save a story from the deck's known words (SSE).

        Events: ``story`` (the saved Story), ``usage``, ``done``; or ``error`` / ``circuit_open``.
        Validation errors and a too-small deck are HTTP 400 with a single ``error`` event,
        before any AI call.
        """
        parsed = _parse_request(request.json)
        if isinstance(parsed, str):
            return _error_stream(400, parsed)
        rq = parsed
        # Known words come from the whole language deck (``Bangla``), wherever the user files
        # new cards (``Bangla::Immersion``) -- same scope as the word cache.
        source_deck = get_root_deck(rq.deck)

        try:
            known = anki.known_words(source_deck)
        except httpx.HTTPError as e:
            log.error("story: known words fetch failed: %s", e)
            return _error_stream(502, format_http_error(e))
        except (RuntimeError, ValueError) as e:
            log.error("story: known words fetch failed: %s", e)
            return _error_stream(500, str(e))
        studied = len(known.headwords) + len(known.forms)
        if studied < graded_story.MIN_KNOWN_WORDS:
            return _error_stream(
                400,
                f'"{source_deck}" has {studied} studied words; a story needs at least '
                f"{graded_story.MIN_KNOWN_WORDS}. Study more cards first.",
            )

        words = graded_story.prompt_words(known)
        language = language_resolver.get_language_for_deck(source_deck)
        matcher = known_check.matcher_for(known_check.studied_set(known, language), language)

        def worker(q: queue.Queue[str | None], cancel: threading.Event) -> None:
            try:
                if cancel.is_set():
                    return
                data, usage = ai.generate_graded_story(
                    words,
                    rq.length_words,
                    rq.target_known_pct,
                    rq.level,
                    rq.topic,
                    rq.target_words,
                    language,
                    cancel,
                )
                try:
                    content = graded_story.clean_story(data)
                except ValueError as e:
                    # The call was paid for (and recorded by the gateway): say so, then fail.
                    if usage:
                        q.put(sse_event({"type": "usage", "data": usage}))
                    q.put(sse_event({"type": "error", "data": str(e)}))
                    return
                # The model's newWords only supplies glosses; code decides which words are new.
                content["newWords"] = graded_story.code_new_words(
                    content["paragraphs"],
                    matcher,
                    lemma_index.language_code(language),
                    content["newWords"],
                )
                story: dict[str, Any] = {
                    "id": uuid.uuid4().hex,
                    "deck": source_deck,
                    **content,
                    "lengthWords": rq.length_words,
                    "targetKnownPct": rq.target_known_pct,
                    "level": rq.level,
                    "createdAt": session_service.now_ms(),
                }
                if rq.topic:
                    story["topic"] = rq.topic
                if rq.target_words:
                    story["targetWords"] = rq.target_words
                session_service.add_story(story)
                q.put(sse_event({"type": "story", "data": story}))
                if usage:
                    q.put(sse_event({"type": "usage", "data": usage}))
                q.put(sse_event({"type": "done", "data": None}))
            except httpx.HTTPError as e:
                log.error("story HTTP error: %s", e)
                q.put(sse_event({"type": "error", "data": format_http_error(e)}))
            except (RuntimeError, ValueError, OSError, sqlite3.Error) as e:
                log.error("story failed: %s", e, exc_info=True)
                q.put(sse_event({"type": "error", "data": str(e)}))

        return sse_stream(response, worker)

    @app.post("/api/reader/transcribe")
    def transcribe() -> dict[str, Any]:
        """Photo of a page -> plain text for the Reader (multipart ``image`` + ``deck``).

        Optional ``pdfHash`` (SHA-256 hex of the PDF) and ``page`` (1-based) name a PDF page:
        a page already saved for that hash and language returns its text with no AI call
        (``cached: true``); a miss makes the call and saves the text. Otherwise one paid
        vision call, made only after the upload passed validation (400 otherwise).
        ``AICircuitTripped`` and the capability error are left to the route plugin
        (429 / 400); nothing here retries.
        """
        deck = str(request.forms.get("deck", "")).strip()  # type: ignore[attr-defined]
        if len(deck) > MAX_DECK_NAME_CHARS:
            response.status = 400
            return too_large("deck name", len(deck), MAX_DECK_NAME_CHARS)
        pdf_page = _parse_pdf_page(
            str(request.forms.get("pdfHash", "")).strip().lower(),  # type: ignore[attr-defined]
            str(request.forms.get("page", "")).strip(),  # type: ignore[attr-defined]
        )
        if isinstance(pdf_page, str):
            response.status = 400
            return {"error": pdf_page}
        language = language_resolver.get_language_for_deck(
            deck or get_settings().get("defaultDeck", "")
        )
        lang_code = str(language.get("code", ""))
        if pdf_page is not None:
            try:
                saved = session_service.get_pdf_page(pdf_page[0], pdf_page[1], lang_code)
            except sqlite3.Error as e:
                log.error("Error reading saved PDF page: %s", e)
                response.status = 500
                return {"error": "Failed to read the saved page"}
            if saved is not None:
                return {"text": saved, "cached": True}
        image = read_image_upload()
        if isinstance(image, dict):
            return image
        image_base64, mime_type = image
        try:
            result = ai.transcribe_reader_page(image_base64, mime_type, language)
        except httpx.HTTPStatusError as e:
            log.error("reader transcribe HTTP error: %s", e)
            response.status = e.response.status_code
            return {"error": format_http_error(e)}
        except (httpx.HTTPError, ValueError, OSError) as e:
            log.error("reader transcribe failed: %s", e, exc_info=True)
            response.status = 500
            return {"error": f"Failed to transcribe image: {e}"}
        if pdf_page is not None and result["text"]:
            try:
                session_service.save_pdf_page(pdf_page[0], pdf_page[1], lang_code, result["text"])
            except sqlite3.Error as e:
                # The text was paid for: return it even though it could not be kept.
                log.error("Error saving PDF page: %s", e)
        return {"text": result["text"], "usage": result["usage"]}

    @app.get("/api/reader/pdf-pages")
    def list_pdf_pages() -> dict[str, Any]:
        """Saved transcriptions of one PDF (``hash``) in the language of ``deck``."""
        pdf_hash = str(request.query.get("hash", "")).strip().lower()  # type: ignore[attr-defined]
        deck = str(request.query.get("deck", "")).strip()  # type: ignore[attr-defined]
        if not _PDF_HASH.fullmatch(pdf_hash) or len(deck) > MAX_DECK_NAME_CHARS:
            response.status = 400
            return {"error": "hash must be a SHA-256 hex digest"}
        language = language_resolver.get_language_for_deck(
            deck or get_settings().get("defaultDeck", "")
        )
        try:
            code = str(language.get("code", ""))
            return {"pages": session_service.list_pdf_pages(pdf_hash, code)}
        except sqlite3.Error as e:
            log.error("Error listing PDF pages: %s", e)
            response.status = 500
            return {"error": "Failed to list saved pages"}

    @app.get("/api/reader/stories")
    def list_stories() -> dict[str, Any]:
        """Saved stories as summaries, newest first."""
        try:
            return {"stories": session_service.list_stories()}
        except sqlite3.Error as e:
            log.error("Error listing stories: %s", e)
            response.status = 500
            return {"error": "Failed to list stories"}

    @app.get("/api/reader/stories/<story_id>")
    def get_story(story_id: str) -> dict[str, Any]:
        """One saved story (404 when missing)."""
        try:
            story = session_service.get_story(story_id)
        except sqlite3.Error as e:
            log.error("Error reading story: %s", e)
            response.status = 500
            return {"error": "Failed to read story"}
        if story is None:
            response.status = 404
            return {"error": "Story not found"}
        return {"story": story}

    @app.delete("/api/reader/stories/<story_id>")
    def delete_story(story_id: str) -> dict[str, Any]:
        """Delete a saved story (404 when missing)."""
        try:
            removed = session_service.delete_story(story_id)
        except sqlite3.Error as e:
            log.error("Error deleting story: %s", e)
            response.status = 500
            return {"error": "Failed to delete story"}
        if not removed:
            response.status = 404
            return {"error": "Story not found"}
        return {"success": True}
