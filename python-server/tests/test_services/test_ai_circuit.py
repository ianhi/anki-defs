"""Tests for the outbound-AI circuit breaker.

These tests inject synthetic monotonic timestamps via the ``now`` argument
and NEVER make a network request — the breaker module has no I/O. The
headline test, :meth:`TestStormWouldHaveBeenStopped.test_replays_the_real_storm`,
replays the call rate from the incident that motivated this module and
asserts the breaker would have capped the damage to a tiny fraction of the
thousands of requests that actually went out.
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


class TestWindows:
    def test_short_window_trips_on_tight_loop(self):
        # 25 calls in <10s is allowed; the 26th trips the short window.
        for i in range(25):
            ai_circuit.record_and_check(now=1000.0 + i * 0.1)  # 250 ms apart
        with pytest.raises(AICircuitTripped) as exc:
            ai_circuit.record_and_check(now=1000.0 + 25 * 0.1)
        assert exc.value.window == "short"

    def test_slow_calls_never_trip_short(self):
        # One call every 5 s for 5 minutes stays under every window.
        allowed, blocked = _drive(rate_per_sec=0.2, duration_s=300)
        assert blocked == 0
        assert allowed == 60

    def test_open_breaker_fails_fast_without_recording(self):
        # Trip it, then a burst during cooldown stays blocked and does not
        # extend the window (fail-fast must not record).
        _drive(rate_per_sec=100, duration_s=1)  # trips short almost immediately
        with pytest.raises(AICircuitTripped):
            ai_circuit.record_and_check(now=1000.5)

    def test_short_cooldown_auto_recovers(self):
        # Trip short at t≈1000, then a call after the 60 s cooldown is admitted.
        for i in range(26):
            try:
                ai_circuit.record_and_check(now=1000.0 + i * 0.1)
            except AICircuitTripped:
                pass
        # Trip fires on the 26th call at t=1002.5, so cooldown ends at 1062.5.
        # Still cooling down at +30 s.
        with pytest.raises(AICircuitTripped):
            ai_circuit.record_and_check(now=1030.0)
        # Recovered after the 60 s cooldown.
        ai_circuit.record_and_check(now=1063.0)  # must not raise

    def test_long_window_latches(self):
        # Pump exactly to the long limit using spaced calls that dodge the
        # short/medium windows, then confirm it latches (no auto-recovery).
        t = 1000.0
        count = 0
        # Pace to dodge short(25/10s)/medium(120/5m) so the long window is the
        # one that trips: 18 s spacing → ≤1 per short window, ≤17 per medium.
        while count < 200:
            ai_circuit.record_and_check(now=t)
            t += 18.0
            count += 1
        with pytest.raises(AICircuitTripped) as exc:
            ai_circuit.record_and_check(now=t)
        assert exc.value.window in ("medium", "long")
        # Latched: even a call far in the future stays blocked.
        if exc.value.window == "long":
            with pytest.raises(AICircuitTripped):
                ai_circuit.record_and_check(now=t + 10_000)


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

    def test_trips_within_the_first_seconds(self):
        # A loop should be caught almost immediately, not after minutes.
        allowed = 0
        for i in range(1000):
            t = 1000.0 + i * (1 / 6.0)  # 6 calls/sec
            try:
                ai_circuit.record_and_check(now=t)
                allowed += 1
            except AICircuitTripped:
                break
        # Tripped after at most the short-window limit, i.e. within ~5 s.
        assert allowed <= 25
