"""Model registry: the single source of truth for which models exist.

Loaded once from ``shared/data/models.json`` (the same file the client
reads). Per model: OpenRouter id, display name, capabilities
(``text`` / ``json`` / ``vision``), max output tokens and per-million-token
pricing (``None`` when the price is not known, which renders as unpriced).

The registry also names the default text and vision models; nothing else in
the codebase hard-codes a model id.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, Literal

from ..config import DATA_DIR

ModelCapability = Literal["text", "json", "vision"]
_CAPABILITIES = ("text", "json", "vision")


class ModelCapabilityError(Exception):
    """The configured model cannot serve the requested capability.

    Deliberately not a ``RuntimeError``/``ValueError``: routes' generic
    ``except`` clauses must not turn this into a 500 or 429. The route layer
    reports it as HTTP 400 with :attr:`message`, which says what to change.
    """

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True)
class ModelInfo:
    id: str
    name: str
    capabilities: frozenset[str]
    max_output_tokens: int
    input_price: float | None  # USD per million tokens
    output_price: float | None
    # OpenRouter ``reasoning`` object sent with every request (None = model default).
    # Thinking tokens are billed as output, so this is a cost control.
    reasoning: dict[str, Any] | None = None


def parse_registry(raw: dict[str, Any]) -> tuple[dict[str, ModelInfo], dict[str, str]]:
    models: dict[str, ModelInfo] = {}
    for entry in raw["models"]:
        caps = frozenset(entry["capabilities"])
        unknown = caps - set(_CAPABILITIES)
        if unknown:
            raise ValueError(f"{entry['id']}: unknown capabilities {sorted(unknown)}")
        pricing = entry.get("pricing")
        models[entry["id"]] = ModelInfo(
            id=entry["id"],
            name=entry["name"],
            capabilities=caps,
            max_output_tokens=int(entry["maxOutputTokens"]),
            input_price=float(pricing["input"]) if pricing else None,
            output_price=float(pricing["output"]) if pricing else None,
            reasoning=entry.get("reasoning"),
        )
    defaults = dict(raw["defaults"])
    for kind, model_id in defaults.items():
        info = models.get(model_id)
        needed = "vision" if kind == "vision" else "text"
        if info is None or needed not in info.capabilities:
            raise ValueError(f"default {kind} model {model_id!r} missing or lacks {needed}")
    return models, defaults


def _load() -> tuple[dict[str, ModelInfo], dict[str, str]]:
    with open(DATA_DIR / "models.json", encoding="utf-8") as f:
        return parse_registry(json.load(f))


MODELS, DEFAULTS = _load()


def get_model(model_id: str) -> ModelInfo | None:
    return MODELS.get(model_id)


def default_model(kind: Literal["text", "vision", "cheap"]) -> str:
    """The registry's default model for a kind; ``cheap`` is for tiny jobs such as titles."""
    return DEFAULTS[kind]


# OpenRouter's current list prices (gateway.refresh_model_prices_if_stale), over the registry's.
_live_prices: dict[str, tuple[float, float]] = {}
_live_prices_at: float | None = None


def set_live_prices(prices: dict[str, tuple[float, float]]) -> None:
    global _live_prices, _live_prices_at
    _live_prices = dict(prices)
    _live_prices_at = time.time()


def live_prices_updated_at() -> float | None:
    """Unix time of the last successful price refresh (None: registry prices only)."""
    return _live_prices_at


def price_per_million(model_id: str) -> tuple[float, float] | None:
    """Input/output USD per million tokens: OpenRouter's live price, else the registry's."""
    live = _live_prices.get(model_id)
    if live is not None:
        return live
    info = MODELS.get(model_id)
    if info is None or info.input_price is None or info.output_price is None:
        return None
    return info.input_price, info.output_price


def current_prices(model_ids: list[str] | None = None) -> dict[str, tuple[float, float]]:
    """Prices for the registry models (plus ``model_ids``, e.g. a custom model in use)."""
    ids = list(MODELS) + [m for m in (model_ids or []) if m not in MODELS]
    return {m: p for m in ids if (p := price_per_million(m)) is not None}


def check_capability(model_id: str, capability: ModelCapability, setting: str) -> None:
    """Raise :class:`ModelCapabilityError` unless ``model_id`` can do ``capability``.

    Vision must be positively known: a model id missing from the registry is
    rejected, because sending an image to a text-only model fails or is
    silently ignored. Text/JSON accept unlisted ids (any OpenRouter model may
    be typed in; its cost is then reported as unpriced unless OpenRouter
    returns it), but a *listed* model lacking the capability is rejected.
    """
    info = MODELS.get(model_id)
    if info is None:
        if capability == "vision":
            raise ModelCapabilityError(
                f"The model '{model_id}' (setting {setting}) is not in the model registry, "
                "so it cannot be confirmed to read images. Choose a vision-capable model "
                f"in Settings, e.g. {DEFAULTS['vision']}."
            )
        return
    if capability not in info.capabilities:
        capable = sorted(m.id for m in MODELS.values() if capability in m.capabilities)
        raise ModelCapabilityError(
            f"The model '{model_id}' (setting {setting}) does not support {capability}. "
            f"Choose a {capability}-capable model in Settings, e.g. {', '.join(capable[:3])}."
        )
