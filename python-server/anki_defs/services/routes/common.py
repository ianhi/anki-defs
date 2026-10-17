"""Routes and app-level behaviour every backend shares.

Registered once per backend (``common.register(app, platform)``) so the
platform routes and the cost-breaker mapping are written exactly once:

* ``GET /api/health`` and ``GET /api/platform``.
* A Bottle plugin that maps a tripped AI circuit breaker raised from any
  non-streaming route to HTTP 429 carrying the actionable notice. Streaming
  routes are covered by ``sse_stream`` (``circuit_open`` event) instead.
* The same plugin maps ``ModelCapabilityError`` (the configured model lacks a
  capability) to HTTP 400 ``{"error": <message>}``; ``sse_stream`` turns it into
  an ``error`` event.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import Any

from bottle import HTTPResponse

from ..ai_circuit import AICircuitTripped
from ..models import ModelCapabilityError

log = logging.getLogger(__name__)


class CircuitBreakerPlugin:
    """Bottle plugin: ``AICircuitTripped`` -> 429 ``{"error", "notice"}``;
    ``ModelCapabilityError`` -> 400 ``{"error"}`` (429 stays reserved for trips)."""

    name = "circuit-breaker"
    api = 2

    def apply(self, callback: Callable[..., Any], route: Any) -> Callable[..., Any]:
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            try:
                return callback(*args, **kwargs)
            except AICircuitTripped as e:
                log.warning("%s blocked by circuit breaker: %s", route.rule, e)
                notice = e.to_notice()
                return HTTPResponse(
                    status=429,
                    body=json.dumps({"error": notice["message"], "notice": notice}),
                    headers={"Content-Type": "application/json"},
                )
            except ModelCapabilityError as e:
                log.warning("%s rejected by model capability check: %s", route.rule, e.message)
                return HTTPResponse(
                    status=400,
                    body=json.dumps({"error": e.message}),
                    headers={"Content-Type": "application/json"},
                )

        return wrapper


def register(app: Any, platform: str) -> None:
    app.install(CircuitBreakerPlugin())

    @app.get("/api/health")
    def health() -> dict:
        """Liveness check; returns ok status."""
        return {"status": "ok"}

    @app.get("/api/platform")
    def platform_info() -> dict:
        """Returns backend platform identifier."""
        return {"platform": platform}
