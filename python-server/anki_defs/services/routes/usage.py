"""Usage & cost-guard routes — circuit breaker state and usage timeseries.

These power the Usage dashboard and the breaker alert banner. None of them
make AI calls; they only read the breaker's in-memory state and the
``usage_log`` table.
"""

from __future__ import annotations

import logging
from typing import Any

from bottle import request, response

from .. import ai_circuit
from .. import session as session_service

log = logging.getLogger(__name__)

# Allowed dashboard ranges → (window_ms, bucket_ms). Kept server-side so the
# bucket granularity stays sane for each range.
_HOUR = 60 * 60 * 1000
_DAY = 24 * _HOUR
_RANGES: dict[str, tuple[int, int]] = {
    "hour": (_HOUR, 60 * 1000),  # last hour, 1-minute buckets
    "day": (_DAY, _HOUR),  # last day, 1-hour buckets
    "week": (7 * _DAY, 6 * _HOUR),  # last week, 6-hour buckets
    "month": (30 * _DAY, _DAY),  # last month, 1-day buckets
}


def register(app: Any) -> None:
    @app.get("/api/ai/circuit")
    def circuit_status() -> dict:
        """Current breaker state + a plain-language notice when tripped."""
        return ai_circuit.status()

    @app.post("/api/ai/circuit/reset")
    def circuit_reset() -> dict:
        """Manually close the breaker (e.g. after a latched hourly trip)."""
        session_service.mark_breaker_reset()  # a restart must not reseed the cleared latch
        ai_circuit.reset()
        log.info("AI circuit breaker manually reset via API")
        return {"ok": True, "status": ai_circuit.status()}

    @app.get("/api/usage/series")
    def usage_series() -> dict:
        """Time-bucketed usage for the dashboard.

        Query: ``?range=hour|day|week|month`` (default ``day``). Returns the
        bucket size so the client can fill empty buckets, the series, a
        per-model breakdown, and the range totals.
        """
        range_key = request.query.get("range", "day")  # type: ignore[attr-defined]
        if range_key not in _RANGES:
            response.status = 400
            return {"error": f"invalid range '{range_key}'", "valid": list(_RANGES)}
        window_ms, bucket_ms = _RANGES[range_key]
        now_ms = session_service.now_ms()
        since_ms = now_ms - window_ms

        series = session_service.get_usage_series(bucket_ms, since_ms)
        breakdown = session_service.get_usage_breakdown(since_ms)
        totals = {
            "requestCount": sum(int(b["requestCount"]) for b in series),
            "inputTokens": sum(int(b["inputTokens"]) for b in series),
            "cachedInputTokens": sum(int(b["cachedInputTokens"]) for b in series),
            "outputTokens": sum(int(b["outputTokens"]) for b in series),
            "cost": sum(float(b["cost"]) for b in series),
            "unpricedCount": sum(int(b["unpricedCount"]) for b in series),
        }
        return {
            "range": range_key,
            "bucketMs": bucket_ms,
            "windowMs": window_ms,
            "nowMs": now_ms,
            "series": series,
            "breakdown": breakdown,
            "totals": totals,
        }
