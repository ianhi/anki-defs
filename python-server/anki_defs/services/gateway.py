"""Metered gateway: the ONLY module allowed to make billable outbound calls.

Every paid AI completion and every paid TTS synthesis goes through here, so
the cost guards live in exactly one place and cannot be bypassed by a route:

1. **Cancellation.** If the caller's ``cancel`` event is already set, raise
   :class:`AICancelled` with zero side effects (breaker untouched, no network,
   nothing recorded). SSE workers pass the event ``sse_stream`` gives them, so
   an aborted stream stops making paid calls.
2. **Capability guard.** The model for the capability (``openRouterModel`` /
   ``openRouterVisionModel``, defaulting from the registry) must support it,
   else :class:`~.models.ModelCapabilityError` (reported as HTTP 400) before
   the breaker or network is touched.
3. **Circuit breaker.** ``ai_circuit.record_and_check()`` runs BEFORE the
   provider is touched. ``AICircuitTripped`` propagates unchanged so callers
   can surface ``to_notice()``.
4. **Provider call** (``services/providers/openrouter.py`` or ``tts_providers/*``).
5. **Usage normalization + costing**, once, here. Cost is ``None`` with
   ``priced=False`` when the model is not in the registry and the
   provider reported no cost; it is never a silent ``0``. A provider-reported
   ``cost`` (OpenRouter's ``usage.cost``) is authoritative.
6. **Recording** to the session store, exactly once per provider call.

``tests/test_services/test_gateway_enforcement.py`` fails the build if any
other module imports ``services.providers`` or calls a TTS provider's
``synthesize``. Callers that combine several calls' usage use
``_utils.UsageAccumulator``.
"""

from __future__ import annotations

import logging
import sqlite3
import threading
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

import httpx

from . import ai_circuit, models, providers, session
from ._utils import price_tokens
from .limits import AI
from .settings import get_settings

if TYPE_CHECKING:
    from .tts_providers import TtsProvider

log = logging.getLogger(__name__)

Capability = Literal["text", "json", "vision_text", "vision_json"]


class AICancelled(Exception):
    """The caller's cancel event was set before the call started.

    Deliberately NOT a ``RuntimeError``: route ``except (RuntimeError, ...)``
    blocks must not turn an aborted stream into a user-facing error.
    """


@dataclass(frozen=True)
class ImageInput:
    base64: str
    mime_type: str


@dataclass(frozen=True)
class CallSpec:
    """One provider request. ``purpose`` is a short label for usage attribution."""

    capability: Capability
    system: str
    user: str
    purpose: str
    max_tokens: int | None = None
    images: tuple[ImageInput, ...] = ()
    # Overrides the model setting for this one call; must be a registry model.
    model: str | None = None


@dataclass(frozen=True)
class CallResult:
    text: str
    usage: dict[str, Any]
    cost: float | None
    priced: bool
    provider: str
    model: str

    def as_dict(self) -> dict[str, Any]:
        """The ``{"text", "usage"}`` shape the routes consume."""
        return {"text": self.text, "usage": self.usage}


def _ensure_seeded() -> None:
    """Seed the breaker's hourly windows from ``usage_log`` once, so a restart or add-on
    hot reload does not clear the latch. Best-effort: a DB error leaves it unseeded."""
    if not ai_circuit.needs_seed():
        return
    try:
        ai_circuit.seed(session.usage_for_breaker(3600.0))
    except sqlite3.Error:
        log.error("Could not seed the circuit breaker from usage_log", exc_info=True)


def _check_cancel(cancel: threading.Event | None) -> None:
    if cancel is not None and cancel.is_set():
        raise AICancelled("call canceled before it started")


DEFAULT_TEXT_MAX_TOKENS: int = AI["defaultTextMaxTokens"]
DEFAULT_VISION_MAX_TOKENS: int = AI["defaultVisionMaxTokens"]

_VISION_CAPS = ("vision_text", "vision_json")


def resolve_model(capability: Capability) -> tuple[str, str]:
    """(model id, name of the setting it came from) for a capability.

    Vision calls use ``openRouterVisionModel`` so photo routes work without
    switching the text model; an empty setting falls back to the registry
    default.
    """
    settings = get_settings()
    if capability in _VISION_CAPS:
        field, kind = "openRouterVisionModel", "vision"
    else:
        field, kind = "openRouterModel", "text"
    return str(settings.get(field) or models.default_model(kind)), field


def _check_model(capability: Capability, model: str, setting: str) -> None:
    """Raise :class:`models.ModelCapabilityError` before any side effect."""
    if capability in _VISION_CAPS:
        models.check_capability(model, "vision", setting)
    if capability in ("json", "vision_json"):
        models.check_capability(model, "json", setting)


def _max_tokens(spec: CallSpec, model: str) -> int:
    is_vision = spec.capability in _VISION_CAPS
    default = DEFAULT_VISION_MAX_TOKENS if is_vision else DEFAULT_TEXT_MAX_TOKENS
    wanted = spec.max_tokens if spec.max_tokens is not None else default
    info = models.get_model(model)
    return min(wanted, info.max_output_tokens) if info else wanted


def _invoke(spec: CallSpec, model: str) -> dict[str, Any]:
    """THE transport seam: one billable request -> ``{"text", "usage"}``.

    OpenRouter is the only transport today. A future local transport (e.g.
    Ollama) plugs in here, selected by the model id, without touching the
    guards in :func:`call` or any caller.
    """
    json_mode = spec.capability in ("json", "vision_json")
    info = models.get_model(model)
    reasoning = info.reasoning if info else None
    if spec.capability in _VISION_CAPS:
        if len(spec.images) != 1:
            raise ValueError("vision calls need exactly one image")
        img = spec.images[0]
        return providers.openrouter.complete(
            model,
            spec.system,
            spec.user,
            max_tokens=_max_tokens(spec, model),
            json_mode=json_mode,
            image_base64=img.base64,
            mime_type=img.mime_type,
            reasoning=reasoning,
        )
    return providers.openrouter.complete(
        model,
        spec.system,
        spec.user,
        max_tokens=_max_tokens(spec, model),
        json_mode=json_mode,
        reasoning=reasoning,
    )


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def normalize_usage(
    raw: dict[str, Any] | None, provider: str = "openrouter"
) -> tuple[dict[str, Any], float | None, bool]:
    """Provider usage -> (usage dict, cost, priced). The single costing site."""
    raw = raw or {}
    in_tok = int(raw.get("inputTokens", 0) or 0)
    cached_tok = int(raw.get("cachedInputTokens", 0) or 0)
    out_tok = int(raw.get("outputTokens", 0) or 0)
    model = str(raw.get("model", "") or "")
    prov = str(raw.get("provider", "") or provider)
    reported = raw.get("cost")
    cost: float | None
    if isinstance(reported, (int, float)) and not isinstance(reported, bool):
        cost = float(reported)  # provider-reported cost is authoritative
    elif _is_number(raw.get("inputTokens")) and _is_number(raw.get("outputTokens")):
        cost = price_tokens(model, in_tok, out_tok)
    else:
        # No usage, or token counts missing: the call happened but its price is unknown.
        # Pricing missing counts as zero would report a silent $0.
        cost = None
    priced = cost is not None
    if not priced:
        log.warning("Unpriced AI call (provider=%s model=%r): cost unknown", prov, model)
    usage: dict[str, Any] = {
        "inputTokens": in_tok,
        "cachedInputTokens": cached_tok,
        "outputTokens": out_tok,
        "provider": prov,
        "model": model,
        "cost": cost,
        "priced": priced,
    }
    return usage, cost, priced


def _record(usage: dict[str, Any], cost: float | None, meter: str, purpose: str) -> None:
    try:
        session.record_usage(usage, cost, meter=meter)
    except sqlite3.Error:
        # The paid call already happened; losing the row is bad but must not
        # lose the caller's result as well.
        log.error("Failed to record usage for %s (%s)", purpose, meter, exc_info=True)


def call(
    spec: CallSpec,
    cancel: threading.Event | None = None,
    plan: ai_circuit.Plan | None = None,
) -> CallResult:
    """Run one metered AI completion. See the module docstring for the order.

    ``plan`` attributes the call to a declared bulk work plan (see
    ``ai_circuit.declare_plan``); without it the call is storm-metered.
    """
    _check_cancel(cancel)
    if spec.model:
        model, setting = spec.model, "model override"
        if models.get_model(model) is None:
            raise models.ModelCapabilityError(
                f"The model override '{model}' is not in the model registry."
            )
    else:
        model, setting = resolve_model(spec.capability)
    _check_model(spec.capability, model, setting)  # 400-class: no breaker hit, no spend
    log.debug("gateway.call %s via openrouter:%s (%s)", spec.purpose, model, spec.capability)
    _ensure_seeded()
    ai_circuit.record_and_check(plan=plan)
    raw = _invoke(spec, model)
    usage, cost, priced = normalize_usage(raw.get("usage"))
    _record(usage, cost, "ai", spec.purpose)
    return CallResult(
        text=raw.get("text", "") or "",
        usage=usage,
        cost=cost,
        priced=priced,
        provider=usage["provider"],
        model=usage["model"],
    )


def synthesize_speech(
    provider: TtsProvider,
    text: str,
    locale: str,
    settings: dict[str, Any],
    voice: str | None = None,
    cancel: threading.Event | None = None,
) -> bytes:
    """Run one metered TTS synthesis (own ``"tts"`` breaker and usage meter).

    The provider names the model and cost (``TtsProvider.usage_for``). Cost is
    ``None`` (unpriced) unless the provider has a price table; a table-derived
    cost is flagged ``costEstimated``. A failed call raises before anything is
    recorded and is never retried here.
    """
    _check_cancel(cancel)
    _ensure_seeded()
    ai_circuit.record_and_check(meter="tts", units=len(text))
    audio = provider.synthesize(text, locale, settings, voice)
    info = provider.usage_for(text, settings, voice)
    cost = info["cost"]
    usage = {
        "inputTokens": 0,
        "cachedInputTokens": 0,
        "outputTokens": 0,
        "provider": provider.PROVIDER_ID,
        "model": info["model"],
        "cost": cost,
        "priced": cost is not None,
        "costEstimated": info["estimated"],
    }
    _record(usage, cost, "tts", "tts")
    return audio


def reset_clients() -> None:
    """Drop cached HTTP clients (settings changed). Not a billable operation."""
    providers.openrouter.reset_client()


_PRICES_MAX_AGE_S: int = AI["pricesMaxAgeSeconds"]
_PRICES_RETRY_S: int = AI["pricesRetryAfterSeconds"]
_prices_lock = threading.Lock()
_prices_tried_at = 0.0


def refresh_model_prices_if_stale() -> None:
    """Load OpenRouter's current list prices when the copy is over an hour old.

    Free metadata, not a paid call: no breaker, no usage record. The prices feed the picker
    labels and the cost estimates shown before a call (they influence which model people
    pick); recorded costs stay OpenRouter's billed ``usage.cost``. Called from the prices
    route, which the client polls hourly, so no background job is needed. A failure keeps
    the last prices (or the registry's) and is retried after five minutes.
    """
    global _prices_tried_at
    updated = models.live_prices_updated_at()
    now = time.time()
    if updated is not None and now - updated < _PRICES_MAX_AGE_S:
        return
    if not _prices_lock.acquire(blocking=False):
        return  # another request is refreshing
    try:
        if now - _prices_tried_at < _PRICES_RETRY_S:
            return
        _prices_tried_at = now
        try:
            models.set_live_prices(providers.openrouter.fetch_model_prices())
        except (httpx.HTTPError, ValueError) as e:
            log.warning("Model price refresh failed, keeping the last prices: %s", e)
    finally:
        _prices_lock.release()
