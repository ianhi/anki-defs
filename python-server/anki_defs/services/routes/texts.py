"""Reader Texts: the one saved thing behind pasted text, photos, PDFs and stories.

Storage is :mod:`texts_store`; what each kind allows is ``texts_store.KIND_RULES``. Four
resources, each change answering with only what it changed:

- ``/api/reader/texts`` (list, create) and ``/<id>`` (get the whole Text, rename, remember
  the page shown, delete), ``/<id>/file`` (a PDF's file);
- ``/<id>/pages`` (add), ``/<id>/pages/<pageId>`` (edit and/or move, delete),
  ``/<id>/pages/<pageId>/image`` (the page photo; replace it);
- ``/<id>/marks`` (a word looked up or added);
- ``/<id>/recordings`` (add) and ``/<id>/recordings/<recId>`` (play, relabel and relink,
  delete).

Cost safety: everything above is free. Photos are stored as unread pages; the ONE paid route
is ``POST /<id>/read``, which reads unread pages from their stored images: one vision call
per page, ``estimateOnly`` first, a confirmed count above ``CONFIRM_ABOVE_CALLS``, one
``ai_circuit.work_plan`` for the job, the request's cancel event passed into every call,
each page saved as it lands, never retried.
"""

from __future__ import annotations

import base64
import functools
import json
import logging
import queue
import re
import sqlite3
import threading
from collections.abc import Iterator
from typing import Any

import httpx
from bottle import request, response, static_file

from .. import ai, ai_circuit, language_resolver, text_files, texts_store
from ._helpers import format_http_error, require_confirmation, sse_event, sse_stream
from ._limits import (
    MAX_LANGUAGE_CODE_CHARS,
    MAX_MARK_SURFACE_CHARS,
    MAX_PAGE_IMAGE_BYTES,
    MAX_PAGES_PER_ADD,
    MAX_PDF_FILE_BYTES,
    MAX_READ_JOB_PAGES,
    MAX_RECORDING_BYTES,
    MAX_RECORDING_LABEL_CHARS,
    MAX_TEXT_PAGE_CHARS,
    MAX_TEXT_PAGES,
    MAX_TEXT_TITLE_CHARS,
    too_large,
)

log = logging.getLogger(__name__)

UNSET = texts_store.UNSET
_UPLOAD_KINDS = ("self", "native", "upload")  # "tts" recordings come from the speak job
_DEFAULT_LABELS = {"self": "Me", "native": "Native speaker", "upload": "Audio file"}


class _Refused(Exception):
    """A 4xx answer decided while parsing; :func:`_guard` turns it into the JSON body."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def _fail(status: int, message: str) -> dict[str, str]:
    response.status = status
    return {"error": message}


def _guard(fn: Any) -> Any:
    """Turn ``_Refused`` into its status and ``sqlite3.Error`` / ``OSError`` into a 500."""

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return fn(*args, **kwargs)
        except _Refused as e:
            return _fail(e.status, e.message)
        except texts_store.UnknownPage as e:
            return _fail(400, f"not a page of this text: {e.args[0]}")
        except sqlite3.Error as e:
            log.error("Text storage error in %s: %s", fn.__name__, e, exc_info=True)
            return _fail(500, "Failed to save or read the text")
        except OSError as e:
            log.error("Text file error in %s: %s", fn.__name__, e, exc_info=True)
            return _fail(500, "Failed to store or read a file")

    return wrapper


# --- Parsing --------------------------------------------------------------------------


def _json_body() -> dict[str, Any]:
    body = request.json
    if not isinstance(body, dict):
        raise _Refused(400, "request body must be a JSON object")
    return body


def _form(name: str) -> str:
    return str(request.forms.get(name, "")).strip()  # type: ignore[attr-defined]


def _is_multipart() -> bool:
    return request.get_header("Content-Type", "").startswith("multipart/")


def _language(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, str) or not raw.strip():
        raise _Refused(400, "language is required")
    code = raw.strip()
    if len(code) > MAX_LANGUAGE_CODE_CHARS:
        raise _Refused(400, too_large("language", len(code), MAX_LANGUAGE_CODE_CHARS)["error"])
    language = language_resolver.get_language_by_code(code)
    if language is None:
        raise _Refused(400, f"unknown language: {code}")
    return language


def _title(raw: Any) -> str:
    """A title the user typed ('' when none)."""
    title = raw.strip() if isinstance(raw, str) else ""
    if len(title) > MAX_TEXT_TITLE_CHARS:
        raise _Refused(400, too_large("title", len(title), MAX_TEXT_TITLE_CHARS)["error"])
    return title


def _content(raw: Any) -> str:
    if not isinstance(raw, str) or not raw.strip():
        raise _Refused(400, "content must be non-empty text")
    if len(raw) > MAX_TEXT_PAGE_CHARS:
        raise _Refused(400, too_large("text", len(raw), MAX_TEXT_PAGE_CHARS)["error"])
    return raw


def _contents(raw: Any) -> list[str]:
    if not isinstance(raw, list) or not raw:
        raise _Refused(400, "contents must be a non-empty list of page texts")
    if len(raw) > MAX_PAGES_PER_ADD:
        raise _Refused(400, too_large("pages", len(raw), MAX_PAGES_PER_ADD, "pages")["error"])
    return [_content(c) for c in raw]


def _after(present: bool, raw: Any) -> Any:
    """``after`` of a page placement: UNSET when absent (last), None for first, else an id."""
    if not present:
        return UNSET
    if raw is None or raw == "":
        return None
    if not isinstance(raw, str):
        raise _Refused(400, "after must be a page id or null")
    return raw


def _images(field: str = "image") -> list[tuple[str, str]]:
    """Save every uploaded image under ``field`` (free); ``(hash, mime)`` in upload order.
    Each is checked (size, a real JPEG/PNG/WebP) before anything is saved."""
    uploads = request.files.getall(field)  # type: ignore[attr-defined]
    if not uploads:
        raise _Refused(400, f"{field} file is required")
    if len(uploads) > MAX_PAGES_PER_ADD:
        raise _Refused(
            400, too_large("photos", len(uploads), MAX_PAGES_PER_ADD, "photos")["error"]
        )
    checked: list[tuple[bytes, str]] = []
    for upload in uploads:
        data = upload.file.read(MAX_PAGE_IMAGE_BYTES + 1)
        if len(data) > MAX_PAGE_IMAGE_BYTES:
            raise _Refused(
                400, too_large("photo", len(data), MAX_PAGE_IMAGE_BYTES, "bytes")["error"]
            )
        mime = text_files.sniff_image(data)
        if mime is None:
            raise _Refused(400, "each photo must be a JPEG, PNG or WebP image")
        checked.append((data, mime))
    return [(text_files.save(data, mime), mime) for data, mime in checked]


def _text_or_404(text_id: str) -> dict[str, Any]:
    head = texts_store.get_head(text_id)
    if head is None:
        raise _Refused(404, "Text not found")
    return head


def _require(head: dict[str, Any], rule: str, what: str) -> None:
    if not texts_store.KIND_RULES[head["kind"]][rule]:
        raise _Refused(400, f"{what} is not possible for a {head['kind']} text")


def _room_for(text_id: str, adding: int) -> None:
    total = texts_store.page_count(text_id) + adding
    if total > MAX_TEXT_PAGES:
        raise _Refused(400, too_large("text", total, MAX_TEXT_PAGES, "pages")["error"])


def _language_of(text: dict[str, Any]) -> dict[str, Any]:
    """The language definition of a Text (its code, else the default language)."""
    return language_resolver.get_language_by_code(text["language"]) or (
        language_resolver.get_default_language()
    )


def _segments(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list) or len(raw) > MAX_TEXT_PAGES:
        raise _Refused(400, "segments must be a list of {pageId, startMs}")
    out: list[dict[str, Any]] = []
    for seg in raw:
        if not isinstance(seg, dict) or not isinstance(seg.get("pageId"), str):
            raise _Refused(400, "each segment needs a pageId")
        start = seg.get("startMs")
        if start is not None and (not isinstance(start, int) or isinstance(start, bool)
                                  or start < 0):
            raise _Refused(400, "startMs must be a non-negative integer or null")
        out.append({"pageId": seg["pageId"], "startMs": start})
    if len({s["pageId"] for s in out}) != len(out):
        raise _Refused(400, "a page appears twice in segments")
    return out


def _label(raw: Any, fallback: str) -> str:
    label = raw.strip() if isinstance(raw, str) else ""
    if len(label) > MAX_RECORDING_LABEL_CHARS:
        raise _Refused(
            400, too_large("label", len(label), MAX_RECORDING_LABEL_CHARS)["error"]
        )
    return label or fallback


def _serve(file: tuple[str, str] | None, missing: str) -> Any:
    if file is None:
        return _fail(404, missing)
    try:
        path = text_files.path_for(*file)
    except ValueError:
        return _fail(404, missing)
    if not path.is_file():
        return _fail(404, missing)
    return static_file(path.name, root=str(path.parent), mimetype=file[1])


def register(app: Any) -> None:
    # --- Texts ----------------------------------------------------------------------

    @app.get("/api/reader/texts")
    @_guard
    def list_texts() -> dict[str, Any]:
        """Every Text as a library row, most recently updated first."""
        return {"texts": texts_store.list_texts()}

    @app.post("/api/reader/texts")
    @_guard
    def create_text() -> dict[str, Any]:
        """Create a Text (free). Returns ``{text}``, the whole Text.

        - JSON ``{kind: "notes", language, content, title?}``: one pasted page.
        - Multipart ``kind=notes``, ``language``, ``title?``, one or more ``image``: one
          unread photo page per image, in order (read them with ``POST .../read``).
        - Multipart ``kind=pdf``, ``language``, ``file``, ``fileName``, ``pages`` (JSON list
          of each page's embedded text or null), ``textLayer``: a Text of the same file in
          the same language is returned instead of a duplicate.
        """
        if not _is_multipart():
            body = _json_body()
            if body.get("kind") != "notes":
                raise _Refused(400, "kind must be notes (JSON) or notes/pdf (multipart)")
            language = _language(body.get("language"))
            content = _content(body.get("content"))
            title = _title(body.get("title"))
            text = texts_store.create_text(
                {"language": language["code"], "title": title or texts_store.UNTITLED,
                 "titleAuto": not title, "kind": "notes"},
                [texts_store.new_page(content, "paste")],
            )
            return {"text": text}
        kind = _form("kind")
        if kind == "pdf":
            return {"text": _create_pdf()}
        if kind != "notes":
            raise _Refused(400, "kind must be notes or pdf")
        language = _language(_form("language"))
        title = _title(_form("title"))
        images = _images()
        text = texts_store.create_text(
            {"language": language["code"], "title": title or texts_store.UNTITLED,
             "titleAuto": not title, "kind": "notes"},
            [texts_store.new_page(None, "photo", image) for image in images],
        )
        return {"text": text}

    def _create_pdf() -> dict[str, Any]:
        language = _language(_form("language"))
        upload = request.files.get("file")  # type: ignore[attr-defined]
        if not upload:
            raise _Refused(400, "file is required")
        data = upload.file.read(MAX_PDF_FILE_BYTES + 1)
        if len(data) > MAX_PDF_FILE_BYTES:
            raise _Refused(
                400, too_large("PDF", len(data), MAX_PDF_FILE_BYTES, "bytes")["error"]
            )
        if not data.startswith(b"%PDF"):
            raise _Refused(400, "file is not a PDF")
        pages = _pdf_pages(_form("pages"))
        file_name = _form("fileName")
        title = _title(re.sub(r"\.pdf$", "", file_name, flags=re.IGNORECASE))
        title = title or texts_store.DEFAULT_PDF_TITLE
        digest = text_files.save(data, "application/pdf")
        pdf = {
            "fileName": file_name,
            "fileHash": digest,
            "textLayer": _form("textLayer") == "true",
            "hasFile": True,
        }
        code = str(language["code"])
        existing = texts_store.find_pdf_text(digest, code)
        if existing is not None:
            if not existing["pdf"]["hasFile"]:
                texts_store.adopt_pdf_text(existing["id"], title=title, pdf=pdf, pages=pages)
            text = texts_store.get_text(existing["id"])
            if text is None:
                raise sqlite3.Error("text vanished")
            return text
        return texts_store.create_text(
            {"language": code, "title": title, "kind": "pdf", "pdf": pdf},
            [texts_store.new_page(c, "pdf") for c in pages],
        )

    @app.get("/api/reader/texts/<text_id>")
    @_guard
    def get_text(text_id: str) -> dict[str, Any]:
        """The whole Text: pages in order, marks, recordings (404 when missing)."""
        text = texts_store.get_text(text_id)
        if text is None:
            raise _Refused(404, "Text not found")
        return {"text": text}

    @app.patch("/api/reader/texts/<text_id>")
    @_guard
    def update_text(text_id: str) -> dict[str, Any]:
        """``{title?, lastPageId?}``. A title names the Text (it stops following its first
        page). Returns ``{text}`` without pages, marks or recordings."""
        body = _json_body()
        title = None
        if "title" in body:
            title = _title(body["title"])
            if not title:
                raise _Refused(400, "title must not be empty")
        last = body.get("lastPageId", UNSET)
        if last is not UNSET and last is not None and not isinstance(last, str):
            raise _Refused(400, "lastPageId must be a page id or null")
        head = texts_store.update_text(text_id, title=title, last_page_id=last)
        if head is None:
            raise _Refused(404, "Text not found")
        return {"text": head}

    @app.delete("/api/reader/texts/<text_id>")
    @_guard
    def delete_text(text_id: str) -> dict[str, Any]:
        """Delete a Text with its pages, marks, recordings and every file only it used."""
        if not texts_store.delete_text(text_id):
            raise _Refused(404, "Text not found")
        return {"success": True}

    @app.get("/api/reader/texts/<text_id>/file")
    @_guard
    def get_file(text_id: str) -> Any:
        """The PDF kept for a Text (404 when it has none)."""
        pdf = _text_or_404(text_id).get("pdf")
        if not pdf or not pdf.get("hasFile"):
            return _fail(404, "No file")
        return _serve((pdf["fileHash"], "application/pdf"), "No file")

    # --- Pages ----------------------------------------------------------------------

    @app.post("/api/reader/texts/<text_id>/pages")
    @_guard
    def add_pages(text_id: str) -> dict[str, Any]:
        """Add pages (free): JSON ``{contents: [text…], after?}`` (pasted) or multipart
        ``image`` × n + ``after?`` (unread photo pages). ``after`` is a page id, null/empty
        for first; absent = last. Returns ``{pages}``, the new pages in order."""
        head = _text_or_404(text_id)
        _require(head, "addPages", "Adding pages")
        if _is_multipart():
            after = _after("after" in request.forms, _form("after"))  # type: ignore[attr-defined]
            uploads = request.files.getall("image")  # type: ignore[attr-defined]
            _room_for(text_id, len(uploads))
            pages = [texts_store.new_page(None, "photo", image) for image in _images()]
        else:
            body = _json_body()
            after = _after("after" in body, body.get("after"))
            contents = _contents(body.get("contents"))
            _room_for(text_id, len(contents))
            pages = [texts_store.new_page(c, "paste") for c in contents]
        return {"pages": texts_store.add_pages(text_id, pages, after)}

    @app.patch("/api/reader/texts/<text_id>/pages/<page_id>")
    @_guard
    def update_page(text_id: str, page_id: str) -> dict[str, Any]:
        """``{content?, after?}``: edit the page and/or move it after page ``after`` (null =
        first). Returns ``{page}``."""
        head = _text_or_404(text_id)
        body = _json_body()
        content = UNSET
        if "content" in body:
            _require(head, "editPages", "Editing pages")
            content = _content(body["content"])
        after = _after("after" in body, body.get("after"))
        if after is not UNSET:
            _require(head, "movePages", "Moving pages")
        page = texts_store.update_page(text_id, page_id, content=content, after=after)
        if page is None:
            raise _Refused(404, "Page not found")
        return {"page": page}

    @app.delete("/api/reader/texts/<text_id>/pages/<page_id>")
    @_guard
    def delete_page(text_id: str, page_id: str) -> dict[str, Any]:
        """Delete a page (not the last one). Recordings that covered it stay."""
        head = _text_or_404(text_id)
        _require(head, "deletePages", "Deleting pages")
        if texts_store.page_count(text_id) <= 1:
            raise _Refused(400, "A text keeps at least one page; delete the text instead")
        if not texts_store.delete_page(text_id, page_id):
            raise _Refused(404, "Page not found")
        return {"success": True}

    @app.get("/api/reader/texts/<text_id>/pages/<page_id>/image")
    @_guard
    def get_page_image(text_id: str, page_id: str) -> Any:
        """The page's photo (404 when it has none)."""
        return _serve(texts_store.page_image(text_id, page_id), "No image")

    @app.put("/api/reader/texts/<text_id>/pages/<page_id>/image")
    @_guard
    def put_page_image(text_id: str, page_id: str) -> dict[str, Any]:
        """Replace a page's photo (multipart ``image``; free). On a notes Text this is a
        retake: the page becomes unread. A PDF page takes an image only while unread (the
        client renders a scan page before reading it). Returns ``{page}``."""
        head = _text_or_404(text_id)
        current = texts_store.get_page(text_id, page_id)
        if current is None:
            raise _Refused(404, "Page not found")
        if head["kind"] == "story":
            raise _Refused(400, "A story page has no photo")
        if head["kind"] == "pdf" and current["content"] is not None:
            raise _Refused(400, "This page is already read")
        if len(request.files.getall("image")) != 1:  # type: ignore[attr-defined]
            raise _Refused(400, "send exactly one image")
        (image,) = _images()
        page = texts_store.set_page_image(
            text_id, page_id, image, clear_content=head["kind"] == "notes"
        )
        if page is None:
            raise _Refused(404, "Page not found")
        return {"page": page}

    # --- Reading pages (the one paid route) ------------------------------------------

    @app.post("/api/reader/texts/<text_id>/read")
    @_guard
    def read_pages(text_id: str) -> Iterator[str] | dict[str, Any]:
        """Read unread pages from their stored photos (SSE), one vision call each.

        JSON ``{pageIds?, estimateOnly?, confirmedCalls?}``. The job is the unread pages
        with a photo (only those in ``pageIds`` when given), at most ``MAX_READ_JOB_PAGES``.
        ``estimateOnly`` returns ``{plannedCalls}`` and makes no call. Above
        ``CONFIRM_ABOVE_CALLS`` the request must carry ``confirmedCalls`` >= that count,
        else 409. Events: ``page_read`` ``{pageId, content}`` per page (content null when
        the photo had no text; the page stays unread), ``usage``, ``done``; ``error`` stops
        the job (pages already read stay saved); ``circuit_open``.
        """
        head = _text_or_404(text_id)
        body = _json_body()
        wanted = body.get("pageIds")
        if wanted is not None and (
            not isinstance(wanted, list) or not all(isinstance(p, str) for p in wanted)
        ):
            raise _Refused(400, "pageIds must be a list of page ids")
        todo = texts_store.unread_image_pages(text_id)
        if wanted is not None:
            todo = [t for t in todo if t[0] in set(wanted)]
        planned = len(todo)
        if body.get("estimateOnly") is True:
            return {"plannedCalls": planned}
        if planned > MAX_READ_JOB_PAGES:
            raise _Refused(
                400,
                f"too many pages for one job (got {planned}, max {MAX_READ_JOB_PAGES}); "
                "send pageIds",
            )
        refusal = require_confirmation(body, planned)
        if refusal:
            return refusal
        language = _language_of(head)

        def worker(q: queue.Queue[str | None], cancel: threading.Event) -> None:
            try:
                if planned:
                    # Declared up front: admitted whole or refused before any call.
                    with ai_circuit.work_plan(planned, "Reading pages") as plan:
                        for page_id, digest, mime in todo:
                            if cancel.is_set():
                                return
                            image = base64.b64encode(text_files.read(digest, mime)).decode()
                            result = ai.transcribe_reader_page(
                                image, mime, language, cancel, plan
                            )
                            if result["usage"]:
                                q.put(sse_event({"type": "usage", "data": result["usage"]}))
                            content = str(result["text"]).strip() or None
                            if content:
                                texts_store.save_read_content(text_id, page_id, content)
                            q.put(
                                sse_event(
                                    {
                                        "type": "page_read",
                                        "data": {"pageId": page_id, "content": content},
                                    }
                                )
                            )
                q.put(sse_event({"type": "done", "data": None}))
            except httpx.HTTPError as e:
                log.error("read job HTTP error: %s", e)
                q.put(sse_event({"type": "error", "data": format_http_error(e)}))
            except (ValueError, OSError, sqlite3.Error) as e:
                log.error("read job failed: %s", e, exc_info=True)
                q.put(sse_event({"type": "error", "data": str(e)}))

        return sse_stream(response, worker)

    # --- Word marks -----------------------------------------------------------------

    @app.put("/api/reader/texts/<text_id>/marks")
    @_guard
    def put_mark(text_id: str) -> dict[str, Any]:
        """``{surface, state}``: a word looked up (``lookedUp``) or added (``added``) in this
        Text. A mark only upgrades. Returns ``{mark}`` as stored."""
        body = _json_body()
        surface = body.get("surface")
        if not isinstance(surface, str) or not surface.strip():
            raise _Refused(400, "surface is required")
        surface = surface.strip().lower()
        if len(surface) > MAX_MARK_SURFACE_CHARS:
            raise _Refused(
                400, too_large("surface", len(surface), MAX_MARK_SURFACE_CHARS)["error"]
            )
        state = body.get("state")
        if state not in texts_store.MARK_STATES:
            raise _Refused(400, "state must be lookedUp or added")
        mark = texts_store.put_mark(text_id, surface, str(state))
        if mark is None:
            raise _Refused(404, "Text not found")
        return {"mark": mark}

    # --- Recordings -----------------------------------------------------------------

    @app.post("/api/reader/texts/<text_id>/recordings")
    @_guard
    def add_recording(text_id: str) -> dict[str, Any]:
        """Multipart ``audio``, ``kind`` (self/native/upload), ``label?``, ``durationMs``,
        ``pageIds`` (JSON list, the pages it covers in order; may be empty). Free. Returns
        ``{recording}``."""
        _text_or_404(text_id)
        kind = _form("kind")
        if kind not in _UPLOAD_KINDS:
            raise _Refused(400, "kind must be self, native or upload")
        label = _label(_form("label"), _DEFAULT_LABELS[kind])
        duration = _form("durationMs")
        if not duration.isdigit():
            raise _Refused(400, "durationMs must be a whole number")
        try:
            page_ids = json.loads(_form("pageIds") or "[]")
        except json.JSONDecodeError:
            raise _Refused(400, "pageIds must be a JSON list") from None
        if not isinstance(page_ids, list):
            raise _Refused(400, "pageIds must be a JSON list")
        segments = _segments([{"pageId": p} for p in page_ids])
        upload = request.files.get("audio")  # type: ignore[attr-defined]
        if not upload:
            raise _Refused(400, "audio file is required")
        data = upload.file.read(MAX_RECORDING_BYTES + 1)
        if len(data) > MAX_RECORDING_BYTES:
            raise _Refused(
                400, too_large("recording", len(data), MAX_RECORDING_BYTES, "bytes")["error"]
            )
        mime = text_files.sniff_audio(data)
        if mime is None:
            raise _Refused(400, "not an audio file this app can store")
        digest = text_files.save(data, mime)
        recording = texts_store.add_recording(
            text_id,
            kind=kind,
            label=label,
            file=(digest, mime),
            duration_ms=int(duration),
            segments=segments,
        )
        if recording is None:
            raise _Refused(404, "Text not found")
        return {"recording": recording}

    @app.get("/api/reader/texts/<text_id>/recordings/<recording_id>")
    @_guard
    def get_recording_audio(text_id: str, recording_id: str) -> Any:
        """The recording's audio (byte ranges supported, so the player can seek)."""
        return _serve(texts_store.recording_file(text_id, recording_id), "Recording not found")

    @app.patch("/api/reader/texts/<text_id>/recordings/<recording_id>")
    @_guard
    def update_recording(text_id: str, recording_id: str) -> dict[str, Any]:
        """``{label?, segments?: [{pageId, startMs}]}``. Segments replace the list; a page
        it already covered keeps the revision it was recorded at. Returns ``{recording}``."""
        body = _json_body()
        label = None
        if "label" in body:
            label = _label(body["label"], "")
            if not label:
                raise _Refused(400, "label must not be empty")
        segments = _segments(body["segments"]) if "segments" in body else None
        recording = texts_store.update_recording(
            text_id, recording_id, label=label, segments=segments
        )
        if recording is None:
            raise _Refused(404, "Recording not found")
        return {"recording": recording}

    @app.delete("/api/reader/texts/<text_id>/recordings/<recording_id>")
    @_guard
    def delete_recording(text_id: str, recording_id: str) -> dict[str, Any]:
        """Delete a recording and its audio file (when nothing else uses it)."""
        if not texts_store.delete_recording(text_id, recording_id):
            raise _Refused(404, "Recording not found")
        return {"success": True}


def _pdf_pages(raw: str) -> list[str | None]:
    """A PDF's ``pages`` form field: each page's embedded text (null or blank for none)."""
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        raise _Refused(400, "pages must be a JSON list") from None
    if not isinstance(parsed, list) or not parsed:
        raise _Refused(400, "pages must be a non-empty JSON list")
    if len(parsed) > MAX_TEXT_PAGES:
        raise _Refused(400, too_large("PDF", len(parsed), MAX_TEXT_PAGES, "pages")["error"])
    pages: list[str | None] = []
    for item in parsed:
        if item is not None and not isinstance(item, str):
            raise _Refused(400, "each page must be text or null")
        if isinstance(item, str) and len(item) > MAX_TEXT_PAGE_CHARS:
            raise _Refused(400, too_large("a page", len(item), MAX_TEXT_PAGE_CHARS)["error"])
        pages.append(item if isinstance(item, str) and item.strip() else None)
    return pages
