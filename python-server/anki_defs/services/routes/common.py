"""Routes and app-level behaviour every backend shares.

Registered once per backend (``common.register(app, platform)``) so the
platform routes and the cost-breaker mapping are written exactly once:

* ``GET /api/health`` and ``GET /api/platform``.
* A Bottle plugin that maps a tripped AI circuit breaker raised from any
  non-streaming route to HTTP 429 carrying the actionable notice. Streaming
  routes are covered by ``sse_stream`` (``circuit_open`` event) instead.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import Any

from bottle import HTTPResponse

from ..ai_circuit import AICircuitTripped

log = logging.getLogger(__name__)


class CircuitBreakerPlugin:
    """Bottle plugin: ``AICircuitTripped`` -> 429 ``{"error": <message>, "notice": <notice>}``."""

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
