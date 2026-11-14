"""Reader texts: the one saved thing behind pasted text, photos, PDFs and stories.

A Text has pages; a page's ``content`` is NULL until it has been read. One route family:

- ``GET/POST /api/reader/texts``, ``GET/PATCH/DELETE /api/reader/texts/<id>``,
  ``GET /api/reader/texts/<id>/file`` (the stored PDF);
- ``POST .../pages/<index>/transcribe``: one vision call for one unread page;
- ``POST .../transcribe-all``: a bulk SSE job for unread pages.

Cost safety: creating a pasted text or a PDF is free. A photo is ONE vision call made by the
create request; a page transcribe is ONE call, and none at all for a page already read.
``transcribe-all`` estimates first (``estimateOnly``), refuses an unconfirmed count above
``CONFIRM_ABOVE_CALLS``, declares an ``ai_circuit.work_plan`` for its calls, passes the
request's cancel event into every call, saves each page as it lands and never retries.
"""

from __future__ import annotations

import json
import logging
import queue
import re
import sqlite3
import threading
import uuid
from collections.abc import Iterator
from typing import Any

import httpx
from bottle import request, response, static_file

from .. import ai, ai_circuit, language_resolver, text_files
from .. import session as session_service
from ..headwords import get_root_deck
from ..settings import get_settings
from ._helpers import (
    format_http_error,
    read_image_upload,
    require_confirmation,
    sse_event,
    sse_stream,
)
from ._limits import (
    MAX_DECK_NAME_CHARS,
    MAX_PDF_FILE_BYTES,
    MAX_TEXT_PAGE_CHARS,
    MAX_TEXT_PAGES,
    MAX_TEXT_TITLE_CHARS,
    MAX_TRANSCRIBE_BATCH_PAGES,
    too_large,
)

log = logging.getLogger(__name__)

_AUTO_TITLE_CHARS = 40
_PAGE_FIELD = re.compile(r"page-(\d+)")
# Sources whose single page the user may edit in place.
_EDITABLE_SOURCES = ("paste", "photo")


def _auto_title(content: str) -> str:
    """The first line of the content, cut to a short title."""
    first = next((ln.strip() for ln in content.splitlines() if ln.strip()), "")
    if len(first) > _AUTO_TITLE_CHARS:
        return first[:_AUTO_TITLE_CHARS].rstrip() + "…"
    return first or "Untitled"


def _fail(status: int, message: str) -> dict[str, str]:
    response.status = status
    return {"error": message}


def _language_for_deck(deck: str) -> dict[str, Any]:
    return language_resolver.get_language_for_deck(deck or get_settings().get("defaultDeck", ""))


def _language_of(text: dict[str, Any]) -> dict[str, Any]:
    """The language definition of a Text (its code, else the default language)."""
    return language_resolver.get_language_by_code(text["language"]) or _language_for_deck("")


def _form(name: str) -> str:
    return str(request.forms.get(name, "")).strip()  # type: ignore[attr-defined]


def _parse_language(raw: Any) -> dict[str, Any] | dict[str, str]:
    """The language of the deck a create request names (the current deck; it is not stored),
    or the 400 body."""
    if not isinstance(raw, str) or not raw.strip():
        return _fail(400, "deck is required")
    deck = raw.strip()
    if len(deck) > MAX_DECK_NAME_CHARS:
        return _fail(400, too_large("deck name", len(deck), MAX_DECK_NAME_CHARS)["error"])
    return _language_for_deck(get_root_deck(deck))


def _parse_title(raw: Any, fallback: str) -> str | dict[str, str]:
    title = raw.strip() if isinstance(raw, str) else ""
    if len(title) > MAX_TEXT_TITLE_CHARS:
        return _fail(400, too_large("title", len(title), MAX_TEXT_TITLE_CHARS)["error"])
    return title or fallback


def _parse_content(raw: Any) -> str | dict[str, str]:
    if not isinstance(raw, str) or not raw.strip():
        return _fail(400, "content is required")
    if len(raw) > MAX_TEXT_PAGE_CHARS:
        return _fail(400, too_large("text", len(raw), MAX_TEXT_PAGE_CHARS)["error"])
    return raw


def _transcribe(
    image_base64: str, mime_type: str, language: dict[str, Any]
) -> dict[str, Any]:
    """ONE vision call for a route that makes a single call. The result, or the error body
    (status set). The breaker and capability errors are left to the route plugin (429/400)."""
    try:
        return ai.transcribe_reader_page(image_base64, mime_type, language)
    except httpx.HTTPStatusError as e:
        log.error("reader transcribe HTTP error: %s", e)
        return _fail(e.response.status_code, format_http_error(e))
    except (httpx.HTTPError, ValueError, OSError) as e:
        log.error("reader transcribe failed: %s", e, exc_info=True)
        return _fail(500, f"Failed to transcribe image: {e}")


def _new_text(
    language: str, title: str, source: str, **optional: Any
) -> dict[str, Any]:
    now = session_service.now_ms()
    return {
        "id": uuid.uuid4().hex,
        "language": language,
        "title": title,
        "source": source,
        "position": 0,
        "createdAt": now,
        "updatedAt": now,
        **optional,
    }


def _saved(text_id: str) -> dict[str, Any]:
    """The stored Text with its pages (just written, so it exists)."""
    text = session_service.get_text(text_id)
    if text is None:
        raise sqlite3.Error("text vanished after insert")
    return text


def register(app: Any) -> None:
    @app.get("/api/reader/texts")
    def list_texts() -> dict[str, Any]:
        """Every Text as a summary (no pages), most recently updated first."""
        try:
            return {"texts": session_service.list_texts()}
        except sqlite3.Error as e:
            log.error("Error listing texts: %s", e)
            return _fail(500, "Failed to list texts")

    @app.get("/api/reader/texts/<text_id>")
    def get_text(text_id: str) -> dict[str, Any]:
        """One Text with its pages (404 when missing)."""
        try:
            text = session_service.get_text(text_id)
        except sqlite3.Error as e:
            log.error("Error reading text: %s", e)
            return _fail(500, "Failed to read text")
        if text is None:
            return _fail(404, "Text not found")
        return {"text": text}

    @app.post("/api/reader/texts")
    def create_text() -> dict[str, Any]:
        """Create a Text.

        JSON ``{source: "paste", deck, content, title?}``: free. Multipart ``source=photo``
        (``deck``, ``image``): ONE vision call, then the Text is saved with that page. Multipart
        ``source=pdf`` (``deck``, ``file``, ``fileName``, ``pages`` = JSON list of each page's
        embedded text or null, ``textLayer``): free; a Text of the same file in the same language
        is returned instead of a duplicate.
        """
        try:
            if request.get_header("Content-Type", "").startswith("multipart/"):
                source = _form("source")
                if source == "photo":
                    return _create_photo()
                if source == "pdf":
                    return _create_pdf()
                return _fail(400, "source must be paste, photo or pdf")
            return _create_paste()
        except sqlite3.Error as e:
            log.error("Error creating text: %s", e)
            return _fail(500, "Failed to save the text")
        except OSError as e:
            log.error("Error storing the PDF: %s", e)
            return _fail(500, "Failed to store the PDF")

    def _create_paste() -> dict[str, Any]:
        body = request.json
        if not isinstance(body, dict) or body.get("source") != "paste":
            return _fail(400, "source must be paste, photo or pdf")
        language = _parse_language(body.get("deck"))
        if "error" in language:
            return language
        content = _parse_content(body.get("content"))
        if isinstance(content, dict):
            return content
        title = _parse_title(body.get("title"), _auto_title(content))
        if isinstance(title, dict):
            return title
        text = _new_text(str(language["code"]), title, "paste")
        session_service.add_text(text, [content])
        return {"text": _saved(text["id"])}

    def _create_photo() -> dict[str, Any]:
        language = _parse_language(_form("deck"))
        if "error" in language:
            return language
        image = read_image_upload()
        if isinstance(image, dict):
            return image
        result = _transcribe(image[0], image[1], language)
        if "error" in result:
            return result
        content = str(result["text"])
        if not content.strip():
            return _fail(422, "No text found")
        text = _new_text(str(language["code"]), _auto_title(content), "photo")
        try:
            session_service.add_text(text, [content])
        except sqlite3.Error as e:
            log.error("Error saving photo text: %s", e)
            return _fail(500, "Failed to save the text")
        return {"text": _saved(text["id"]), "usage": result["usage"]}

    def _create_pdf() -> dict[str, Any]:
        language = _parse_language(_form("deck"))
        if "error" in language:
            return language
        upload = request.files.get("file")  # type: ignore[attr-defined]
        if not upload:
            return _fail(400, "file is required")
        data = upload.file.read(MAX_PDF_FILE_BYTES + 1)
        if len(data) > MAX_PDF_FILE_BYTES:
            return _fail(400, too_large("PDF", len(data), MAX_PDF_FILE_BYTES, "bytes")["error"])
        if not data.startswith(b"%PDF"):
            return _fail(400, "file is not a PDF")
        pages = _parse_pdf_pages(_form("pages"))
        if isinstance(pages, dict):
            return pages
        file_name = _form("fileName")
        title = _parse_title(re.sub(r"\.pdf$", "", file_name, flags=re.IGNORECASE), "PDF")
        if isinstance(title, dict):
            return title
        digest = text_files.file_hash(data)
        pdf = {
            "fileName": file_name,
            "fileHash": digest,
            "textLayer": _form("textLayer") == "true",
            "hasFile": True,
        }
        text_files.save(digest, data)
        existing = session_service.find_pdf_text(digest, str(language["code"]))
        if existing is not None:
            if not existing["pdf"]["hasFile"]:
                session_service.adopt_pdf_text(
                    existing["id"], title=title, pdf=pdf, pages=pages
                )
            return {"text": _saved(existing["id"])}
        text = _new_text(str(language["code"]), title, "pdf", pdf=pdf)
        session_service.add_text(text, pages)
        return {"text": _saved(text["id"])}

    @app.patch("/api/reader/texts/<text_id>")
    def update_text(text_id: str) -> dict[str, Any]:
        """Change ``title``, ``position`` (the page shown) and, for a pasted or photographed
        text, its ``content``. Returns the Text with pages."""
        body = request.json
        if not isinstance(body, dict):
            return _fail(400, "request body must be a JSON object")
        title = body.get("title")
        if title is not None:
            title = _parse_title(title, "")
            if isinstance(title, dict):
                return title
            if not title:
                return _fail(400, "title must not be empty")
        position = body.get("position")
        if position is not None and (
            not isinstance(position, int) or isinstance(position, bool) or position < 0
        ):
            return _fail(400, "position must be a page number from 0")
        content = body.get("content")
        if content is not None:
            content = _parse_content(content)
            if isinstance(content, dict):
                return content
        try:
            current = session_service.get_text(text_id)
            if current is None:
                return _fail(404, "Text not found")
            if content is not None:
                if current["source"] not in _EDITABLE_SOURCES:
                    return _fail(400, "Only pasted or photographed text can be edited")
                old = current["pages"][0]["content"] or ""
                # A title derived from the old text follows the edit; a chosen one stays.
                if title is None and current["title"] == _auto_title(old):
                    title = _auto_title(content)
                session_service.set_page_content(text_id, 0, content)
            updated = session_service.update_text(text_id, title=title, position=position)
        except sqlite3.Error as e:
            log.error("Error updating text: %s", e)
            return _fail(500, "Failed to update the text")
        return {"text": updated}

    @app.delete("/api/reader/texts/<text_id>")
    def delete_text(text_id: str) -> dict[str, Any]:
        """Delete a Text, its pages and its PDF file (404 when missing)."""
        try:
            removed = session_service.delete_text(text_id)
        except sqlite3.Error as e:
            log.error("Error deleting text: %s", e)
            return _fail(500, "Failed to delete the text")
        if removed is None:
            return _fail(404, "Text not found")
        pdf = removed.get("pdf")
        if pdf and pdf.get("hasFile"):
            try:
                text_files.remove(pdf["fileHash"])
            except OSError as e:
                log.error("Could not remove the PDF file of a deleted text: %s", e)
        return {"success": True}

    @app.get("/api/reader/texts/<text_id>/file")
    def get_file(text_id: str) -> Any:
        """The PDF kept for a Text (404 when it has none)."""
        try:
            text = session_service.get_text(text_id)
        except sqlite3.Error as e:
            log.error("Error reading text: %s", e)
            return _fail(500, "Failed to read text")
        pdf = (text or {}).get("pdf")
        if not pdf or not pdf.get("hasFile"):
            return _fail(404, "No file")
        path = text_files.path_for(pdf["fileHash"])
        if not path.is_file():
            return _fail(404, "No file")
        return static_file(path.name, root=str(path.parent), mimetype="application/pdf")

    @app.post("/api/reader/texts/<text_id>/pages/<index:int>/transcribe")
    def transcribe_page(text_id: str, index: int) -> dict[str, Any]:
        """Read one page from its image (multipart ``image``): ONE vision call, saved.

        A page that already has content returns it with no call (``cached: true``). A missing
        or oversize image is a 400 before any call; nothing here retries.
        """
        try:
            text = session_service.get_text(text_id)
            if text is None:
                return _fail(404, "Text not found")
            exists, content = session_service.get_page(text_id, index)
        except sqlite3.Error as e:
            log.error("Error reading page: %s", e)
            return _fail(500, "Failed to read the page")
        if not exists:
            return _fail(404, "Page not found")
        if content is not None:
            return {"text": content, "cached": True}
        image = read_image_upload()
        if isinstance(image, dict):
            return image
        result = _transcribe(image[0], image[1], _language_of(text))
        if "error" in result:
            return result
        if result["text"]:
            try:
                session_service.set_page_content(text_id, index, result["text"])
            except sqlite3.Error as e:
                # The text was paid for: return it even though it could not be kept.
                log.error("Error saving page: %s", e)
        return {"text": result["text"], "usage": result["usage"]}

    @app.post("/api/reader/texts/<text_id>/transcribe-all")
    def transcribe_all(text_id: str) -> Iterator[str] | dict[str, Any]:
        """Read unread pages from their images (SSE), one vision call each.

        Multipart form: ``page-<index>`` image files (at most ``MAX_TRANSCRIBE_BATCH_PAGES``;
        the client sends a long text in batches), ``confirmedCalls`` and ``estimateOnly``.
        ``estimateOnly=true`` returns ``{plannedCalls}`` (the Text's unread pages, or the
        sent images that are unread) and makes no call. Above ``CONFIRM_ABOVE_CALLS`` the
        request must carry ``confirmedCalls`` >= its own count, else 409. Pages that already
        have content are skipped without a call. Events: ``page_read`` per page, ``usage``,
        ``done``; ``error`` stops the job (pages already read stay saved); ``circuit_open``.
        """
        try:
            text = session_service.get_text(text_id)
            unread = set(session_service.null_page_indexes(text_id)) if text else set()
        except sqlite3.Error as e:
            log.error("Error reading text: %s", e)
            return _fail(500, "Failed to read the text")
        if text is None:
            return _fail(404, "Text not found")

        names = [n for n in request.files.keys() if _PAGE_FIELD.fullmatch(n)]  # type: ignore[attr-defined]
        if _form("estimateOnly") == "true":
            return {"plannedCalls": len(unread) if not names else _count_unread(names, unread)}
        if len(names) > MAX_TRANSCRIBE_BATCH_PAGES:
            return _fail(
                400, f"too many pages (got {len(names)}, max {MAX_TRANSCRIBE_BATCH_PAGES})"
            )
        todo: list[tuple[int, str, str]] = []
        for name in sorted(names, key=lambda n: int(n.split("-")[1])):
            index = int(name.split("-")[1])
            if index not in unread:
                continue
            image = read_image_upload(name)
            if isinstance(image, dict):
                return image
            todo.append((index, image[0], image[1]))
        planned = len(todo)
        confirmed = _form("confirmedCalls")
        refusal = require_confirmation(
            {"confirmedCalls": int(confirmed)} if confirmed.isdigit() else {}, planned
        )
        if refusal:
            return refusal
        language = _language_of(text)

        def worker(q: queue.Queue[str | None], cancel: threading.Event) -> None:
            try:
                if planned:
                    # Declared up front: admitted whole or refused before any call.
                    with ai_circuit.work_plan(planned, "Reading pages") as plan:
                        for index, image_base64, mime_type in todo:
                            if cancel.is_set():
                                return
                            result = ai.transcribe_reader_page(
                                image_base64, mime_type, language, cancel, plan
                            )
                            if result["usage"]:
                                q.put(sse_event({"type": "usage", "data": result["usage"]}))
                            content = result["text"] or None
                            if content:
                                session_service.set_page_content(text_id, index, content)
                            q.put(
                                sse_event(
                                    {
                                        "type": "page_read",
                                        "data": {"index": index, "content": content},
                                    }
                                )
                            )
                q.put(sse_event({"type": "done", "data": None}))
            except httpx.HTTPError as e:
                log.error("transcribe-all HTTP error: %s", e)
                q.put(sse_event({"type": "error", "data": format_http_error(e)}))
            except (ValueError, OSError, sqlite3.Error) as e:
                log.error("transcribe-all failed: %s", e, exc_info=True)
                q.put(sse_event({"type": "error", "data": str(e)}))

        return sse_stream(response, worker)


def _count_unread(field_names: list[str], unread: set[int]) -> int:
    return sum(1 for n in field_names if int(n.split("-")[1]) in unread)


def _parse_pdf_pages(raw: str) -> list[str | None] | dict[str, str]:
    """A PDF's ``pages`` form field: a JSON list of each page's embedded text (null or blank
    for none), or the 400 body."""
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return _fail(400, "pages must be a JSON list")
    if not isinstance(parsed, list) or not parsed:
        return _fail(400, "pages must be a non-empty JSON list")
    if len(parsed) > MAX_TEXT_PAGES:
        return _fail(400, too_large("PDF", len(parsed), MAX_TEXT_PAGES, "pages")["error"])
    pages: list[str | None] = []
    for item in parsed:
        if item is not None and not isinstance(item, str):
            return _fail(400, "each page must be text or null")
        if isinstance(item, str) and len(item) > MAX_TEXT_PAGE_CHARS:
            return _fail(400, too_large("a page", len(item), MAX_TEXT_PAGE_CHARS)["error"])
        pages.append(item if isinstance(item, str) and item.strip() else None)
    return pages
