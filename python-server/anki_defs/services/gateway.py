"""Metered gateway: the ONLY module allowed to make billable outbound calls.

Every paid AI completion and every paid TTS synthesis goes through here, so
the cost guards live in exactly one place and cannot be bypassed by a route:

1. **Cancellation.** If the caller's ``cancel`` event is already set, raise
   :class:`AICancelled` with zero side effects (breaker untouched, no network,
   nothing recorded). SSE workers pass the event ``sse_stream`` gives them, so
   an aborted stream stops making paid calls.
2. **Circuit breaker.** ``ai_circuit.record_and_check()`` runs BEFORE the
   provider is touched. ``AICircuitTripped`` propagates unchanged so callers
   can surface ``to_notice()``.
3. **Provider call** (``services/providers/*`` or ``tts_providers/*``).
4. **Usage normalization + costing**, once, here. Cost is ``None`` with
   ``priced=False`` when the model is not in the pricing data and the
   provider reported no cost; it is never a silent ``0``. A provider-reported
   ``cost`` (OpenRouter's ``usage.cost``) is authoritative.
5. **Recording** to the session store, exactly once per provider call.

``tests/test_services/test_gateway_enforcement.py`` fails the build if any
other module imports ``services.providers`` or calls a TTS provider's
``synthesize``. Callers that combine several calls' usage use
``_utils.UsageAccumulator``.
"""

from __future__ import annotations

import logging
import sqlite3
import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

from . import ai_circuit, providers, session
from ._utils import price_tokens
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


def _check_cancel(cancel: threading.Event | None) -> None:
    if cancel is not None and cancel.is_set():
        raise AICancelled("call cancelled before it started")


def provider_name(capability: Capability) -> str:
    """Provider id for a capability: vision always uses Gemini (as before);
    everything else follows the ``aiProvider`` setting."""
    if capability in ("vision_text", "vision_json"):
        return "gemini"
    return str(get_settings().get("aiProvider", "claude"))


def _provider_module(provider: str) -> Any:
    if provider == "claude":
        return providers.claude
    if provider == "openrouter":
        return providers.openrouter
    return providers.gemini


def _invoke(provider: str, spec: CallSpec) -> dict[str, Any]:
    mod = _provider_module(provider)
    cap = spec.capability
    if cap in ("vision_text", "vision_json"):
        if len(spec.images) != 1:
            raise ValueError("vision calls need exactly one image")
        img = spec.images[0]
        fn = (
            mod.get_vision_json_completion
            if cap == "vision_json"
            else mod.get_vision_text_completion
        )
        return fn(spec.system, spec.user, img.base64, img.mime_type)
    fn = mod.get_json_completion if cap == "json" else mod.get_text_completion
    if spec.max_tokens is not None:
        return fn(spec.system, spec.user, max_output_tokens=spec.max_tokens)
    return fn(spec.system, spec.user)


def normalize_usage(
    raw: dict[str, Any] | None, provider: str
) -> tuple[dict[str, Any], float | None, bool]:
    """Provider usage -> (usage dict, cost, priced). The single costing site."""
    raw = raw or {}
    in_tok = int(raw.get("inputTokens", 0) or 0)
    out_tok = int(raw.get("outputTokens", 0) or 0)
    model = str(raw.get("model", "") or "")
    prov = str(raw.get("provider", "") or provider)
    reported = raw.get("cost")
    cost: float | None
    if isinstance(reported, (int, float)) and not isinstance(reported, bool):
        cost = float(reported)  # provider-reported cost is authoritative
    elif raw:
        cost = price_tokens(model, in_tok, out_tok)
    else:
        cost = None  # provider sent no usage at all: call happened, price unknown
    priced = cost is not None
    if not priced:
        log.warning("Unpriced AI call (provider=%s model=%r): cost unknown", prov, model)
    usage: dict[str, Any] = {
        "inputTokens": in_tok,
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


def call(spec: CallSpec, cancel: threading.Event | None = None) -> CallResult:
    """Run one metered AI completion. See the module docstring for the order."""
    _check_cancel(cancel)
    provider = provider_name(spec.capability)
    log.debug("gateway.call %s via %s (%s)", spec.purpose, provider, spec.capability)
    ai_circuit.record_and_check()
    raw = _invoke(provider, spec)
    usage, cost, priced = normalize_usage(raw.get("usage"), provider)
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

    Cost is recorded as unpriced: per-character TTS pricing is not in the
    pricing data, so it must not masquerade as $0 spend.
    """
    _check_cancel(cancel)
    ai_circuit.record_and_check(meter="tts")
    audio = provider.synthesize(text, locale, settings, voice)
    usage = {
        "inputTokens": 0,
        "outputTokens": 0,
        "provider": provider.PROVIDER_ID,
        "model": voice or "",
        "cost": None,
        "priced": False,
    }
    _record(usage, None, "tts", "tts")
    return audio


def reset_clients() -> None:
    """Drop cached HTTP clients (settings changed). Not a billable operation."""
    providers.claude.reset_client()
    providers.gemini.reset_client()
    providers.openrouter.reset_client()
