"""A failing bulk job stops spending and persists nothing it made up."""

from __future__ import annotations

from typing import Any

import pytest
from bottle import Bottle
from webtest import TestApp

from anki_defs.services import ai, ai_circuit, language_resolver, lemma_index, prompt_builder
from anki_defs.services.routes import common, photo


class _NoAnki:
    def search_word(self, word: str, deck_name: str) -> None:
        return None


def test_photo_generate_stops_scheduling_chunks_after_a_worker_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[int] = []

    def boom(*_a: Any, **_k: Any) -> Any:
        calls.append(1)
        raise RuntimeError("provider down")

    monkeypatch.setattr(ai, "get_json_completion", boom)
    monkeypatch.setattr(language_resolver, "get_language_for_deck", lambda d: {"code": "es"})
    monkeypatch.setattr(prompt_builder, "build_photo_generate_prompt", lambda *a, **k: ("s", "u"))
    monkeypatch.setattr(photo, "get_settings", lambda: {"defaultDeck": "d"})
    app = Bottle()
    common.register(app, "web")
    photo.register(app, _NoAnki())  # type: ignore[arg-type]
    pairs = [{"word": f"w{i}", "definition": "d"} for i in range(5 * 12)]  # 12 chunks
    body: Any = {"pairs": pairs, "deck": "d", "confirmedCalls": 12}
    TestApp(app, extra_environ={"REMOTE_ADDR": "127.0.0.1"}).post_json("/api/photo/generate", body)
    assert len(calls) <= ai_circuit.BULK_WORKERS  # only the chunks already running


def test_unparseable_lemmatization_persists_no_identity_map(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lemma_index._index.clear()
    lemma_index._failed_at.clear()
    persisted: list[Any] = []
    monkeypatch.setattr(lemma_index, "add_lemmas_to_db_cache", lambda d, m: persisted.append(m))
    monkeypatch.setattr(
        ai, "get_json_completion", lambda *a, **k: {"text": "not json", "usage": None}
    )
    new = lemma_index.lemmatize_new_surfaces("D", {"a", "b"}, None)
    assert new == {} and persisted == []
    assert lemma_index.lemmas_of("bn-IN", ["a", "b"]) == set()
    assert lemma_index.is_degraded("D")
