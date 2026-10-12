"""A tripped AI circuit breaker reaches the client as an actionable notice on every AI route."""

from __future__ import annotations

import json
from typing import Any

import pytest
from bottle import Bottle
from webtest import TestApp

from anki_defs.services import ai_circuit, anki_connect
from anki_defs.services.routes import anki, chat, common, pdf, photo, translate

STREAM = "stream"
JSON_ROUTE = "json"
MULTIPART = "multipart"

# (kind, path, minimal valid request body). Every route that can reach the gateway.
AI_ROUTES = [
    (STREAM, "/api/chat/stream", {"newMessage": "word"}),
    (STREAM, "/api/photo/generate", {"pairs": [{"word": "a", "definition": "b"}]}),
    (STREAM, "/api/pdf/extract", {"primary": {"contentType": "vocab", "text": "a - b"}}),
    (STREAM, "/api/anki/comprehensibility", {"forms": [{"surface": "word"}]}),
    (JSON_ROUTE, "/api/chat/distractors", {"word": "w", "sentence": "s", "definition": "d"}),
    (JSON_ROUTE, "/api/chat/lemmatize-batch", {"forms": [{"surface": "word"}]}),
    (JSON_ROUTE, "/api/chat/relemmatize", {"word": "word"}),
    (JSON_ROUTE, "/api/photo/cloze-extract", {"transcription": "text"}),
    (JSON_ROUTE, "/api/pdf/scout", {"sections": [{"id": "s1", "heading": "h", "text": "t"}]}),
    (JSON_ROUTE, "/api/translate/passage", {"sentences": ["one"]}),
    (JSON_ROUTE, "/api/anki/merge-templates", {"current": "a", "proposed": "b"}),
    (MULTIPART, "/api/photo/extract", None),
    (MULTIPART, "/api/photo/cloze-transcribe", None),
]


class _NoAnki:
    def search_word(self, word: str, deck_name: str) -> None:
        return None


@pytest.fixture
def tripped_client(monkeypatch: pytest.MonkeyPatch) -> TestApp:
    trip = ai_circuit.AICircuitTripped("long", 201, 200, 3600, ai_circuit.LATCH)

    def _trip(*_a: Any, **_k: Any) -> None:
        raise trip

    monkeypatch.setattr(ai_circuit, "record_and_check", _trip)
    # Comprehensibility reads the Anki word cache over HTTP; keep it offline.
    monkeypatch.setattr(anki_connect, "refresh_word_cache_for", lambda *a, **k: None)
    monkeypatch.setattr(anki_connect, "get_cached_words", lambda *a, **k: set())
    monkeypatch.setattr(anki_connect, "is_lemma_index_degraded", lambda *a, **k: False)

    app = Bottle()
    common.register(app, "web")
    anki.register(app, anki_connect)
    for module in (chat, pdf, photo):
        module.register(app, _NoAnki())
    translate.register(app)
    return TestApp(app, extra_environ={"REMOTE_ADDR": "127.0.0.1"})


@pytest.mark.parametrize(("kind", "path", "body"), AI_ROUTES, ids=[r[1] for r in AI_ROUTES])
def test_tripped_breaker_surfaces_notice(
    tripped_client: TestApp, kind: str, path: str, body: Any
) -> None:
    notice = ai_circuit.AICircuitTripped("long", 201, 200, 3600, ai_circuit.LATCH).to_notice()

    if kind == STREAM:
        resp = tripped_client.post_json(path, body, expect_errors=True)
        events = [
            json.loads(line[len("data: ") :])
            for line in resp.text.splitlines()
            if line.startswith("data: ")
        ]
        assert [e for e in events if e["type"] == "circuit_open"] == [
            {"type": "circuit_open", "data": notice}
        ]
        assert not [e for e in events if e["type"] == "error"]
        return

    if kind == MULTIPART:
        resp = tripped_client.post(
            path,
            upload_files=[("image", "p.png", b"\x89PNG\r\n")],
            expect_errors=True,
        )
    else:
        resp = tripped_client.post_json(path, body, expect_errors=True)
    assert resp.status_code == 429
    assert resp.json["notice"] == notice
