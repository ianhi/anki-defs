"""The outbound-AI circuit breaker, replayed against the incident that motivated it.

The window, plan, TTS and seeding rules are conformance timelines:
``shared/conformance/ai_circuit/timeline.json``. This test injects synthetic monotonic
timestamps via the ``now`` argument and never makes a network request. It replays the call
rate from the incident and asserts the breaker would have capped the damage to a tiny fraction
of the thousands of requests that actually went out.
"""

from __future__ import annotations

import pytest

from anki_defs.services import ai_circuit
from anki_defs.services.ai_circuit import AICircuitTripped


@pytest.fixture(autouse=True)
def _fresh_breaker():
    """Reset breaker state before and after every test."""
    ai_circuit.reset()
    yield
    ai_circuit.reset()


def _drive(rate_per_sec: float, duration_s: float, *, start: float = 1000.0):
    """Simulate calls at a steady rate, returning (allowed, blocked) counts."""
    allowed = blocked = 0
    n = int(rate_per_sec * duration_s)
    for i in range(n):
        t = start + i / rate_per_sec
        try:
            ai_circuit.record_and_check(now=t)
            allowed += 1
        except AICircuitTripped:
            blocked += 1
    return allowed, blocked


class TestStormWouldHaveBeenStopped:
    """The whole reason this module exists."""

    def test_replays_the_real_storm(self):
        # The incident: a client SSE reconnect loop drove ~6 Gemini calls/sec
        # for ~10 minutes, producing ~3,900 unintended requests on one server.
        STORM_RATE = 6.0  # calls/sec
        STORM_SECONDS = 600  # 10 minutes
        WOULD_HAVE_BEEN = int(STORM_RATE * STORM_SECONDS)  # 3600 requests

        allowed, blocked = _drive(STORM_RATE, STORM_SECONDS)

        # The breaker must block the overwhelming majority of the storm.
        assert allowed < WOULD_HAVE_BEEN * 0.1, (
            f"breaker let through {allowed} of {WOULD_HAVE_BEEN} storm calls"
        )
        # Concretely: short window admits ~25 per 60 s cooldown cycle, so a
        # 10-minute storm should cost on the order of a couple hundred calls,
        # not thousands — and is hard-capped by the hourly latch ceiling.
        assert allowed <= 200
        assert blocked > WOULD_HAVE_BEEN * 0.8
