"""OpenRouter transport: payload shape, capability guard and end-to-end routes.

No network, no keys, no spend: the httpx client inside the OpenRouter module is
replaced by one backed by ``httpx.MockTransport``, which serves recorded-shape
fixtures from ``tests/fixtures/openrouter/``.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from webtest import TestApp

from anki_defs.main import app
from anki_defs.services import ai_circuit, gateway, models, session
from anki_defs.services.providers import openrouter
from anki_defs.services.settings import save_settings

FIXTURES = Path(__file__).parent.parent / "fixtures" / "openrouter"


def _fixture(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class MockOpenRouter:
    def __init__(self, response: dict[str, Any] | None = None) -> None:
        self.requests: list[httpx.Request] = []
        self.response = response or {}

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return httpx.Response(200, json=self.response)

    def body(self, i: int = -1) -> dict[str, Any]:
        return json.loads(self.requests[i].content)


@pytest.fixture
def mock_or(monkeypatch: pytest.MonkeyPatch) -> Iterator[MockOpenRouter]:
    ai_circuit.reset()
    m = MockOpenRouter()
    client = httpx.Client(transport=httpx.MockTransport(m.handler))
    monkeypatch.setattr(openrouter, "_new_client", lambda: client)
    openrouter.reset_client()
    save_settings({"openRouterApiKey": "sk-or-test-0000"})
    yield m
    openrouter.reset_client()
    client.close()
    ai_circuit.reset()


@pytest.fixture
def web() -> TestApp:
    return TestApp(app, extra_environ={"REMOTE_ADDR": "127.0.0.1"})


# --- payload shape ---------------------------------------------------------


def test_text_payload_has_no_response_format() -> None:
    p = openrouter.build_payload("m/x", "sys", "usr", max_tokens=100)
    assert p["messages"][1] == {"role": "user", "content": "usr"}
    assert p["max_tokens"] == 100
    assert "response_format" not in p


def test_system_prompt_carries_the_cache_breakpoint() -> None:
    # Without it Gemini via OpenRouter never caches, and a cacheable prompt costs ~4x.
    p = openrouter.build_payload("m/x", "sys", "usr", max_tokens=100)
    assert p["messages"][0] == {
        "role": "system",
        "content": [{"type": "text", "text": "sys", "cache_control": {"type": "ephemeral"}}],
    }


def test_json_payload_requests_json_object() -> None:
    p = openrouter.build_payload("m/x", "sys", "usr", max_tokens=100, json_mode=True)
    assert p["response_format"] == {"type": "json_object"}


def test_vision_payload_uses_image_url_data_uri_text_first() -> None:
    p = openrouter.build_payload(
        "m/x", "sys", "look", max_tokens=16384, image_base64="AAAA", mime_type="image/png"
    )
    content = p["messages"][1]["content"]
    assert content[0] == {"type": "text", "text": "look"}  # docs: text prompt first
    assert content[1] == {
        "type": "image_url",
        "image_url": {"url": "data:image/png;base64,AAAA"},
    }


def test_parse_response_reads_authoritative_cost() -> None:
    out = openrouter.parse_response(_fixture("vision_extract.json"), "google/gemini-3.8-flash")
    assert out["usage"]["cost"] == pytest.approx(0.00123)
    assert out["usage"]["inputTokens"] == 1200 and out["usage"]["outputTokens"] == 60


def test_parse_response_without_cost_leaves_it_to_gateway() -> None:
    out = openrouter.parse_response(_fixture("translate_passage.json"), "deepseek/deepseek-v3.2")
    assert "cost" not in out["usage"]


# --- gateway: model resolution and limits ----------------------------------


def test_gateway_vision_uses_vision_model_setting_and_sends_image(
    mock_or: MockOpenRouter,
) -> None:
    mock_or.response = _fixture("vision_extract.json")
    save_settings(
        {
            "openRouterModel": "deepseek/deepseek-v3.2",
            "openRouterVisionModel": "google/gemma-4-31b-it",
        }
    )
    spec = gateway.CallSpec(
        "vision_json", "s", "u", "t", images=(gateway.ImageInput("QUJD", "image/jpeg"),)
    )
    gateway.call(spec)
    body = mock_or.body()
    assert body["model"] == "google/gemma-4-31b-it"
    assert body["response_format"] == {"type": "json_object"}
    assert body["max_tokens"] == 16384  # vision default, <= gemma's registry max
    assert body["messages"][1]["content"][1]["image_url"]["url"].endswith("base64,QUJD")


def test_gateway_clamps_max_tokens_to_registry_limit(mock_or: MockOpenRouter) -> None:
    mock_or.response = _fixture("translate_passage.json")
    save_settings({"openRouterModel": "google/gemma-4-31b-it"})
    gateway.call(gateway.CallSpec("json", "s", "u", "t", max_tokens=999_999))
    assert mock_or.body()["max_tokens"] == models.MODELS["google/gemma-4-31b-it"].max_output_tokens


def test_empty_model_setting_falls_back_to_registry_default(mock_or: MockOpenRouter) -> None:
    mock_or.response = _fixture("translate_passage.json")
    save_settings({"openRouterModel": ""})
    gateway.call(gateway.CallSpec("text", "s", "u", "t"))
    assert mock_or.body()["model"] == models.default_model("text")


# --- capability guard ------------------------------------------------------


def test_vision_with_text_only_model_is_rejected_before_breaker_and_network(
    mock_or: MockOpenRouter,
) -> None:
    save_settings({"openRouterVisionModel": "deepseek/deepseek-v3.2"})
    spec = gateway.CallSpec(
        "vision_text", "s", "u", "t", images=(gateway.ImageInput("QUJD", "image/jpeg"),)
    )
    with pytest.raises(models.ModelCapabilityError):
        gateway.call(spec)
    assert mock_or.requests == []
    assert not ai_circuit._breakers["ai"].calls
    assert session.get_usage_totals()["lifetime"]["requestCount"] == 0


def test_photo_extract_returns_400_with_actionable_message(
    mock_or: MockOpenRouter, web: TestApp
) -> None:
    save_settings({"openRouterVisionModel": "deepseek/deepseek-v3.2"})
    resp = web.post(
        "/api/photo/extract",
        upload_files=[("image", "p.png", b"\x89PNG\r\n\x1a\n", "image/png")],
        expect_errors=True,
    )
    assert resp.status_code == 400
    msg = resp.json["error"]
    assert "deepseek/deepseek-v3.2" in msg and "does not support vision" in msg
    assert "openRouterVisionModel" in msg and "Choose a vision-capable model" in msg
    assert mock_or.requests == []


def test_cloze_transcribe_unlisted_vision_model_is_400(
    mock_or: MockOpenRouter, web: TestApp
) -> None:
    save_settings({"openRouterVisionModel": "acme/mystery-vl"})
    resp = web.post(
        "/api/photo/cloze-transcribe",
        upload_files=[("image", "p.png", b"\x89PNG\r\n\x1a\n", "image/png")],
        expect_errors=True,
    )
    assert resp.status_code == 400
    assert "not in the model registry" in resp.json["error"]


# --- end to end against the mocked HTTP layer ------------------------------


def test_photo_extract_end_to_end(mock_or: MockOpenRouter, web: TestApp) -> None:
    mock_or.response = _fixture("vision_extract.json")
    resp = web.post(
        "/api/photo/extract",
        upload_files=[("image", "p.png", b"\x89PNG\r\n\x1a\n", "image/png")],
    )
    assert resp.status_code == 200
    assert [p["word"] for p in resp.json["pairs"]] == ["বাজার", "জল"]
    assert resp.json["pairs"][0]["definition"] == "market"  # article stripped
    usage = resp.json["usage"]
    assert usage["priced"] is True and usage["cost"] == pytest.approx(0.00123)

    req = mock_or.requests[0]
    assert str(req.url) == openrouter.API_URL
    assert req.headers["Authorization"] == "Bearer sk-or-test-0000"
    body = mock_or.body()
    assert body["model"] == models.default_model("vision")
    assert body["response_format"] == {"type": "json_object"}
    parts = body["messages"][1]["content"]
    assert [p["type"] for p in parts] == ["text", "image_url"]
    assert "{{" not in body["messages"][0]["content"][0]["text"]
    (row,) = session._get_db().execute("SELECT * FROM usage_log").fetchall()
    assert row["cost"] == pytest.approx(0.00123) and row["provider"] == "openrouter"


def test_text_json_route_end_to_end_prices_from_registry(
    mock_or: MockOpenRouter, web: TestApp
) -> None:
    mock_or.response = _fixture("translate_passage.json")
    resp = web.post_json(
        "/api/translate/passage",
        {  # pyright: ignore[reportArgumentType]
            "sentences": ["প্রথম বাক্য।", "দ্বিতীয় বাক্য।"],
            "passage": "প্রথম বাক্য। দ্বিতীয় বাক্য।",
            "language": "bn-IN",
        },
    )
    assert resp.status_code == 200
    assert resp.json["translations"] == ["The first sentence.", "The second sentence."]
    body = mock_or.body()
    assert body["model"] == models.default_model("text")
    assert body["response_format"] == {"type": "json_object"}
    # Thinking tokens bill as output: the registry's reasoning setting must be sent.
    default_info = models.get_model(models.default_model("text"))
    assert default_info is not None and default_info.reasoning is not None
    assert body["reasoning"] == default_info.reasoning
    usage = resp.json["usage"]
    # OpenRouter sent no cost: priced from the registry, never silently $0.
    prices = models.price_per_million(models.default_model("text"))
    assert prices is not None
    expected = (100 * prices[0] + 20 * prices[1]) / 1_000_000
    assert usage["priced"] is True and usage["cost"] == pytest.approx(expected)


def test_unlisted_text_model_runs_but_is_unpriced(mock_or: MockOpenRouter) -> None:
    mock_or.response = _fixture("translate_passage.json")
    save_settings({"openRouterModel": "acme/mystery-text"})
    res = gateway.call(gateway.CallSpec("text", "s", "u", "t"))
    assert res.priced is False and res.cost is None
    assert mock_or.body()["model"] == "acme/mystery-text"


def test_reset_during_in_flight_request_keeps_client_open_until_it_finishes(
    mock_or: MockOpenRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    in_flight, release = threading.Event(), threading.Event()

    def slow(request: httpx.Request) -> httpx.Response:
        in_flight.set()
        assert release.wait(5)
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    old = httpx.Client(transport=httpx.MockTransport(slow))
    monkeypatch.setattr(openrouter, "_new_client", lambda: old)
    openrouter.reset_client()
    outcome: dict[str, Any] = {}

    def call() -> None:
        try:
            outcome["result"] = openrouter.complete("m/x", "sys", "usr", max_tokens=10)
        except httpx.HTTPError as e:
            outcome["error"] = e

    t = threading.Thread(target=call)
    t.start()
    assert in_flight.wait(5)

    openrouter.reset_client()  # settings saved mid-request
    assert not old.is_closed

    release.set()
    t.join(5)
    assert "error" not in outcome and "result" in outcome
    assert old.is_closed
