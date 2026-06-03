"""Service-layer utilities (cost, error formatting, JSON-with-healing).

These functions used to live in ``routes/_helpers.py`` but are needed by
service modules (``ai.lemmatize_batch``, etc.) too — putting them here
avoids a services→routes upward import. Route code keeps re-exporting
them from ``routes/_helpers.py`` so existing imports keep working.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import Any

import httpx

from ..config import DATA_DIR

log = logging.getLogger(__name__)

with open(DATA_DIR / "model-pricing.json", encoding="utf-8") as _f:
    MODEL_PRICING: dict[str, dict[str, float]] = json.load(_f)


def compute_cost(usage: dict[str, Any]) -> float:
    model = usage.get("model", "")
    pricing = MODEL_PRICING.get(model)
    if not pricing:
        return 0.0
    return (
        usage.get("inputTokens", 0) * pricing["input"]
        + usage.get("outputTokens", 0) * pricing["output"]
    ) / 1_000_000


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
) -> Any:
    """Parse AI JSON, retrying once via a healing prompt on malformed output.

    Records retry usage and invokes ``usage_cb`` when a retry happens.
    Raises ``json.JSONDecodeError`` if both attempts fail.
    """
    # Lazy imports break what would otherwise be a load-time cycle:
    # ai.py wants compute_cost from this module, and this function calls
    # ai.parse_json_response.
    from . import ai, session

    try:
        return ai.parse_json_response(raw)
    except (json.JSONDecodeError, ValueError):
        log.warning("JSON parse failed, retrying with healing prompt")
        retry = ai.get_json_completion(
            "Fix the following malformed JSON. Return ONLY valid JSON, nothing else.",
            raw,
        )
        retry_usage = retry.get("usage")
        if retry_usage:
            cost = compute_cost(retry_usage)
            session.record_usage(retry_usage, cost)
            if usage_cb:
                usage_cb(retry_usage)
        return ai.parse_json_response(retry.get("text", ""))
