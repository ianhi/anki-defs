"""Reader Texts: recordings link to pages and survive page deletes."""

from __future__ import annotations

from .texts_helpers import (
    WEBM,
    _client,
    _ids,
    _paste,
    _record,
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
