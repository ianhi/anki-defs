"""Reader texts: paid calls only on a tap and only for unread pages; delete removes the file."""

from __future__ import annotations

import json
from typing import Any

import pytest
from bottle import Bottle
from webtest import TestApp

from anki_defs.services import ai_circuit, gateway, text_files
from anki_defs.services.routes import common, texts

IMAGE = ("image", "page.jpg", b"\xff\xd8fake", "image/jpeg")
PDF_BYTES = b"%PDF-1.4 fake"


def _client() -> Any:
    app = Bottle()
    common.register(app, "web")
    texts.register(app)
    client: Any = TestApp(app, extra_environ={"REMOTE_ADDR": "127.0.0.1"})
    return client


class _Vision:
    """Stands in for ``gateway.call`` and counts the paid vision calls."""

    def __init__(self) -> None:
        self.n = 0
        self.plans: list[Any] = []

    def __call__(self, spec: Any, cancel: Any = None, plan: Any = None) -> Any:
        self.n += 1
        self.plans.append(plan)
        assert spec.capability == "vision_text" and len(spec.images) == 1
        result = {"text": " Page text.\n\nMore. ", "usage": {"inputTokens": 1}}
        return type("R", (), {"as_dict": lambda self: result})()


@pytest.fixture
def vision(monkeypatch: pytest.MonkeyPatch) -> _Vision:
    fake = _Vision()
    monkeypatch.setattr(gateway, "call", fake)
    return fake


def _create_pdf(client: Any, pages: list[str | None], language: str = "es-MX") -> dict[str, Any]:
    resp = client.post(
        "/api/reader/texts",
        {
            "source": "pdf",
            "language": language,
            "fileName": "book.pdf",
            "textLayer": "false",
            "pages": json.dumps(pages),
        },
        upload_files=[("file", "book.pdf", PDF_BYTES, "application/pdf")],
    )
    return resp.json["text"]


def _events(resp: Any) -> list[dict[str, Any]]:
    return [
        json.loads(line[len("data: ") :])
        for line in resp.text.splitlines()
        if line.startswith("data: ")
    ]


def test_photo_is_one_vision_call_and_saved_as_a_text(vision: _Vision) -> None:
    client = _client()
    resp = client.post(
        "/api/reader/texts", {"source": "photo", "language": "es-MX"}, upload_files=[IMAGE]
    )

    text = resp.json["text"]
    assert vision.n == 1
    assert text["source"] == "photo" and text["pages"] == [
        {"index": 0, "content": "Page text.\n\nMore."}
    ]
    assert client.get(f"/api/reader/texts/{text['id']}").json["text"] == text


def test_a_page_already_read_is_returned_without_an_ai_call(vision: _Vision) -> None:
    client = _client()
    text = _create_pdf(client, [None, "embedded"])
    url = f"/api/reader/texts/{text['id']}/pages"

    read = client.post(f"{url}/0/transcribe", upload_files=[IMAGE])
    again = client.post(f"{url}/0/transcribe", upload_files=[IMAGE])
    embedded = client.post(f"{url}/1/transcribe", upload_files=[IMAGE])

    assert read.json["text"] == "Page text.\n\nMore." and vision.n == 1
    assert again.json == {"text": "Page text.\n\nMore.", "cached": True}
    assert embedded.json == {"text": "embedded", "cached": True}


def test_transcribe_rejects_missing_and_oversize_images_before_any_call(
    vision: _Vision, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _client()
    text = _create_pdf(client, [None])
    url = f"/api/reader/texts/{text['id']}/pages/0/transcribe"

    assert client.post(url, expect_errors=True).status_int == 400

    monkeypatch.setattr("anki_defs.services.routes._helpers.MAX_IMAGE_BASE64_CHARS", 10)
    big = client.post(
        url, upload_files=[("image", "page.jpg", b"x" * 100, "image/jpeg")], expect_errors=True
    )
    assert big.status_int == 400 and "too large" in big.json["error"]
    assert vision.n == 0


def test_transcribe_breaker_trip_is_429(monkeypatch: pytest.MonkeyPatch) -> None:
    trip = ai_circuit.AICircuitTripped("long", 201, 200, 3600, ai_circuit.LATCH)

    def _trip(*_a: Any, **_k: Any) -> None:
        raise trip

    monkeypatch.setattr(ai_circuit, "record_and_check", _trip)
    resp = _client().post(
        "/api/reader/texts",
        {"source": "photo", "language": "es-MX"},
        upload_files=[IMAGE],
        expect_errors=True,
    )

    assert resp.status_int == 429 and resp.json["notice"] == trip.to_notice()


def test_transcribe_all_calls_only_unread_pages_and_refuses_an_unconfirmed_count(
    vision: _Vision,
) -> None:
    client = _client()
    text = _create_pdf(client, ["already read", *[None] * 7])
    url = f"/api/reader/texts/{text['id']}/transcribe-all"
    images = [(f"page-{i}", "p.jpg", b"\xff\xd8fake", "image/jpeg") for i in range(8)]

    estimate = client.post(url, {"estimateOnly": "true"})
    assert estimate.json == {"plannedCalls": 7} and vision.n == 0

    refused = client.post(url, upload_files=images, expect_errors=True)
    assert refused.status_int == 409 and refused.json["estimatedCalls"] == 7
    assert vision.n == 0

    ok = client.post(url, {"confirmedCalls": "7"}, upload_files=images)
    events = _events(ok)
    assert [e["data"]["index"] for e in events if e["type"] == "page_read"] == list(range(1, 8))
    assert events[-1]["type"] == "done"
    assert vision.n == 7 and all(p is not None for p in vision.plans)
    pages = client.get(f"/api/reader/texts/{text['id']}").json["text"]["pages"]
    assert pages[0]["content"] == "already read"
    assert all(p["content"] == "Page text.\n\nMore." for p in pages[1:])

    again = _events(client.post(url, {"confirmedCalls": "7"}, upload_files=images))
    assert [e["type"] for e in again] == ["done"] and vision.n == 7  # nothing left unread


def test_deleting_a_text_removes_its_pages_and_file() -> None:
    client = _client()
    first = _create_pdf(client, [None, "x"])
    assert _create_pdf(client, [None, "x"])["id"] == first["id"]  # the same file reopens it
    digest = first["pdf"]["fileHash"]
    assert text_files.path_for(digest).is_file()
    assert client.get(f"/api/reader/texts/{first['id']}/file").body == PDF_BYTES

    assert client.delete(f"/api/reader/texts/{first['id']}").json == {"success": True}

    assert not text_files.path_for(digest).exists()
    assert client.get("/api/reader/texts").json == {"texts": []}
    gone = client.get(f"/api/reader/texts/{first['id']}", expect_errors=True)
    assert gone.status_int == 404
    from anki_defs.services import session

    assert session._get_db().execute("SELECT COUNT(*) FROM text_pages").fetchone()[0] == 0
