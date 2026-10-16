"""OpenRouter TTS through the gateway. HTTP is mocked: no network, no spend."""

from __future__ import annotations

from collections.abc import Callable

import httpx
import pytest

from anki_defs.services import ai_circuit, gateway, session
from anki_defs.services.tts_providers import openrouter

SETTINGS = {"openRouterApiKey": "sk-test"}


@pytest.fixture(autouse=True)
def _fresh_breaker():
    ai_circuit.reset()
    yield
    ai_circuit.reset()


def _provider(
    handler: Callable[[httpx.Request], httpx.Response],
) -> openrouter.OpenRouterTtsProvider:
    p = openrouter.OpenRouterTtsProvider()
    p._client = httpx.Client(transport=httpx.MockTransport(handler))
    return p


def _rows():
    return session._get_db().execute("SELECT * FROM usage_log ORDER BY id").fetchall()


def test_synthesis_is_metered_with_estimated_cost() -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200, content=b"mp3", headers={"content-type": "audio/mpeg"})

    audio = gateway.synthesize_speech(_provider(handler), "বাড়ি", "bn-IN", SETTINGS, "sarah")
    assert audio == b"mp3"
    assert seen[0].headers["authorization"] == "Bearer sk-test"
    assert b'"elevenlabs/eleven-v4-turbo"' in seen[0].content  # default model
    (row,) = _rows()
    assert (row["meter"], row["provider"], row["model"], row["priced"]) == (
        "tts",
        "openrouter",
        "elevenlabs/eleven-v4-turbo",
        1,
    )
    assert row["cost"] == pytest.approx(5 * 0.00002)  # len("বাড়ি") == 5 code points


def test_http_error_surfaces_and_records_no_cost() -> None:
    p = _provider(lambda _r: httpx.Response(402, json={"error": "no credits"}))
    with pytest.raises(httpx.HTTPStatusError):
        gateway.synthesize_speech(p, "hello", "en-US", SETTINGS, "sarah")
    assert _rows() == []
