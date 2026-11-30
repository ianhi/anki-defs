"""Reader Texts: one paid route (read), photos kept, pages stable, files never orphaned or lost."""

from __future__ import annotations

import json
from typing import Any

import pytest
from bottle import Bottle
from webtest import TestApp

from anki_defs.services import ai_circuit, gateway, text_files, texts_store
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


@pytest.fixture
def vision(monkeypatch: pytest.MonkeyPatch) -> _Vision:
    fake = _Vision()
    monkeypatch.setattr(gateway, "call", fake)
    return fake


def _events(resp: Any) -> list[dict[str, Any]]:
    return [
        json.loads(line[len("data: ") :])
        for line in resp.text.splitlines()
        if line.startswith("data: ")
    ]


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


# --- Paid calls ---------------------------------------------------------------------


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
    events = _events(client.post_json(url, {}))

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
    events = _events(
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
    events = _events(client.post_json(f"/api/reader/texts/{text['id']}/read", {}))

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
    events = _events(client.post_json(f"/api/reader/texts/{text['id']}/read", {}))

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


# --- Pages ------------------------------------------------------------------------


def test_pages_add_after_move_and_keep_their_ids() -> None:
    client = _client()
    text = _paste(client, "uno")
    base = f"/api/reader/texts/{text['id']}"
    (first,) = _ids(text)

    added = client.post_json(f"{base}/pages", {"contents": ["tres"]}).json["pages"]
    middle = client.post_json(f"{base}/pages", {"contents": ["dos"], "after": first}).json["pages"]
    front = client.post_json(f"{base}/pages", {"contents": ["cero"], "after": None}).json["pages"]
    contents = [p["content"] for p in client.get(base).json["text"]["pages"]]
    assert contents == ["cero", "uno", "dos", "tres"]

    moved = client.patch_json(f"{base}/pages/{front[0]['id']}", {"after": added[0]["id"]})
    assert moved.json["page"]["id"] == front[0]["id"]
    pages = client.get(base).json["text"]["pages"]
    assert [p["content"] for p in pages] == ["uno", "dos", "tres", "cero"]
    assert [p["id"] for p in pages] == [first, middle[0]["id"], added[0]["id"], front[0]["id"]]


def test_many_inserts_in_one_gap_keep_the_order() -> None:
    client = _client()
    text = _paste(client, "a")
    base = f"/api/reader/texts/{text['id']}"
    first = text["pages"][0]["id"]
    client.post_json(f"{base}/pages", {"contents": ["z"]})
    for i in range(60):  # halves the same gap each time, past float precision
        client.post_json(f"{base}/pages", {"contents": [f"m{i:02d}"], "after": first})

    contents = [p["content"] for p in client.get(base).json["text"]["pages"]]
    assert contents == ["a", *[f"m{i:02d}" for i in reversed(range(60))], "z"]


def test_editing_a_page_bumps_its_revision_and_a_named_title_stays() -> None:
    client = _client()
    text = _paste(client, "Primera\nmás")
    base = f"/api/reader/texts/{text['id']}"
    page = text["pages"][0]
    assert text["title"] == "Primera" and page["revision"] == 1

    edited = client.patch_json(f"{base}/pages/{page['id']}", {"content": "Otra cosa"}).json["page"]
    assert edited["revision"] == 2 and client.get(base).json["text"]["title"] == "Otra cosa"

    client.patch_json(base, {"title": "Mi libro"})
    client.patch_json(f"{base}/pages/{page['id']}", {"content": "Tercera"})
    assert client.get(base).json["text"]["title"] == "Mi libro"


def test_a_text_keeps_its_last_page() -> None:
    client = _client()
    text = _paste(client)
    resp = client.delete(
        f"/api/reader/texts/{text['id']}/pages/{text['pages'][0]['id']}", expect_errors=True
    )
    assert resp.status_int == 400
    assert len(client.get(f"/api/reader/texts/{text['id']}").json["text"]["pages"]) == 1


def test_pdf_and_story_pages_cannot_be_added_edited_moved_or_deleted() -> None:
    client = _client()
    text = _pdf(client, ["uno", "dos"])
    base = f"/api/reader/texts/{text['id']}"
    a, b = _ids(text)

    for resp in (
        client.post_json(f"{base}/pages", {"contents": ["x"]}, expect_errors=True),
        client.patch_json(f"{base}/pages/{a}", {"content": "x"}, expect_errors=True),
        client.patch_json(f"{base}/pages/{a}", {"after": b}, expect_errors=True),
        client.delete(f"{base}/pages/{a}", expect_errors=True),
    ):
        assert resp.status_int == 400
    assert [p["content"] for p in client.get(base).json["text"]["pages"]] == ["uno", "dos"]


def test_a_page_of_another_text_is_refused() -> None:
    client = _client()
    one, other = _paste(client), _paste(client)
    resp = client.post_json(
        f"/api/reader/texts/{one['id']}/pages",
        {"contents": ["x"], "after": other["pages"][0]["id"]},
        expect_errors=True,
    )
    assert resp.status_int == 400
    gone = client.patch_json(
        f"/api/reader/texts/{one['id']}/pages/{other['pages'][0]['id']}",
        {"content": "x"},
        expect_errors=True,
    )
    assert gone.status_int == 404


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


# --- Marks ------------------------------------------------------------------------


def test_marks_only_upgrade_and_are_lowercased() -> None:
    client = _client()
    text = _paste(client)
    url = f"/api/reader/texts/{text['id']}/marks"

    assert client.put_json(url, {"surface": " Mundo ", "state": "lookedUp"}).json["mark"] == {
        "surface": "mundo",
        "state": "lookedUp",
    }
    client.put_json(url, {"surface": "mundo", "state": "added"})
    again = client.put_json(url, {"surface": "MUNDO", "state": "lookedUp"}).json["mark"]

    assert again["state"] == "added"
    assert client.get(f"/api/reader/texts/{text['id']}").json["text"]["marks"] == [
        {"surface": "mundo", "state": "added"}
    ]


# --- Recordings -------------------------------------------------------------------


def _record(client: Any, text: dict[str, Any], page_ids: list[str], audio: bytes = WEBM) -> Any:
    return client.post(
        f"/api/reader/texts/{text['id']}/recordings",
        {"kind": "native", "label": "Rina", "durationMs": "61000", "pageIds": json.dumps(page_ids)},
        upload_files=[("audio", "rec.webm", audio, "audio/webm")],
        expect_errors=True,
    )


def test_a_recording_covers_only_the_pages_it_names() -> None:
    client = _client()
    text = _paste(client, "uno")
    base = f"/api/reader/texts/{text['id']}"
    client.post_json(f"{base}/pages", {"contents": ["dos"]})
    covered = _ids(client.get(base).json["text"])
    rec = _record(client, text, covered).json["recording"]
    client.post_json(f"{base}/pages", {"contents": ["tres"]})  # added after recording

    saved = client.get(base).json["text"]
    assert [s["pageId"] for s in saved["recordings"][0]["segments"]] == covered
    assert rec["mime"] == "audio/webm" and rec["label"] == "Rina" and rec["durationMs"] == 61000
    audio = client.get(f"{base}/recordings/{rec['id']}")
    assert audio.body == WEBM and audio.content_type == "audio/webm"


def test_relinking_keeps_the_revision_a_page_was_recorded_at() -> None:
    client = _client()
    text = _paste(client, "uno")
    base = f"/api/reader/texts/{text['id']}"
    page_id = text["pages"][0]["id"]
    rec = _record(client, text, [page_id]).json["recording"]
    client.patch_json(f"{base}/pages/{page_id}", {"content": "uno, editado"})
    (new_page,) = client.post_json(f"{base}/pages", {"contents": ["dos"]}).json["pages"]

    updated = client.patch_json(
        f"{base}/recordings/{rec['id']}",
        {
            "segments": [
                {"pageId": page_id, "startMs": 0},
                {"pageId": new_page["id"], "startMs": 30500},
            ]
        },
    ).json["recording"]

    assert updated["segments"] == [
        {"pageId": page_id, "pageRevision": 1, "startMs": 0},  # recorded before the edit
        {"pageId": new_page["id"], "pageRevision": 1, "startMs": 30500},
    ]


def test_deleting_a_page_keeps_the_recording_and_its_audio() -> None:
    client = _client()
    text = _paste(client, "uno")
    base = f"/api/reader/texts/{text['id']}"
    (second,) = client.post_json(f"{base}/pages", {"contents": ["dos"]}).json["pages"]
    rec = _record(client, text, [second["id"]]).json["recording"]

    client.delete(f"{base}/pages/{second['id']}")

    saved = client.get(base).json["text"]
    assert saved["recordings"][0]["id"] == rec["id"] and saved["recordings"][0]["segments"] == []
    assert client.get(f"{base}/recordings/{rec['id']}").body == WEBM


def test_a_non_audio_upload_or_tts_kind_is_refused() -> None:
    client = _client()
    text = _paste(client)
    assert _record(client, text, [], audio=b"not audio").status_int == 400
    tts = client.post(
        f"/api/reader/texts/{text['id']}/recordings",
        {"kind": "tts", "durationMs": "1"},
        upload_files=[("audio", "a.webm", WEBM, "audio/webm")],
        expect_errors=True,
    )
    assert (
        tts.status_int == 400
        and client.get(f"/api/reader/texts/{text['id']}").json["text"]["recordings"] == []
    )


# --- Files and deletion ------------------------------------------------------------


def test_deleting_a_text_removes_its_files_but_not_ones_another_text_uses() -> None:
    client = _client()
    one = _photos(client, JPEG, JPEG2)
    other = _photos(client, JPEG)  # same photo bytes: one stored file
    _record(client, one, _ids(one))
    shared = text_files.path_for(text_files.file_hash(JPEG), "image/jpeg")
    own = text_files.path_for(text_files.file_hash(JPEG2), "image/jpeg")
    audio = text_files.path_for(text_files.file_hash(WEBM), "audio/webm")

    client.delete(f"/api/reader/texts/{one['id']}")

    assert shared.is_file() and not own.exists() and not audio.exists()
    assert [t["id"] for t in client.get("/api/reader/texts").json["texts"]] == [other["id"]]


def test_deleting_a_pdf_text_removes_the_pdf() -> None:
    client = _client()
    text = _pdf(client, ["a"])
    path = text_files.path_for(text["pdf"]["fileHash"], "application/pdf")
    assert path.is_file()
    client.delete(f"/api/reader/texts/{text['id']}")
    assert not path.exists()


def test_the_same_pdf_in_the_same_language_is_one_text() -> None:
    client = _client()
    first = _pdf(client, ["a"])
    again = _pdf(client, ["a"])
    assert again["id"] == first["id"]
    assert len(client.get("/api/reader/texts").json["texts"]) == 1


def test_library_rows_count_pages_read_and_recordings(vision: _Vision) -> None:
    client = _client()
    text = _photos(client, JPEG, JPEG2)
    client.post_json(f"/api/reader/texts/{text['id']}/read", {"pageIds": [text["pages"][0]["id"]]})
    _record(client, text, [])
    (row,) = client.get("/api/reader/texts").json["texts"]
    assert (row["kind"], row["pageCount"], row["readPages"], row["recordingCount"]) == (
        "notes",
        2,
        1,
        1,
    )


def test_kind_rules_cover_every_kind() -> None:
    assert set(texts_store.KIND_RULES) == {"notes", "pdf", "story"}
    rules = {frozenset(r) for r in texts_store.KIND_RULES.values()}
    assert rules == {
        frozenset(
            {"addPages", "editPages", "movePages", "deletePages", "retakePhotos", "scanPages"}
        )
    }


# --- Titles ---------------------------------------------------------------------------


def test_a_read_photo_is_named_by_the_title_the_reader_suggests(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(gateway, "call", _Vision(text="Title: বাজারে একদিন\n\nআমি বাজারে গেলাম।"))
    client = _client()
    text = _photos(client, JPEG)
    events = _events(client.post_json(f"/api/reader/texts/{text['id']}/read", {}))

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


@pytest.mark.parametrize(
    ("content", "title"),
    [
        ("Chapter one\nIt was a long day.", "Chapter one"),
        (
            "It was a very long day at the market and everyone was tired.",
            "It was a…",
        ),
        ("   \n", "Untitled"),
    ],
)
def test_a_pasted_text_gets_a_short_title_never_a_long_sentence(content: str, title: str) -> None:
    assert texts_store.auto_title(content) == title


def test_a_saved_translation_shows_until_the_page_changes() -> None:
    client = _client()
    text = _paste(client, "Hola. Adiós.")
    base = f"/api/reader/texts/{text['id']}"
    page_id = text["pages"][0]["id"]
    english = {"sentences": ["Hola.", "Adiós."], "translations": ["Hi.", "Bye."]}

    saved = client.put_json(f"{base}/pages/{page_id}/translation", english).json["page"]
    assert saved["translation"] == english
    assert client.get(base).json["text"]["pages"][0]["translation"] == english

    edited = client.patch_json(f"{base}/pages/{page_id}", {"content": "Otra cosa."}).json["page"]
    assert edited["translation"] is None  # the English of the old text is never shown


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
