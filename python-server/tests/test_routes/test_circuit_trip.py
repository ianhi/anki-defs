"""A tripped AI circuit breaker reaches the client as an actionable notice on every AI route."""

from __future__ import annotations

import json
from typing import Any, cast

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
    (
        JSON_ROUTE,
        "/api/anki/notes",
        {"deck": "d", "cardType": "mcCloze", "word": "w", "definition": "d", "example": "a **w**"},
    ),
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
    monkeypatch.setattr(anki_connect.word_cache, "refresh_for", lambda *a, **k: None)
    monkeypatch.setattr(anki_connect.word_cache, "cached_words", lambda *a, **k: set())
    monkeypatch.setattr(anki_connect.word_cache, "studied_words", lambda *a, **k: frozenset())
    monkeypatch.setattr(anki_connect.word_cache, "is_index_degraded", lambda *a, **k: False)
    monkeypatch.setattr(anki_connect, "check_migrations_for_deck", lambda *a, **k: [])

    app = Bottle()
    common.register(app, "web")
    anki.register(app, anki_connect, anki_connect.word_cache)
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


def test_refused_plan_reaches_the_client_before_any_paid_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from anki_defs.services import providers

    def boom(*_a: Any, **_k: Any) -> None:
        raise AssertionError("a refused plan must not reach the provider")

    monkeypatch.setattr(providers.openrouter, "complete", boom)
    app = Bottle()
    common.register(app, "web")
    photo.register(app, cast(Any, _NoAnki()))
    client: Any = TestApp(app, extra_environ={"REMOTE_ADDR": "127.0.0.1"})

    # Enough pairs for more chunk calls than the bulk allowance holds.
    pairs = [{"word": f"w{i}", "definition": "d"} for i in range(5 * ai_circuit.PLAN_WINDOW.limit)]
    estimate = client.post_json("/api/photo/generate", {"pairs": pairs, "estimateOnly": True})
    assert estimate.json == {"plannedCalls": ai_circuit.PLAN_WINDOW.limit}

    over: Any = {"pairs": pairs + pairs[:1], "confirmedCalls": ai_circuit.PLAN_WINDOW.limit + 1}
    resp = client.post_json("/api/photo/generate", over)
    events = [
        json.loads(line[len("data: ") :])
        for line in resp.text.splitlines()
        if line.startswith("data: ")
    ]
    [event] = [e for e in events if e["type"] == "circuit_open"]
    assert event["data"]["title"] == "That job is bigger than the AI allowance"
    assert event["data"]["advice"]


def test_model_capability_error_is_400_on_a_plain_route(monkeypatch: pytest.MonkeyPatch) -> None:
    """Not only vision routes: any route whose model lacks a capability answers 400, not 500."""
    from anki_defs.services import gateway, models

    def _reject(*_a: Any, **_k: Any) -> None:
        raise models.ModelCapabilityError("The model 'x' does not support json.")

    monkeypatch.setattr(gateway, "_check_model", _reject)
    app = Bottle()
    common.register(app, "web")
    translate.register(app)
    client: Any = TestApp(app, extra_environ={"REMOTE_ADDR": "127.0.0.1"})
    resp = client.post_json("/api/translate/passage", {"sentences": ["one"]}, expect_errors=True)
    assert resp.status_code == 400
    assert resp.json == {"error": "The model 'x' does not support json."}
