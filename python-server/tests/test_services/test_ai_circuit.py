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
        # one that trips: 8 s spacing → ≤2 per short window, ≤38 per medium,
        # yet the whole hourly limit still fits inside one hour.
        while count < ai_circuit.WINDOWS[-1].limit:
            ai_circuit.record_and_check(now=t)
            t += 8.0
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


class TestWorkPlans:
    """Declared bulk plans: admitted whole, attributed explicitly, never a bypass."""

    T0 = 1000.0

    def test_declared_plan_of_60_calls_burst_completes(self):
        # 60 calls inside one second would trip the short window if unplanned.
        plan = ai_circuit.declare_plan(60, "gallery", now=self.T0)
        for i in range(60):
            ai_circuit.record_and_check(now=self.T0 + i * 0.01, plan=plan)
        assert plan.used == 60

    def test_calls_without_the_handle_still_trip_during_a_plan(self):
        # The incident replay must still block while a plan is active.
        ai_circuit.declare_plan(60, "gallery", now=self.T0)
        allowed, blocked = _drive(6.0, 60, start=self.T0)
        assert allowed <= ai_circuit.WINDOWS[0].limit
        assert blocked > 0

    def test_calls_beyond_the_declared_count_are_not_covered(self):
        plan = ai_circuit.declare_plan(3, "tiny", now=self.T0)
        outcomes: list[object] = []
        for i in range(40):
            try:
                ai_circuit.record_and_check(now=self.T0 + i * 0.01, plan=plan)
                outcomes.append(True)
            except AICircuitTripped as e:
                outcomes.append(e.window)
        assert plan.used == 3
        assert outcomes.count(True) == 3 + ai_circuit.WINDOWS[0].limit
        assert "short" in outcomes

    def test_plan_larger_than_the_allowance_is_refused_with_no_calls(self):
        with pytest.raises(ai_circuit.PlanRefused) as exc:
            ai_circuit.declare_plan(ai_circuit.PLAN_WINDOW.limit + 1, "huge", now=self.T0)
        notice = exc.value.to_notice()
        assert "huge" in str(notice["message"]) and notice["latched"] is False
        status = ai_circuit.status(now=self.T0)
        assert status["open"] is False
        assert status["windows"][-1]["count"] == 0  # type: ignore[index]
        assert status["refusal"] == notice

    def test_repeated_plans_cannot_pass_the_hourly_ceiling(self):
        limit = ai_circuit.PLAN_WINDOW.limit
        ceiling = ai_circuit.WINDOWS[-1].limit
        assert limit * 2 > ceiling
        first = ai_circuit.declare_plan(limit, "a", now=self.T0)
        for i in range(limit):
            ai_circuit.record_and_check(now=self.T0 + i, plan=first)
        # The plan allowance has aged out, but the hour still holds those
        # calls: a second full plan no longer fits under the ceiling.
        later = self.T0 + ai_circuit.PLAN_WINDOW.seconds + limit + 10
        with pytest.raises(ai_circuit.PlanRefused) as exc:
            ai_circuit.declare_plan(limit, "b", now=later)
        assert exc.value.window == "long"
        # What does fit is admitted; once the hour is full, any call latches.
        rest = ai_circuit.declare_plan(ceiling - limit, "c", now=later)
        for i in range(ceiling - limit):
            ai_circuit.record_and_check(now=later + i, plan=rest)
        with pytest.raises(AICircuitTripped) as trip:
            ai_circuit.record_and_check(now=later + 600)
        assert trip.value.window == "long"
        assert trip.value.retry_after == ai_circuit.LATCH


class TestTtsCharBudget:
    def test_char_budget_latches_even_with_few_calls(self):
        limit = ai_circuit.TTS_CHAR_LIMIT
        ai_circuit.record_and_check(now=1000.0, meter="tts", units=limit - 10)
        with pytest.raises(AICircuitTripped) as exc:
            ai_circuit.record_and_check(now=1100.0, meter="tts", units=11)
        assert exc.value.window == "tts_chars" and exc.value.retry_after == ai_circuit.LATCH
        assert exc.value.to_notice()["latched"] is True
        with pytest.raises(AICircuitTripped):  # latched until a manual reset
            ai_circuit.record_and_check(now=9000.0, meter="tts", units=1)

    def test_status_reports_the_char_budget_and_usage(self):
        ai_circuit.record_and_check(now=1000.0, meter="tts", units=120)
        chars = ai_circuit.status(now=1010.0)["ttsChars"]
        assert chars == {
            "seconds": ai_circuit.TTS_CHAR_WINDOW_S,
            "limit": ai_circuit.TTS_CHAR_LIMIT,
            "used": 120,
        }


class TestSeedFromUsageLog:
    def test_latch_survives_restart_when_seeded_from_usage(self):
        # An hour of calls at the ceiling was persisted; a fresh process seeds from it.
        rows = [("ai", 60.0 + i, 0.001) for i in range(ai_circuit.WINDOWS[-1].limit)]
        ai_circuit.seed(rows, now=5000.0)
        with pytest.raises(AICircuitTripped) as exc:
            ai_circuit.record_and_check(now=5001.0)
        assert exc.value.window == "long"
