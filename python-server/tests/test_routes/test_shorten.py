"""Re-making a card's shortened sentence: one paid call per tap, never a retry."""

from __future__ import annotations

from typing import Any, cast

import pytest
from bottle import Bottle
from webtest import TestApp

from anki_defs.services import ai
from anki_defs.services.routes import chat, common

SENTENCE = "চাবিটির গায়ে কোনো চিহ্ন ছিল না, কিন্তু সেটি দেখে তার মনে ছেলেবেলার এক গোপন **স্মৃতি** জেগে উঠল।"
BODY = {"sentence": SENTENCE, "word": "স্মৃতি"}


@pytest.fixture
def client() -> Any:
    app = Bottle()
    common.register(app, "web")
    chat.register(app, cast(Any, None))
    return TestApp(app, extra_environ={"REMOTE_ADDR": "127.0.0.1"})


def _reply(monkeypatch: pytest.MonkeyPatch, text: str) -> list[str]:
    calls: list[str] = []

    def fake_json(system: str, user: str, **_kw: Any) -> dict[str, Any]:
        calls.append(user)
        return {"text": text, "usage": None}

    monkeypatch.setattr(ai, "get_json_completion", fake_json)
    return calls


def test_unusable_answer_is_one_call_and_a_422(
    client: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Lost the bold word: rejected, and not retried (a heal would be a second paid call).
    calls = _reply(
        monkeypatch,
        '{"shortenedSentence": "তার মনে স্মৃতি জেগে উঠল।", "shortenedTranslation": "A memory."}',
    )
    resp = client.post_json("/api/chat/shorten", BODY, expect_errors=True)
    assert resp.status_int == 422
    assert len(calls) == 1


def test_oversized_input_is_rejected_before_any_call(
    client: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _reply(monkeypatch, "{}")
    resp = client.post_json(
        "/api/chat/shorten", {**BODY, "note": "x" * 301}, expect_errors=True
    )
    assert resp.status_int == 400
    assert calls == []
