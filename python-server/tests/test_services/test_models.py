"""Model registry: the shipped registry file, its defaults and live price refresh.

The pure rules (parsing, capability guard, pricing) are conformance fixtures:
``shared/conformance/models/`` and ``_utils/price_tokens.json``.
"""

from __future__ import annotations

import json

import pytest

from anki_defs.config import DATA_DIR
from anki_defs.services import models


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
