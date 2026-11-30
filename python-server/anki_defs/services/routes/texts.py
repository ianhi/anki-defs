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
from ..http_errors import ClientError
from ._helpers import (
    format_http_error,
    read_photos,
    read_upload,
    require_confirmation,
    sse_event,
    sse_stream,
)
from ._limits import (
    MAX_LANGUAGE_CODE_CHARS,
    MAX_MARK_SURFACE_CHARS,
    MAX_PAGES_PER_ADD,
    MAX_PDF_FILE_BYTES,
    MAX_READ_JOB_PAGES,
    MAX_RECORDING_BYTES,
    MAX_RECORDING_LABEL_CHARS,
    MAX_TEXT_PAGE_CHARS,
    MAX_TEXT_PAGES,
    MAX_TEXT_TITLE_CHARS,
    MAX_TRANSLATE_CHARS,
    too_large,
)

log = logging.getLogger(__name__)

UNSET = texts_store.UNSET
_UPLOAD_KINDS = ("self", "native", "upload")  # "tts" recordings come from the speak job


def _too_big(what: str, size: int, limit: int, unit: str = "characters") -> ClientError:
    return ClientError(400, too_large(what, size, limit, unit)["error"])


def _fail(status: int, message: str) -> dict[str, str]:
    response.status = status
    return {"error": message}


# --- Parsing --------------------------------------------------------------------------


def _json_body() -> dict[str, Any]:
    body = request.json
    if not isinstance(body, dict):
        raise ClientError(400, "request body must be a JSON object")
    return body


def _form(name: str) -> str:
    return str(request.forms.get(name, "")).strip()  # type: ignore[attr-defined]


def _is_multipart() -> bool:
    return request.get_header("Content-Type", "").startswith("multipart/")


def _language(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, str) or not raw.strip():
        raise ClientError(400, "language is required")
    code = raw.strip()
    if len(code) > MAX_LANGUAGE_CODE_CHARS:
        raise _too_big("language", len(code), MAX_LANGUAGE_CODE_CHARS)
    language = language_resolver.get_language_by_code(code)
    if language is None:
        raise ClientError(400, f"unknown language: {code}")
    return language


def _title(raw: Any) -> str:
    """A title the user typed ('' when none)."""
    title = raw.strip() if isinstance(raw, str) else ""
    if len(title) > MAX_TEXT_TITLE_CHARS:
        raise _too_big("title", len(title), MAX_TEXT_TITLE_CHARS)
    return title


def _content(raw: Any) -> str:
    if not isinstance(raw, str) or not raw.strip():
        raise ClientError(400, "content must be non-empty text")
    if len(raw) > MAX_TEXT_PAGE_CHARS:
        raise _too_big("text", len(raw), MAX_TEXT_PAGE_CHARS)
    return raw


def _contents(raw: Any) -> list[str]:
    if not isinstance(raw, list) or not raw:
        raise ClientError(400, "contents must be a non-empty list of page texts")
    if len(raw) > MAX_PAGES_PER_ADD:
        raise _too_big("pages", len(raw), MAX_PAGES_PER_ADD, "pages")
    return [_content(c) for c in raw]


def _after(present: bool, raw: Any) -> Any:
    """``after`` of a page placement: UNSET when absent (last), None for first, else an id."""
    if not present:
        return UNSET
    if raw is None or raw == "":
        return None
    if not isinstance(raw, str):
        raise ClientError(400, "after must be a page id or null")
    return raw


def _photo_pages(
    photos: list[tuple[bytes, str]], save: texts_store.SaveFile
) -> list[dict[str, Any]]:
    """Unread photo pages, each photo saved (free), in upload order."""
    return [texts_store.new_page(None, "photo", save(data, mime)) for data, mime in photos]


# Pages a read job is reading right now (page ids are unique across Texts).
_reading: set[str] = set()
_reading_lock = threading.Lock()


def _claim_pages(todo: list[tuple[str, str, str]]) -> list[tuple[str, str, str]]:
    """The pages of ``todo`` no other job is reading, now marked as this job's."""
    with _reading_lock:
        mine = [t for t in todo if t[0] not in _reading]
        _reading.update(t[0] for t in mine)
    return mine


def _release_pages(mine: list[tuple[str, str, str]]) -> None:
    with _reading_lock:
        _reading.difference_update(t[0] for t in mine)


def _text_or_404(text_id: str) -> dict[str, Any]:
    head = texts_store.get_head(text_id)
    if head is None:
        raise ClientError(404, "Text not found")
    return head


def _require(head: dict[str, Any], rule: str, what: str) -> None:
    if not texts_store.KIND_RULES[head["kind"]][rule]:
        raise ClientError(400, f"{what} is not possible for a {head['kind']} text")


def _room_for(text_id: str, adding: int) -> None:
    total = texts_store.page_count(text_id) + adding
    if total > MAX_TEXT_PAGES:
        raise _too_big("text", total, MAX_TEXT_PAGES, "pages")


def _language_of(text: dict[str, Any]) -> dict[str, Any]:
    """The language definition of a Text (its code, else the default language)."""
    return language_resolver.get_language_by_code(text["language"]) or (
        language_resolver.get_default_language()
    )


def _segments(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list) or len(raw) > MAX_TEXT_PAGES:
        raise ClientError(400, "segments must be a list of {pageId, startMs}")
    out: list[dict[str, Any]] = []
    for seg in raw:
        if not isinstance(seg, dict) or not isinstance(seg.get("pageId"), str):
            raise ClientError(400, "each segment needs a pageId")
        start = seg.get("startMs")
        if start is not None and (
            not isinstance(start, int) or isinstance(start, bool) or start < 0
        ):
            raise ClientError(400, "startMs must be a non-negative integer or null")
        out.append({"pageId": seg["pageId"], "startMs": start})
    if len({s["pageId"] for s in out}) != len(out):
        raise ClientError(400, "a page appears twice in segments")
    return out


def _text_list(raw: Any, what: str) -> list[str]:
    if not isinstance(raw, list) or not all(isinstance(t, str) for t in raw):
        raise ClientError(400, f"{what} must be a list of text")
    return [str(t) for t in raw]


def _label(raw: Any) -> str:
    """A recording's label ('' = none; the client shows the kind's name)."""
    label = raw.strip() if isinstance(raw, str) else ""
    if len(label) > MAX_RECORDING_LABEL_CHARS:
        raise _too_big("label", len(label), MAX_RECORDING_LABEL_CHARS)
    return label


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
    def list_texts() -> dict[str, Any]:
        """Every Text as a library row, most recently updated first."""
        return {"texts": texts_store.list_texts()}

    @app.post("/api/reader/texts")
    def create_text() -> dict[str, Any]:
        """Create a Text (free). Returns ``{text}``, the whole Text.

        - JSON ``{kind: "notes", language, content, title?}``: one pasted page.
        - Multipart ``kind=notes``, ``language``, ``title?``, one or more ``image``: one
          unread photo page per image, in order (read them with ``POST .../read``).
        - Multipart ``kind=pdf``, ``language``, ``file``, ``fileName``, ``pages`` (JSON list
          of each page's embedded text or null), ``textLayer``: a Text of the same file in
          the same language is returned instead of a duplicate.
        """
        if _is_multipart():
            kind = _form("kind")
            if kind == "pdf":
                return {"text": _create_pdf()}
            if kind != "notes":
                raise ClientError(400, "kind must be notes or pdf")
            language = _language(_form("language"))
            title = _title(_form("title"))
            photos = read_photos(max_count=MAX_PAGES_PER_ADD)
            content = None
        else:
            body = _json_body()
            if body.get("kind") != "notes":
                raise ClientError(400, "kind must be notes (JSON) or notes/pdf (multipart)")
            language = _language(body.get("language"))
            title = _title(body.get("title"))
            photos = []
            content = _content(body.get("content"))
        with texts_store.new_files() as save:
            pages = (
                _photo_pages(photos, save)
                if content is None
                else [texts_store.new_page(content, "paste")]
            )
            text = texts_store.create_text(
                {
                    "language": language["code"],
                    "title": title or texts_store.UNTITLED,
                    "titleAuto": not title,
                    "kind": "notes",
                },
                pages,
            )
        return {"text": text}

    def _create_pdf() -> dict[str, Any]:
        language = _language(_form("language"))
        data, _ = read_upload(
            request.files.get("file"),  # type: ignore[attr-defined]
            MAX_PDF_FILE_BYTES,
            "PDF",
            text_files.sniff_pdf,
            "file is not a PDF",
        )
        pages = _pdf_pages(_form("pages"))
        file_name = _form("fileName")
        title = _title(re.sub(r"\.pdf$", "", file_name, flags=re.IGNORECASE))
        title = title or texts_store.DEFAULT_PDF_TITLE
        text_layer = _form("textLayer") == "true"
        code = str(language["code"])
        # Find-or-create under one lock: the same PDF uploaded twice at once is one Text.
        with texts_store.new_files() as save:
            digest, _ = save(data, "application/pdf")
            pdf = {
                "fileName": file_name,
                "fileHash": digest,
                "textLayer": text_layer,
                "hasFile": True,
            }
            existing = texts_store.find_pdf_text(digest, code)
            if existing is None:
                return texts_store.create_text(
                    {"language": code, "title": title, "kind": "pdf", "pdf": pdf},
                    [texts_store.new_page(c, "pdf") for c in pages],
                )
            if not existing["pdf"]["hasFile"]:
                texts_store.adopt_pdf_text(existing["id"], title=title, pdf=pdf, pages=pages)
            text = texts_store.get_text(existing["id"])
        if text is None:
            raise sqlite3.Error("text vanished")
        return text

    @app.get("/api/reader/texts/<text_id>")
    def get_text(text_id: str) -> dict[str, Any]:
        """The whole Text: pages in order, marks, recordings (404 when missing)."""
        text = texts_store.get_text(text_id)
        if text is None:
            raise ClientError(404, "Text not found")
        return {"text": text}

    @app.patch("/api/reader/texts/<text_id>")
    def update_text(text_id: str) -> dict[str, Any]:
        """``{title?, lastPageId?}``. A title names the Text (it stops following its first
        page). Returns ``{text}`` without pages, marks or recordings."""
        body = _json_body()
        title = None
        if "title" in body:
            title = _title(body["title"])
            if not title:
                raise ClientError(400, "title must not be empty")
        last = body.get("lastPageId", UNSET)
        if last is not UNSET and last is not None and not isinstance(last, str):
            raise ClientError(400, "lastPageId must be a page id or null")
        head = texts_store.update_text(text_id, title=title, last_page_id=last)
        if head is None:
            raise ClientError(404, "Text not found")
        return {"text": head}

    @app.delete("/api/reader/texts/<text_id>")
    def delete_text(text_id: str) -> dict[str, Any]:
        """Delete a Text with its pages, marks, recordings and every file only it used."""
        if not texts_store.delete_text(text_id):
            raise ClientError(404, "Text not found")
        return {"success": True}

    @app.get("/api/reader/texts/<text_id>/file")
    def get_file(text_id: str) -> Any:
        """The PDF kept for a Text (404 when it has none)."""
        pdf = _text_or_404(text_id).get("pdf")
        if not pdf or not pdf.get("hasFile"):
            return _fail(404, "No file")
        return _serve((pdf["fileHash"], "application/pdf"), "No file")

    # --- Pages ----------------------------------------------------------------------

    @app.post("/api/reader/texts/<text_id>/pages")
    def add_pages(text_id: str) -> dict[str, Any]:
        """Add pages (free): JSON ``{contents: [text…], after?}`` (pasted) or multipart
        ``image`` × n + ``after?`` (unread photo pages). ``after`` is a page id, null/empty
        for first; absent = last. Returns ``{pages}``, the new pages in order."""
        head = _text_or_404(text_id)
        _require(head, "addPages", "Adding pages")
        if _is_multipart():
            after = _after("after" in request.forms, _form("after"))  # type: ignore[attr-defined]
            photos = read_photos(max_count=MAX_PAGES_PER_ADD)
            contents: list[str] = []
        else:
            body = _json_body()
            after = _after("after" in body, body.get("after"))
            contents = _contents(body.get("contents"))
            photos = []
        # The room check and the insert under one lock: two adds cannot pass the cap together.
        with texts_store.new_files() as save:
            _room_for(text_id, len(photos) + len(contents))
            pages = _photo_pages(photos, save) + [
                texts_store.new_page(c, "paste") for c in contents
            ]
            return {"pages": texts_store.add_pages(text_id, pages, after)}

    @app.patch("/api/reader/texts/<text_id>/pages/<page_id>")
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
            raise ClientError(404, "Page not found")
        return {"page": page}

    @app.delete("/api/reader/texts/<text_id>/pages/<page_id>")
    def delete_page(text_id: str, page_id: str) -> dict[str, Any]:
        """Delete a page (not the last one). Recordings that covered it stay."""
        head = _text_or_404(text_id)
        _require(head, "deletePages", "Deleting pages")
        if not texts_store.delete_page(text_id, page_id):
            raise ClientError(404, "Page not found")
        return {"success": True}

    @app.put("/api/reader/texts/<text_id>/pages/<page_id>/translation")
    def put_page_translation(text_id: str, page_id: str) -> dict[str, Any]:
        """``{revision, sentences, translations}``: keep the page's English (free; the paid
        call is ``/api/translate/passage``), so the page is never translated twice. Shown
        while the page is unchanged; ``revision`` is the one translated (409 when the page
        changed since). Returns ``{page}``."""
        body = _json_body()
        revision = body.get("revision")
        if not isinstance(revision, int) or isinstance(revision, bool):
            raise ClientError(400, "revision must be the page's revision")
        sentences = _text_list(body.get("sentences"), "sentences")
        translations = _text_list(body.get("translations"), "translations")
        size = sum(len(t) for t in sentences) + sum(len(t) for t in translations)
        if size > MAX_TRANSLATE_CHARS * 2:
            raise _too_big("translation", size, MAX_TRANSLATE_CHARS * 2)
        page = texts_store.save_translation(text_id, page_id, revision, sentences, translations)
        if page is None:
            raise ClientError(404, "Page not found")
        return {"page": page}

    @app.get("/api/reader/texts/<text_id>/pages/<page_id>/image")
    def get_page_image(text_id: str, page_id: str) -> Any:
        """The page's photo (404 when it has none)."""
        return _serve(texts_store.page_image(text_id, page_id), "No image")

    @app.put("/api/reader/texts/<text_id>/pages/<page_id>/image")
    def put_page_image(text_id: str, page_id: str) -> dict[str, Any]:
        """Replace a page's photo (multipart ``image``; free). On a notes Text this is a
        retake: the page becomes unread. A PDF page takes an image only while unread (the
        client renders a scan page before reading it). Returns ``{page}``."""
        head = _text_or_404(text_id)
        rules = texts_store.KIND_RULES[head["kind"]]
        if not rules["retakePhotos"] and not rules["scanPages"]:
            raise ClientError(400, f"A {head['kind']} page has no photo")
        ((data, mime),) = read_photos()
        # The unread check and the write under one lock (a read job may fill the page).
        with texts_store.new_files() as save:
            current = texts_store.get_page(text_id, page_id)
            if current is None:
                raise ClientError(404, "Page not found")
            if not rules["retakePhotos"] and current["content"] is not None:
                raise ClientError(400, "This page is already read")
            page = texts_store.set_page_image(
                text_id, page_id, save(data, mime), clear_content=rules["retakePhotos"]
            )
        if page is None:
            raise ClientError(404, "Page not found")
        return {"page": page}

    # --- Reading pages (the one paid route) ------------------------------------------

    @app.post("/api/reader/texts/<text_id>/read")
    def read_pages(text_id: str) -> Iterator[str] | dict[str, Any]:
        """Read unread pages from their stored photos (SSE), one vision call each.

        JSON ``{pageIds?, estimateOnly?, confirmedCalls?}``. The job is the unread pages
        with a photo (only those in ``pageIds`` when given), at most ``MAX_READ_JOB_PAGES``.
        ``estimateOnly`` returns ``{plannedCalls}`` and makes no call. Above
        ``CONFIRM_ABOVE_CALLS`` the request must carry ``confirmedCalls`` >= that count,
        else 409. Events: ``page_read`` per page with the page as saved (content still
        null when the photo had no text), ``usage``, ``done``; ``error`` stops
        the job (pages already read stay saved); ``circuit_open``.
        """
        head = _text_or_404(text_id)
        body = _json_body()
        wanted = body.get("pageIds")
        if wanted is not None and (
            not isinstance(wanted, list) or not all(isinstance(p, str) for p in wanted)
        ):
            raise ClientError(400, "pageIds must be a list of page ids")
        todo = texts_store.unread_image_pages(text_id)
        if wanted is not None:
            wanted_ids = set(wanted)
            todo = [t for t in todo if t[0] in wanted_ids]
        planned = len(todo)
        if body.get("estimateOnly") is True:
            return {"plannedCalls": planned}
        if planned > MAX_READ_JOB_PAGES:
            raise ClientError(
                400,
                f"too many pages for one job (got {planned}, max {MAX_READ_JOB_PAGES}); "
                "send pageIds",
            )
        refusal = require_confirmation(body, planned)
        if refusal:
            return refusal
        language = _language_of(head)

        def worker(q: queue.Queue[str | None], cancel: threading.Event) -> None:
            # Pages another job is reading are skipped: a page is never paid for twice.
            mine = _claim_pages(todo)
            try:
                if mine:
                    # Declared up front: admitted whole or refused before any call.
                    with ai_circuit.work_plan(len(mine), "Reading pages") as plan:
                        for page_id, digest, mime in mine:
                            if cancel.is_set():
                                return
                            try:
                                data = text_files.read(digest, mime)
                            except FileNotFoundError:
                                continue  # retaken or deleted since the job began; nothing spent
                            image = base64.b64encode(data).decode()
                            result = ai.transcribe_reader_page(image, mime, language, cancel, plan)
                            if result["usage"]:
                                q.put(sse_event({"type": "usage", "data": result["usage"]}))
                            content = str(result["text"]).strip()
                            if content:
                                # Kept only if the page still has the photo that was read.
                                texts_store.save_read_content(
                                    text_id, page_id, digest, content, result.get("title")
                                )
                            page = texts_store.get_page(text_id, page_id)
                            if page is not None:  # None: deleted while being read
                                q.put(sse_event({"type": "page_read", "data": page}))
                q.put(sse_event({"type": "done", "data": None}))
            except httpx.HTTPError as e:
                log.error("read job HTTP error: %s", e)
                q.put(sse_event({"type": "error", "data": format_http_error(e)}))
            except (ValueError, OSError, sqlite3.Error) as e:
                log.error("read job failed: %s", e, exc_info=True)
                q.put(sse_event({"type": "error", "data": str(e)}))
            finally:
                _release_pages(mine)

        return sse_stream(response, worker)

    @app.post("/api/reader/texts/<text_id>/title-suggestion")
    def suggest_title(text_id: str) -> dict[str, Any]:
        """ONE paid call on the cheap model, from a tap: a short title for the Text from its
        first page with content. Returns ``{title, usage}`` and saves nothing (the user
        keeps or edits it, then ``PATCH`` saves it). Never retried."""
        text = texts_store.get_text(text_id)
        if text is None:
            raise ClientError(404, "Text not found")
        first = next((p["content"] for p in text["pages"] if p["content"]), None)
        if not first:
            raise ClientError(400, "Nothing to name yet: no page has been read")
        try:
            result = ai.suggest_text_title(first, _language_of(text))
        except httpx.HTTPStatusError as e:
            return _fail(e.response.status_code, format_http_error(e))
        except (httpx.HTTPError, ValueError) as e:
            log.error("title suggestion failed: %s", e)
            return _fail(500, f"Could not suggest a title: {e}")
        if not result["title"]:
            raise ClientError(422, "No title suggested")
        return result

    # --- Word marks -----------------------------------------------------------------

    @app.put("/api/reader/texts/<text_id>/marks")
    def put_mark(text_id: str) -> dict[str, Any]:
        """``{surface, state}``: a word looked up (``lookedUp``) or added (``added``) in this
        Text. A mark only upgrades. Returns ``{mark}`` as stored."""
        body = _json_body()
        surface = body.get("surface")
        if not isinstance(surface, str) or not surface.strip():
            raise ClientError(400, "surface is required")
        surface = surface.strip().lower()
        if len(surface) > MAX_MARK_SURFACE_CHARS:
            raise _too_big("surface", len(surface), MAX_MARK_SURFACE_CHARS)
        state = body.get("state")
        if state not in texts_store.MARK_STATES:
            raise ClientError(400, "state must be lookedUp or added")
        mark = texts_store.put_mark(text_id, surface, str(state))
        if mark is None:
            raise ClientError(404, "Text not found")
        return {"mark": mark}

    # --- Recordings -----------------------------------------------------------------

    @app.post("/api/reader/texts/<text_id>/recordings")
    def add_recording(text_id: str) -> dict[str, Any]:
        """Multipart ``audio``, ``kind`` (self/native/upload), ``label?``, ``durationMs``,
        ``pageIds`` (JSON list, the pages it covers in order; may be empty). Free. Returns
        ``{recording}``."""
        _text_or_404(text_id)
        kind = _form("kind")
        if kind not in _UPLOAD_KINDS:
            raise ClientError(400, "kind must be self, native or upload")
        label = _label(_form("label"))
        duration = _form("durationMs")
        if not duration.isdigit():
            raise ClientError(400, "durationMs must be a whole number")
        try:
            page_ids = json.loads(_form("pageIds") or "[]")
        except json.JSONDecodeError:
            raise ClientError(400, "pageIds must be a JSON list") from None
        if not isinstance(page_ids, list):
            raise ClientError(400, "pageIds must be a JSON list")
        segments = _segments([{"pageId": p} for p in page_ids])
        data, mime = read_upload(
            request.files.get("audio"),  # type: ignore[attr-defined]
            MAX_RECORDING_BYTES,
            "audio",
            text_files.sniff_audio,
            "not an audio file this app can store",
        )
        with texts_store.new_files() as save:
            recording = texts_store.add_recording(
                text_id,
                kind=kind,
                label=label,
                file=save(data, mime),
                duration_ms=int(duration),
                segments=segments,
            )
        if recording is None:
            raise ClientError(404, "Text not found")
        return {"recording": recording}

    @app.get("/api/reader/texts/<text_id>/recordings/<recording_id>")
    def get_recording_audio(text_id: str, recording_id: str) -> Any:
        """The recording's audio (byte ranges supported, so the player can seek)."""
        return _serve(texts_store.recording_file(text_id, recording_id), "Recording not found")

    @app.patch("/api/reader/texts/<text_id>/recordings/<recording_id>")
    def update_recording(text_id: str, recording_id: str) -> dict[str, Any]:
        """``{label?, segments?: [{pageId, startMs}]}``. Segments replace the list; a page
        it already covered keeps the revision it was recorded at. Returns ``{recording}``."""
        body = _json_body()
        label = None
        if "label" in body:
            label = _label(body["label"])
            if not label:
                raise ClientError(400, "label must not be empty")
        segments = _segments(body["segments"]) if "segments" in body else None
        recording = texts_store.update_recording(
            text_id, recording_id, label=label, segments=segments
        )
        if recording is None:
            raise ClientError(404, "Recording not found")
        return {"recording": recording}

    @app.delete("/api/reader/texts/<text_id>/recordings/<recording_id>")
    def delete_recording(text_id: str, recording_id: str) -> dict[str, Any]:
        """Delete a recording and its audio file (when nothing else uses it)."""
        if not texts_store.delete_recording(text_id, recording_id):
            raise ClientError(404, "Recording not found")
        return {"success": True}


def _pdf_pages(raw: str) -> list[str | None]:
    """A PDF's ``pages`` form field: each page's embedded text (null or blank for none)."""
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        raise ClientError(400, "pages must be a JSON list") from None
    if not isinstance(parsed, list) or not parsed:
        raise ClientError(400, "pages must be a non-empty JSON list")
    if len(parsed) > MAX_TEXT_PAGES:
        raise _too_big("PDF", len(parsed), MAX_TEXT_PAGES, "pages")
    pages: list[str | None] = []
    for item in parsed:
        if item is not None and not isinstance(item, str):
            raise ClientError(400, "each page must be text or null")
        if isinstance(item, str) and len(item) > MAX_TEXT_PAGE_CHARS:
            raise _too_big("a page", len(item), MAX_TEXT_PAGE_CHARS)
        pages.append(item if isinstance(item, str) and item.strip() else None)
    return pages
