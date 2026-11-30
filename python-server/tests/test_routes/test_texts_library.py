"""Reader Texts: library rows and file cleanup."""

from __future__ import annotations

from anki_defs.services import text_files

from .texts_helpers import (
    JPEG,
    JPEG2,
    WEBM,
    _client,
    _ids,
    _pdf,
    _photos,
    _record,
    _Vision,
)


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
