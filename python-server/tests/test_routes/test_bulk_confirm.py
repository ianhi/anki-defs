"""The server, not just the client, refuses a bulk paid job nobody confirmed."""

from __future__ import annotations

from typing import Any

import pytest
from bottle import Bottle
from webtest import TestApp

from anki_defs.services import ai, ai_circuit, language_resolver, prompt_builder
from anki_defs.services.routes import common, pdf, photo


class _NoAnki:
    def search_word(self, word: str, deck_name: str) -> None:
        return None


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> tuple[TestApp, list[int]]:
    calls: list[int] = []

    def fake_json(*_a: Any, **_k: Any) -> dict[str, Any]:
        calls.append(1)
        return {"text": "[]", "usage": None}

    monkeypatch.setattr(ai, "get_json_completion", fake_json)
    monkeypatch.setattr(language_resolver, "get_language_for_deck", lambda d: {"code": "es"})
    monkeypatch.setattr(prompt_builder, "build_photo_generate_prompt", lambda *a, **k: ("s", "u"))
    monkeypatch.setattr(
        prompt_builder, "build_pdf_vocab_extract_prompt", lambda *a, **k: ("s", "u")
    )
    monkeypatch.setattr(photo, "get_settings", lambda: {"defaultDeck": "d"})
    monkeypatch.setattr(pdf, "get_settings", lambda: {"defaultDeck": "d"})
    app = Bottle()
    common.register(app, "web")
    photo.register(app, _NoAnki())  # type: ignore[arg-type]
    pdf.register(app, _NoAnki())  # type: ignore[arg-type]
    return TestApp(app, extra_environ={"REMOTE_ADDR": "127.0.0.1"}), calls


def _photo(n_chunks: int, **extra: Any) -> Any:
    pairs = [{"word": f"w{i}", "definition": "d"} for i in range(5 * n_chunks)]
    return {"pairs": pairs, "deck": "d", **extra}


def _pdf(lines: int, **extra: Any) -> Any:
    text = "\n".join(f"w{i} - d{i}" for i in range(lines))
    return {
        "primary": {"id": "a", "contentType": "vocab", "heading": "h", "text": text},
        "supporting": [],
        "tags": [],
        "deck": "d",
        **extra,
    }


def _pdf_body(body: dict[str, Any], **extra: Any) -> Any:
    return {**body, **extra}


BIG = ai_circuit.CONFIRM_ABOVE_CALLS + 1  # chunks just over the threshold


def test_photo_generate_refuses_unconfirmed_bulk_job_without_any_call(
    client: tuple[TestApp, list[int]],
) -> None:
    app, calls = client
    r = app.post_json("/api/photo/generate", _photo(BIG), expect_errors=True)
    assert r.status_int == 409
    assert r.json["estimatedCalls"] == BIG and r.json["error"]
    assert calls == []


def test_photo_generate_refuses_when_confirmation_is_below_estimate(
    client: tuple[TestApp, list[int]],
) -> None:
    app, calls = client
    r = app.post_json(
        "/api/photo/generate", _photo(BIG, confirmedCalls=BIG - 1), expect_errors=True
    )
    assert r.status_int == 409 and r.json["estimatedCalls"] == BIG
    assert calls == []


def test_photo_generate_runs_with_sufficient_confirmation(
    client: tuple[TestApp, list[int]],
) -> None:
    app, calls = client
    r = app.post_json("/api/photo/generate", _photo(BIG, confirmedCalls=BIG))
    assert r.status_int == 200
    assert len(calls) == BIG


def test_photo_generate_below_threshold_needs_no_confirmation(
    client: tuple[TestApp, list[int]],
) -> None:
    app, calls = client
    assert app.post_json("/api/photo/generate", _photo(1)).status_int == 200
    assert len(calls) == 1


def test_pdf_extract_refuses_unconfirmed_and_under_confirmed_jobs(
    client: tuple[TestApp, list[int]],
) -> None:
    app, calls = client
    body = _pdf(12 * 6)  # 1 + 6 calls
    est = app.post_json("/api/pdf/extract", _pdf_body(body, estimateOnly=True)).json["plannedCalls"]
    assert est > ai_circuit.CONFIRM_ABOVE_CALLS
    r = app.post_json("/api/pdf/extract", body, expect_errors=True)
    assert r.status_int == 409 and r.json["estimatedCalls"] == est
    over = _pdf_body(body, confirmedCalls=est - 1)
    r = app.post_json("/api/pdf/extract", over, expect_errors=True)
    assert r.status_int == 409
    assert calls == []


def test_pdf_extract_runs_with_sufficient_confirmation(
    client: tuple[TestApp, list[int]],
) -> None:
    app, calls = client
    body = _pdf(12 * 6)
    est = app.post_json("/api/pdf/extract", _pdf_body(body, estimateOnly=True)).json["plannedCalls"]
    assert app.post_json("/api/pdf/extract", _pdf_body(body, confirmedCalls=est)).status_int == 200
    assert calls  # reached the (stubbed) provider
