"""Service-layer utilities (cost, error formatting, JSON-with-healing).

These functions used to live in ``routes/_helpers.py`` but are needed by
service modules (``ai.lemmatize_batch``, etc.) too — putting them here
avoids a services→routes upward import. Route code keeps re-exporting
them from ``routes/_helpers.py`` so existing imports keep working.
"""

from __future__ import annotations

import json
import logging
import re
import threading
from collections.abc import Callable
from typing import Any

import httpx

from . import ai_circuit, models

log = logging.getLogger(__name__)


def price_tokens(model: str, input_tokens: int, output_tokens: int) -> float | None:
    """USD cost from the model registry, or ``None`` if the model is unpriced.

    ``None`` (never ``0.0``) is what keeps an unpriced model from being
    silently reported as free.
    """
    pricing = models.price_per_million(model)
    if pricing is None:
        return None
    return (input_tokens * pricing[0] + output_tokens * pricing[1]) / 1_000_000


class UsageAccumulator:
    """The one place usage dicts are added together.

    Routes and services that combine usage from several provider calls (a
    primary call plus a heal retry, a multi-batch worker) feed each call's
    usage into :meth:`add` and read the sum from :meth:`total`. Adding —
    never overwriting — is the whole point: the pdf-scout route once
    replaced the primary usage with the heal usage. Thread-safe, because
    the lemma fan-out adds from pool threads.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._input = 0
        self._cached = 0
        self._output = 0
        self._cost = 0.0
        self._priced = True
        self._provider = ""
        self._model = ""
        self._count = 0

    def add(self, usage: dict[str, Any] | None) -> None:
        if not usage:
            return
        with self._lock:
            self._input += int(usage.get("inputTokens", 0) or 0)
            self._cached += int(usage.get("cachedInputTokens", 0) or 0)
            self._output += int(usage.get("outputTokens", 0) or 0)
            cost = usage.get("cost")
            if usage.get("priced", cost is not None) and cost is not None:
                self._cost += float(cost)
            else:
                self._priced = False
            if self._count == 0:
                self._provider = str(usage.get("provider", ""))
                self._model = str(usage.get("model", ""))
            self._count += 1

    def total(self) -> dict[str, Any] | None:
        """Summed usage, or ``None`` if nothing was added."""
        with self._lock:
            if self._count == 0:
                return None
            return {
                "inputTokens": self._input,
                "cachedInputTokens": self._cached,
                "outputTokens": self._output,
                "provider": self._provider,
                "model": self._model,
                "cost": self._cost if self._priced else None,
                "priced": self._priced,
            }


def format_http_error(exc: httpx.HTTPError) -> str:
    """Format an httpx error into a user-facing message with contextual hints."""
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        detail = (exc.response.text or "").strip()
        try:
            data = exc.response.json()
            if isinstance(data, dict):
                err = data.get("error")
                if isinstance(err, dict) and err.get("message"):
                    detail = err["message"]
                elif isinstance(err, str):
                    detail = err
        except (ValueError, json.JSONDecodeError):
            pass
        if len(detail) > 500:
            detail = detail[:500] + "…"
        hint = ""
        if status in (401, 403):
            hint = " — check your API key in Settings."
        elif status == 429:
            hint = " — rate limited; wait a moment or check your plan."
        elif status == 400:
            hint = " — the request was rejected (bad model name or invalid API key)."
        return f"AI provider returned HTTP {status}{hint}\n\n{detail}"
    return f"Network error talking to the AI provider: {exc}"


def parse_json_with_healing(
    raw: str,
    usage_cb: Callable[[dict[str, Any]], None] | None = None,
    *,
    cancel: threading.Event | None = None,
    plan: ai_circuit.Plan | None = None,
) -> Any:
    """Parse AI JSON, retrying once via a healing prompt on malformed output.

    The retry goes through the gateway like any other call, so its usage is
    recorded there; ``usage_cb`` receives the retry's usage so the caller can
    stream it or add it to a :class:`UsageAccumulator`.
    Raises ``json.JSONDecodeError`` if both attempts fail.
    """
    # Lazy import breaks what would otherwise be a load-time cycle
    # (ai.py imports this module).
    from . import ai

    try:
        return parse_json_response(raw)
    except (json.JSONDecodeError, ValueError):
        log.warning("JSON parse failed, retrying with healing prompt")
        retry = ai.get_json_completion(
            "Fix the following malformed JSON. Return ONLY valid JSON, nothing else.",
            raw,
            purpose="json-heal",
            cancel=cancel,
            plan=plan,
        )
        retry_usage = retry.get("usage")
        if retry_usage and usage_cb:
            usage_cb(retry_usage)
        return parse_json_response(retry.get("text", ""))


def parse_json_response(raw: str) -> Any:
    """Strip markdown code fences and parse JSON."""
    stripped = re.sub(r"^```(?:json)?\s*\n?", "", raw, count=1)
    stripped = re.sub(r"\n?```\s*$", "", stripped, count=1)
    return json.loads(stripped)
