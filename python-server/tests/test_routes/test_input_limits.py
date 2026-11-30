"""Over-limit input is a 400 before any AI call (single-call routes)."""

from __future__ import annotations

from typing import Any

import pytest
from bottle import Bottle
from webtest import TestApp

from anki_defs.services import anki_connect, gateway
from anki_defs.services.routes import _limits as limits
from anki_defs.services.routes import anki, chat, common, pdf, photo, translate


class _NoAnki:
    def search_word(self, word: str, deck_name: str) -> None:
        return None


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> tuple[TestApp, list[str]]:
    calls: list[str] = []

    def spy(spec: Any, *a: Any, **k: Any) -> Any:
        calls.append(spec.purpose)
        raise RuntimeError("no AI in this test")

    monkeypatch.setattr(gateway, "call", spy)
    monkeypatch.setattr(pdf, "MAX_PDF_SCOUT_JSON_CHARS", 1_000)  # test requests stay small
    app = Bottle()
    common.register(app, "web")
    anki.register(app, anki_connect.engine, anki_connect.engine.word_cache)
    for module in (chat, pdf, photo):
        module.register(app, _NoAnki())
    translate.register(app)
    return TestApp(app, extra_environ={"REMOTE_ADDR": "127.0.0.1"}), calls


def _big(n: int) -> str:
    return "x" * (n + 1)


JSON_CASES: list[tuple[str, Any]] = [
    ("/api/chat/stream", {"newMessage": _big(limits.MAX_CHAT_MESSAGE_CHARS)}),
    ("/api/translate/passage", {"sentences": ["a"], "passage": _big(limits.MAX_TRANSLATE_CHARS)}),
    ("/api/anki/merge-templates", {"current": _big(limits.MAX_TEMPLATE_CHARS), "proposed": "b"}),
    ("/api/photo/cloze-extract", {"transcription": _big(limits.MAX_TRANSCRIPTION_CHARS)}),
    ("/api/pdf/scout", {"sections": [{"id": "1", "bodySnippet": _big(5_000)}]}),
    (
        "/api/pdf/scout",
        {"sections": [{"id": str(i)} for i in range(limits.MAX_PDF_SCOUT_SECTIONS + 1)]},
    ),
    (
        "/api/pdf/extract",
        {"primary": {"contentType": "vocab", "text": _big(limits.MAX_PDF_EXTRACT_CHARS)}},
    ),
]


@pytest.mark.parametrize(("path", "body"), JSON_CASES, ids=[c[0] for c in JSON_CASES])
def test_oversize_input_is_400_with_no_ai_call(
    client: tuple[TestApp, list[str]], path: str, body: Any
) -> None:
    app, calls = client
    resp = app.post_json(path, body, expect_errors=True)
    assert resp.status_int == 400
    assert "too large" in resp.text or "limit" in resp.text
    assert calls == []


def test_oversize_image_is_400_with_no_ai_call(
    client: tuple[TestApp, list[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    app, calls = client
    monkeypatch.setattr("anki_defs.services.routes._helpers.MAX_PHOTO_BYTES", 100)
    resp = app.post(
        "/api/photo/extract",
        upload_files=[("image", "p.jpg", b"\xff\xd8\xff" + b"x" * 200)],
        expect_errors=True,
    )
    assert resp.status_int == 400
    assert calls == []


@pytest.mark.parametrize("path", ["/api/photo/extract", "/api/photo/cloze-transcribe"])
def test_a_photo_that_is_not_an_image_is_400_with_no_ai_call(
    client: tuple[TestApp, list[str]], path: str
) -> None:
    app, calls = client
    resp = app.post(
        path, upload_files=[("image", "p.jpg", b"not an image", "image/jpeg")], expect_errors=True
    )
    assert resp.status_int == 400 and "JPEG, PNG or WebP" in resp.json["error"]
    assert calls == []
