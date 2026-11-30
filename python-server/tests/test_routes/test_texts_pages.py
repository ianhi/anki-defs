"""Reader Texts: page edits keep ids and order; marks and saved translations."""

from __future__ import annotations

import pytest

from anki_defs.services import texts_store

from .texts_helpers import (
    _client,
    _ids,
    _paste,
    _pdf,
)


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


def test_a_saved_translation_shows_until_the_page_changes() -> None:
    client = _client()
    text = _paste(client, "Hola. Adiós.")
    base = f"/api/reader/texts/{text['id']}"
    page_id = text["pages"][0]["id"]
    english = {"sentences": ["Hola.", "Adiós."], "translations": ["Hi.", "Bye."]}

    url = f"{base}/pages/{page_id}/translation"
    saved = client.put_json(url, {**english, "revision": 1}).json["page"]
    assert saved["translation"] == english
    assert client.get(base).json["text"]["pages"][0]["translation"] == english

    edited = client.patch_json(f"{base}/pages/{page_id}", {"content": "Otra cosa."}).json["page"]
    assert edited["translation"] is None  # the English of the old text is never shown

    # English made from the old text arriving after the edit is refused, not shown.
    late = client.put_json(url, {**english, "revision": 1}, expect_errors=True)
    assert late.status_int == 409
    assert client.get(base).json["text"]["pages"][0]["translation"] is None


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
