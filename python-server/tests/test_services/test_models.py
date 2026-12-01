"""Model registry: parsing, defaults, pricing fallback and the capability guard."""

from __future__ import annotations

import json

import pytest

from anki_defs.config import DATA_DIR
from anki_defs.services import models
from anki_defs.services._utils import price_tokens
from anki_defs.services.models import ModelCapabilityError


def test_registry_parses_and_ids_unique() -> None:
    raw = json.loads((DATA_DIR / "models.json").read_text(encoding="utf-8"))
    assert len(models.MODELS) == len(raw["models"])
    for m in models.MODELS.values():
        assert m.capabilities and m.capabilities <= {"text", "json", "vision"}
        assert m.max_output_tokens > 0


def test_default_models_exist_with_needed_capability() -> None:
    text = models.get_model(models.default_model("text"))
    vision = models.get_model(models.default_model("vision"))
    assert text is not None and {"text", "json"} <= text.capabilities
    assert vision is not None and {"text", "json", "vision"} <= vision.capabilities


def test_bad_default_rejected() -> None:
    raw = json.loads((DATA_DIR / "models.json").read_text(encoding="utf-8"))
    raw["defaults"]["vision"] = "deepseek/deepseek-v3.2"  # text-only
    with pytest.raises(ValueError, match="lacks vision"):
        models.parse_registry(raw)


def test_price_tokens_from_registry() -> None:
    cost = price_tokens("google/gemma-4-31b-it", 1_000_000, 1_000_000)
    assert cost == pytest.approx(0.09 + 0.34)
    assert price_tokens("google/gemma-4-31b-it:free", 10, 10) == 0.0


def test_price_tokens_unknown_model_is_none_not_zero() -> None:
    assert price_tokens("nobody/unknown-model", 1000, 1000) is None


def test_null_pricing_is_unpriced() -> None:
    raw = {
        "defaults": {"text": "a/b", "vision": "a/b"},
        "models": [
            {
                "id": "a/b",
                "name": "B",
                "capabilities": ["text", "json", "vision"],
                "maxOutputTokens": 10,
                "pricing": None,
            },
        ],
    }
    parsed, _ = models.parse_registry(raw)
    assert parsed["a/b"].input_price is None


def test_vision_guard_rejects_text_only_model() -> None:
    with pytest.raises(ModelCapabilityError, match="does not support vision"):
        models.check_capability("deepseek/deepseek-v3.2", "vision", "openRouterVisionModel")


def test_vision_guard_rejects_unlisted_model() -> None:
    with pytest.raises(ModelCapabilityError, match="not in the model registry"):
        models.check_capability("acme/mystery", "vision", "openRouterVisionModel")


def test_text_accepts_unlisted_model_and_vision_accepts_default() -> None:
    models.check_capability("acme/mystery", "text", "openRouterModel")
    models.check_capability("acme/mystery", "json", "openRouterModel")
    models.check_capability(models.default_model("vision"), "vision", "openRouterVisionModel")


def test_settings_defaults_match_registry_defaults() -> None:
    defaults = json.loads((DATA_DIR.parent / "defaults" / "settings.json").read_text("utf-8"))
    assert defaults["openRouterModel"] == models.default_model("text")
    assert defaults["openRouterVisionModel"] == models.default_model("vision")


def test_live_prices_come_from_openrouter_and_override_the_registry(monkeypatch):
    """Prices shown before a call follow OpenRouter's list (per token -> per million)."""
    import httpx

    from anki_defs.services import gateway, models
    from anki_defs.services.providers import openrouter

    body = {
        "data": [
            {
                "id": "deepseek/deepseek-v3.2",
                "pricing": {"prompt": "0.00000028", "completion": "0.00000042"},
            },
            {"id": "openrouter/auto", "pricing": {"prompt": "-1", "completion": "-1"}},
            {"id": "no/pricing"},
        ]
    }
    transport = httpx.MockTransport(lambda r: httpx.Response(200, json=body))
    real_client = httpx.Client
    monkeypatch.setattr(
        openrouter.httpx, "Client", lambda **kw: real_client(transport=transport, **kw)
    )
    monkeypatch.setattr(models, "_live_prices", {})
    monkeypatch.setattr(models, "_live_prices_at", None)
    monkeypatch.setattr(gateway, "_prices_tried_at", 0.0)

    gateway.refresh_model_prices_if_stale()
    live = models.price_per_million("deepseek/deepseek-v3.2")
    assert live is not None
    assert live == pytest.approx((0.28, 0.42))
    # Models OpenRouter didn't price keep the registry's price.
    assert models.price_per_million("google/gemini-3.8-flash") == pytest.approx((0.825, 4.125))
