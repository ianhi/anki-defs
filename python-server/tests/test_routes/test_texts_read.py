"""Reader Texts: the paid read job, photos and titles."""

from __future__ import annotations

from typing import Any

import pytest

from anki_defs.services import ai_circuit, gateway, text_files
from tests.helpers import sse_events

from .texts_helpers import (
    JPEG,
    JPEG2,
    _client,
    _ids,
    _paste,
    _pdf,
    _photos,
    _Vision,
)


def test_adding_photos_makes_no_ai_call_and_keeps_each_photo(vision: _Vision) -> None:
    client = _client()
    text = _photos(client, JPEG, JPEG2)

    assert vision.n == 0
    assert text["kind"] == "notes" and text["title"] == "Untitled"
    assert [(p["content"], p["origin"], p["hasImage"]) for p in text["pages"]] == [
        (None, "photo", True),
        (None, "photo", True),
    ]
    image = client.get(f"/api/reader/texts/{text['id']}/pages/{text['pages'][1]['id']}/image")
    assert image.body == JPEG2 and image.content_type == "image/jpeg"


def test_read_makes_one_call_per_unread_photo_page_under_one_plan(vision: _Vision) -> None:
    client = _client()
    text = _photos(client, JPEG, JPEG2)
    url = f"/api/reader/texts/{text['id']}/read"

    assert client.post_json(url, {"estimateOnly": True}).json == {"plannedCalls": 2}
    assert vision.n == 0
    events = sse_events(client.post_json(url, {}))

    assert vision.n == 2 and vision.plans[0] is not None and vision.plans[0] is vision.plans[1]
    read = [e["data"] for e in events if e["type"] == "page_read"]
    assert [(p["id"], p["content"], p["revision"]) for p in read] == [
        (pid, "Page text.\n\nMore.", 2) for pid in _ids(text)
    ]
    assert events[-1]["type"] == "done"
    saved = client.get(f"/api/reader/texts/{text['id']}").json["text"]
    assert [p["content"] for p in saved["pages"]] == ["Page text.\n\nMore."] * 2
    assert saved["title"] == "Page text."  # follows the first page until named

    # Nothing is unread any more: a second tap costs nothing.
    assert client.post_json(url, {"estimateOnly": True}).json == {"plannedCalls": 0}
    client.post_json(url, {})
    assert vision.n == 2


def test_read_with_page_ids_reads_only_those(vision: _Vision) -> None:
    client = _client()
    text = _photos(client, JPEG, JPEG2)
    second = text["pages"][1]["id"]
    events = sse_events(
        client.post_json(f"/api/reader/texts/{text['id']}/read", {"pageIds": [second]})
    )

    assert vision.n == 1
    assert [e["data"]["id"] for e in events if e["type"] == "page_read"] == [second]


def test_read_above_the_confirm_limit_needs_the_count_and_spends_nothing_until_then(
    vision: _Vision,
) -> None:
    client = _client()
    text = _photos(client, *[JPEG + bytes([i]) for i in range(ai_circuit.CONFIRM_ABOVE_CALLS + 1)])
    url = f"/api/reader/texts/{text['id']}/read"
    n = ai_circuit.CONFIRM_ABOVE_CALLS + 1

    refused = client.post_json(url, {}, expect_errors=True)
    low = client.post_json(url, {"confirmedCalls": n - 1}, expect_errors=True)
    assert refused.status_int == 409 and low.status_int == 409
    assert refused.json["estimatedCalls"] == n and vision.n == 0

    client.post_json(url, {"confirmedCalls": n})
    assert vision.n == n


def test_a_photo_with_no_text_stays_unread(monkeypatch: pytest.MonkeyPatch) -> None:
    blank = _Vision(text="  ")
    monkeypatch.setattr(gateway, "call", blank)
    client = _client()
    text = _photos(client, JPEG)
    events = sse_events(client.post_json(f"/api/reader/texts/{text['id']}/read", {}))

    assert [e["data"]["content"] for e in events if e["type"] == "page_read"] == [None]
    assert client.get(f"/api/reader/texts/{text['id']}").json["text"]["pages"][0]["content"] is None


def test_read_breaker_trip_is_circuit_open_and_saves_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    trip = ai_circuit.AICircuitTripped("long", 201, 200, 3600, ai_circuit.LATCH)

    def _trip(*_a: Any, **_k: Any) -> None:
        raise trip

    client = _client()
    text = _photos(client, JPEG)
    monkeypatch.setattr(ai_circuit, "record_and_check", _trip)
    events = sse_events(client.post_json(f"/api/reader/texts/{text['id']}/read", {}))

    assert [e["type"] for e in events] == ["circuit_open"]
    assert client.get(f"/api/reader/texts/{text['id']}").json["text"]["pages"][0]["content"] is None


def test_bad_photos_are_refused_before_anything_is_saved(vision: _Vision) -> None:
    client = _client()
    not_image = client.post(
        "/api/reader/texts",
        {"kind": "notes", "language": "es-MX"},
        upload_files=[
            ("image", "a.jpg", JPEG, "image/jpeg"),
            ("image", "b.txt", b"hi", "image/jpeg"),
        ],
        expect_errors=True,
    )
    none = client.post(
        "/api/reader/texts", {"kind": "notes", "language": "es-MX"}, expect_errors=True
    )

    assert not_image.status_int == 400 and none.status_int == 400
    assert client.get("/api/reader/texts").json == {"texts": []}
    assert not text_files.files_dir().exists() or not list(text_files.files_dir().iterdir())
    assert vision.n == 0


def test_a_retake_makes_the_page_unread_and_frees_the_old_photo(vision: _Vision) -> None:
    client = _client()
    text = _photos(client, JPEG)
    base = f"/api/reader/texts/{text['id']}"
    page_id = text["pages"][0]["id"]
    client.post_json(f"{base}/read", {})
    old = text_files.path_for(text_files.file_hash(JPEG), "image/jpeg")
    assert old.is_file()

    page = client.put(
        f"{base}/pages/{page_id}/image", upload_files=[("image", "r.jpg", JPEG2, "image/jpeg")]
    ).json["page"]

    assert page["content"] is None and page["revision"] == 3  # read (2), then retaken
    assert not old.exists()
    assert client.post_json(f"{base}/read", {"estimateOnly": True}).json == {"plannedCalls": 1}


def test_a_pdf_scan_page_takes_a_rendered_image_only_while_unread(vision: _Vision) -> None:
    client = _client()
    text = _pdf(client, ["read already", None])
    base = f"/api/reader/texts/{text['id']}"
    read, unread = _ids(text)
    upload = [("image", "r.jpg", JPEG, "image/jpeg")]

    assert (
        client.put(f"{base}/pages/{read}/image", upload_files=upload, expect_errors=True).status_int
        == 400
    )
    client.put(f"{base}/pages/{unread}/image", upload_files=upload)
    client.post_json(f"{base}/read", {})

    assert vision.n == 1
    assert [p["content"] for p in client.get(base).json["text"]["pages"]][
        1
    ] == "Page text.\n\nMore."


def test_a_read_photo_is_named_by_the_title_the_reader_suggests(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(gateway, "call", _Vision(text="Title: বাজারে একদিন\n\nআমি বাজারে গেলাম।"))
    client = _client()
    text = _photos(client, JPEG)
    events = sse_events(client.post_json(f"/api/reader/texts/{text['id']}/read", {}))

    page = next(e["data"] for e in events if e["type"] == "page_read")
    assert page["content"] == "আমি বাজারে গেলাম।"  # the title line is not part of the page
    assert client.get(f"/api/reader/texts/{text['id']}").json["text"]["title"] == "বাজারে একদিন"


@pytest.mark.parametrize(
    ("reply", "title", "text"),
    [
        ("Title: The market\n\nBody.", "The market", "Body."),
        ("title: **Rain**\nBody.", "Rain", "Body."),
        ("No title line here.\nBody.", None, "No title line here.\nBody."),
        ("Title:   \n\nBody.", None, "Body."),
    ],
)
def test_the_title_line_is_split_off_the_transcription(
    reply: str, title: str | None, text: str
) -> None:
    from anki_defs.services import ai

    assert ai.split_title_line(reply) == (title, text)


def test_suggest_title_is_one_cheap_call_and_saves_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    from anki_defs.services import models

    specs: list[Any] = []

    def fake(spec: Any, cancel: Any = None, plan: Any = None) -> Any:
        specs.append(spec)
        result = {"text": ' "বাজারের দিন" ', "usage": {"inputTokens": 1}}
        return type("R", (), {"as_dict": lambda self: result})()

    monkeypatch.setattr(gateway, "call", fake)
    client = _client()
    text = _paste(client, "আমি আজ সকালে বাজারে গিয়ে অনেক কিছু কিনলাম।")
    resp = client.post_json(f"/api/reader/texts/{text['id']}/title-suggestion", {})

    assert resp.json["title"] == "বাজারের দিন"
    assert len(specs) == 1 and specs[0].model == models.default_model("cheap")
    assert client.get(f"/api/reader/texts/{text['id']}").json["text"]["title"] == text["title"]


def test_suggest_title_needs_a_read_page_and_makes_no_call(vision: _Vision) -> None:
    client = _client()
    text = _photos(client, JPEG)
    resp = client.post_json(
        f"/api/reader/texts/{text['id']}/title-suggestion", {}, expect_errors=True
    )
    assert resp.status_int == 400 and vision.n == 0


def test_a_page_another_job_is_reading_is_not_paid_for_again(vision: _Vision) -> None:
    client = _client()
    text = _photos(client, JPEG)
    url = f"/api/reader/texts/{text['id']}/read"
    second: list[dict[str, Any]] = []
    first_call = vision.__call__

    def overlapping(spec: Any, cancel: Any = None, plan: Any = None) -> Any:
        if not second:  # a second job (another device) starts while the first reads the page
            second.extend(sse_events(client.post_json(url, {})))
        return first_call(spec, cancel, plan)

    vision.__class__ = type("_Overlap", (_Vision,), {"__call__": staticmethod(overlapping)})
    events = sse_events(client.post_json(url, {}))

    assert vision.n == 1
    assert [e["type"] for e in second] == ["done"]
    assert [e["type"] for e in events][-2:] == ["page_read", "done"]


def test_a_photo_retaken_while_being_read_stays_unread(vision: _Vision) -> None:
    client = _client()
    text = _photos(client, JPEG)
    page_id = text["pages"][0]["id"]
    page_url = f"/api/reader/texts/{text['id']}/pages/{page_id}/image"
    first_call = vision.__call__

    def retake_then_answer(spec: Any, cancel: Any = None, plan: Any = None) -> Any:
        client.put(page_url, upload_files=[("image", "new.jpg", JPEG2, "image/jpeg")])
        return first_call(spec, cancel, plan)

    vision.__class__ = type("_Retake", (_Vision,), {"__call__": staticmethod(retake_then_answer)})
    sse_events(client.post_json(f"/api/reader/texts/{text['id']}/read", {}))

    page = client.get(f"/api/reader/texts/{text['id']}").json["text"]["pages"][0]
    assert vision.n == 1 and page["content"] is None
    assert client.get(page_url).body == JPEG2
