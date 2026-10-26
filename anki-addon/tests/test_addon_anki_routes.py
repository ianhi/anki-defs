"""Anki routes served by the add-on, driven through the real app with a stubbed collection."""

import json
import types

import aqt
import pytest
from anki_defs._services import ai
from anki_defs.handlers import register_routes
from anki_defs.server.app import app
from webtest import TestApp

HEADERS = {"Host": "localhost:28735"}


@pytest.fixture
def client():
    register_routes()
    return TestApp(app, extra_environ={"REMOTE_ADDR": "127.0.0.1"})


def test_missing_note_is_404_with_exact_body(client, monkeypatch):
    no_rows = types.SimpleNamespace(all=lambda sql: [])
    monkeypatch.setattr(aqt.mw, "col", types.SimpleNamespace(db=no_rows))

    resp = client.get("/api/anki/notes/123", headers=HEADERS, expect_errors=True)

    assert resp.status_int == 404
    assert resp.json == {"error": "Note not found"}


class FakeCol:
    """Just enough of ``mw.col`` for note searches: two notes, one studied before the other."""

    NOTES = {  # id -> (note type id, joined fields)
        11: (1, "Perro\x1fdog"),
        12: (1, "gato\x1fcat"),
        13: (2, "casa"),
    }
    STUDIED = [12, 13, 11]
    RECENT = [13]

    def __init__(self):
        self.queries = []
        self.models = types.SimpleNamespace(
            get=lambda mid: {"name": "Vocab", "flds": [{"name": "Word"}, {"name": "English"}]}
            if mid == 1
            else {"name": "Basic", "flds": [{"name": "Front"}]}
        )
        self.db = types.SimpleNamespace(all=self._all)

    def find_notes(self, query):
        self.queries.append(query)
        if "rated:7" in query:
            return list(self.RECENT)
        return list(self.STUDIED) if "-is:new" in query else list(self.NOTES)

    def _all(self, sql):
        ids = [int(i) for i in sql.split("(")[1].rstrip(")").split(",")]
        return [(i, mid, " studied ", flds) for i in sorted(ids) for mid, flds in [self.NOTES[i]]]


def test_known_words_are_deduped_headwords_recent_first(monkeypatch):
    from anki_defs.services import anki_service

    col = FakeCol()
    monkeypatch.setattr(aqt.mw, "col", col)

    assert anki_service.engine.known_words("Spanish").headwords == ["casa", "gato", "Perro"]
    assert all("-is:new" in q for q in col.queries)
    assert "rated:7" in col.queries[0]


def test_comprehensibility_works_in_the_addon_from_its_own_word_cache(client, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("every form is cached: no AI call")

    monkeypatch.setattr(ai, "lemmatize_batch", forbidden)
    monkeypatch.setattr(aqt.mw, "col", FakeCol())

    resp = client.post_json(
        "/api/anki/comprehensibility",
        {"forms": [{"surface": "gato"}, {"surface": "casa"}], "deck": "Spanish"},
        headers=HEADERS,
    )

    events = [json.loads(line[6:]) for line in resp.text.splitlines() if line.startswith("data: ")]
    done = events[-1]
    assert done["type"] == "done"
    assert done["data"]["knownCount"] == 2 and done["data"]["unknownSurfaces"] == []
