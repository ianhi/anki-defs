"""Shared builders for the Reader Texts route tests."""

from __future__ import annotations

import json
from typing import Any

from bottle import Bottle
from webtest import TestApp

from anki_defs.services.routes import common, texts

JPEG = b"\xff\xd8\xff\xe0fake-jpeg"
JPEG2 = b"\xff\xd8\xff\xe0other-jpeg"
WEBM = b"\x1a\x45\xdf\xa3fake-webm"
PDF_BYTES = b"%PDF-1.4 fake"


def _client() -> Any:
    app = Bottle()
    common.register(app, "web")
    texts.register(app)
    client: Any = TestApp(app, extra_environ={"REMOTE_ADDR": "127.0.0.1"})
    return client


class _Vision:
    """Stands in for ``gateway.call`` and counts the paid vision calls."""

    def __init__(self, text: str = " Page text.\n\nMore. ") -> None:
        self.n = 0
        self.plans: list[Any] = []
        self.text = text

    def __call__(self, spec: Any, cancel: Any = None, plan: Any = None) -> Any:
        self.n += 1
        self.plans.append(plan)
        assert spec.capability == "vision_text" and len(spec.images) == 1
        result = {"text": self.text, "usage": {"inputTokens": 1}}
        return type("R", (), {"as_dict": lambda self: result})()


def _photos(client: Any, *images: bytes) -> dict[str, Any]:
    resp = client.post(
        "/api/reader/texts",
        {"kind": "notes", "language": "es-MX"},
        upload_files=[("image", f"p{i}.jpg", b, "image/jpeg") for i, b in enumerate(images)],
    )
    return resp.json["text"]


def _paste(client: Any, content: str = "Hola mundo.\nSegunda línea.") -> dict[str, Any]:
    body = {"kind": "notes", "language": "es-MX", "content": content}
    return client.post_json("/api/reader/texts", body).json["text"]


def _pdf(client: Any, pages: list[str | None]) -> dict[str, Any]:
    resp = client.post(
        "/api/reader/texts",
        {
            "kind": "pdf",
            "language": "es-MX",
            "fileName": "book.pdf",
            "textLayer": "false",
            "pages": json.dumps(pages),
        },
        upload_files=[("file", "book.pdf", PDF_BYTES, "application/pdf")],
    )
    return resp.json["text"]


def _ids(text: dict[str, Any]) -> list[str]:
    return [p["id"] for p in text["pages"]]


def _record(client: Any, text: dict[str, Any], page_ids: list[str], audio: bytes = WEBM) -> Any:
    return client.post(
        f"/api/reader/texts/{text['id']}/recordings",
        {"kind": "native", "label": "Rina", "durationMs": "61000", "pageIds": json.dumps(page_ids)},
        upload_files=[("audio", "rec.webm", audio, "audio/webm")],
        expect_errors=True,
    )
