"""Global circuit breaker for outbound *paid* AI requests.

Every paid provider call funnels through ``gateway.py``, which calls
:func:`record_and_check` here BEFORE making the network request. Paid TTS
synthesis is metered the same way under its own ``"tts"`` meter (separate
sliding windows, so a bulk card batch with audio cannot trip the AI breaker
and vice versa).
The breaker tracks call timestamps across three sliding windows
(short / medium / long). If any window exceeds its limit the breaker trips
OPEN: subsequent calls fail fast with :class:`AICircuitTripped` until a
cooldown elapses — and the long (hourly) window *latches* open until an
explicit reset.

This exists because a runaway client retry loop once produced thousands of
unintended Gemini requests in a single session. The breaker bounds the
blast radius of that failure mode structurally: no caller can opt out,
because the check sits at the one chokepoint every provider call passes
through.

Windows are tunable via environment variables (see ``_window`` below) so the
thresholds can be tightened without a code change.

**Budgets, not walls.** Deliberate bulk work (a deck index build, a photo
gallery) must not look like a storm. It declares a *work plan* up front
(:func:`declare_plan`): the breaker either admits the whole plan against its
own allowance (``PLAN_WINDOW``) or refuses it immediately with an actionable
:class:`PlanRefused`, before any paid call. Calls made under a plan carry the
plan handle explicitly (``gateway.call(..., plan=plan)``); they draw from the
plan allowance instead of the short/medium storm windows. A call WITHOUT the
handle is never covered, so a runaway loop elsewhere still trips the storm
windows while a plan is active. A declared plan is a ceiling for its job: a call
carrying a plan whose calls are all used is refused with :class:`PlanExhausted`
before any paid call (the padding in :func:`padded` is the job's whole allowance
for JSON repairs). Plans expire (a call carrying an expired plan with calls left
is metered like any other), and the longest (latched hourly) window counts plan
calls too: it is the absolute ceiling over everything.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from ..config import DATA_DIR
from .limits import AI_BREAKER

log = logging.getLogger(__name__)

# Sentinel cooldown meaning "stay open until an explicit reset".
LATCH = float("inf")


class AICircuitTripped(Exception):  # noqa: N818 - name is part of the contract
    """Raised when an outbound AI call is blocked by the circuit breaker.

    Deliberately NOT a :class:`RuntimeError`: the many ``except (RuntimeError,
    ...)`` blocks around AI calls would otherwise swallow a trip into a generic
    error string. It propagates to ``routes._helpers.sse_stream`` (-> a
    ``circuit_open`` event) or ``routes.common.CircuitBreakerPlugin`` (-> HTTP
    429 with ``to_notice()``). Carries structured fields for the alert.
    """

    def __init__(
        self,
        window: str,
        count: int,
        limit: int,
        seconds: float,
        retry_after: float,
        unit: str = "calls",
    ) -> None:
        self.window = window
        self.unit = unit
        self.count = count
        self.limit = limit
        self.seconds = seconds
        self.retry_after = retry_after  # seconds until auto-reset; inf = latched
        when = "manual reset required" if retry_after == LATCH else f"retry in ~{int(retry_after)}s"
        super().__init__(
            f"AI request blocked by circuit breaker: {count} {unit} in "
            f"{int(seconds)}s exceeded the {window} limit of {limit}. "
            f"A runaway loop is the likely cause ({when})."
        )

    def to_notice(self) -> dict[str, object]:
        """Plain-language, actionable payload for the UI.

        A cooldown countdown alone is not enough — the user needs to know
        what happened and what to *do*. The advice differs for the latched
        hourly cap (needs intervention) versus a short cooldown (transient).
        """
        latched = self.retry_after == LATCH
        what = "characters of speech" if self.unit == "characters" else "AI requests"
        rate = f"{self.count} {what} in {int(self.seconds)} seconds"
        advice = [
            "Reload this page (or close the Reader tab) to clear any request "
            "that is stuck retrying.",
            "If you just turned on a feature like the comprehensibility check, "
            "leave it off until you know what triggered this.",
        ]
        if latched:
            advice.append(
                "The hourly safety limit was reached, so AI requests are "
                "paused until you reset the breaker. Use the reset button in "
                "the alert banner (or POST /api/ai/circuit/reset), after "
                "checking the Usage page for what was being called."
            )
        else:
            advice.append(
                f"Requests will resume automatically in about "
                f"{int(self.retry_after)} seconds if nothing is looping."
            )
        return {
            "title": "AI requests paused to prevent runaway cost",
            "message": (
                f"The app tried to make {rate} — far more than normal use. "
                "That almost always means something is stuck in a loop, so "
                "further AI calls have been blocked to protect against "
                "unexpected charges."
            ),
            "advice": advice,
            "severity": "critical" if latched else "warning",
            "retryAfter": None if latched else self.retry_after,
            "latched": latched,
            "window": self.window,
        }


class PlanRefused(AICircuitTripped):
    """A declared work plan does not fit the bulk allowance; nothing was called.

    A subclass so the existing uniform paths (``sse_stream`` ->
    ``circuit_open``, ``CircuitBreakerPlugin`` -> 429) deliver it unchanged.
    """

    def __init__(
        self,
        label: str,
        requested: int,
        available: int,
        limit: int,
        seconds: float,
        retry_after: float | None,
        window: str = "plan",
    ) -> None:
        super().__init__(window, requested, limit, seconds, retry_after or 0.0)
        self.label = label
        self.available = available
        self.can_wait = retry_after is not None
        Exception.__init__(
            self,
            f"{label} needs {requested} AI calls but only {available} fit the "
            f"{window} allowance ({limit} per {int(seconds)}s).",
        )

    def to_notice(self) -> dict[str, object]:
        minutes = max(1, round(self.seconds / 60))
        advice: list[str] = []
        if self.can_wait:
            advice.append(
                f"Wait about {max(1, round(self.retry_after / 60))} minute(s) for earlier "
                "batch calls to age out of the allowance, then start it again."
            )
        advice.append(
            f"Or do it in smaller batches (at most about {self.limit} AI calls per "
            f"{minutes} minutes in total)."
        )
        advice.append(
            "Resetting the breaker (reset button, or POST /api/ai/circuit/reset) clears "
            "the count, but only do that if you are sure nothing is looping."
        )
        return {
            "title": "That job is bigger than the AI allowance",
            "message": (
                f"{self.label} needs {self.count} AI calls. The allowance for "
                f"deliberate batch work is {self.limit} calls per {minutes} minutes, "
                f"and {self.available} are free right now. Nothing was sent to the AI."
            ),
            "advice": advice,
            "severity": "warning",
            "retryAfter": self.retry_after if self.can_wait else None,
            "latched": False,
            "window": self.window,
        }


class PlanExhausted(AICircuitTripped):
    """A call carried a work plan whose declared calls are all used; nothing was called.

    A subclass for the same reason as :class:`PlanRefused`. It is not a window trip:
    the breaker stays closed and the refused call is not counted.
    """

    def __init__(self, label: str, declared: int) -> None:
        super().__init__("plan", declared, declared, 0.0, 0.0)
        self.label = label
        self.declared = declared
        Exception.__init__(
            self,
            f"{label} used all {declared} AI calls it was approved for; the next call was refused.",
        )

    def to_notice(self) -> dict[str, object]:
        return {
            "title": "That job used up its AI calls",
            "message": (
                f"{self.label} stopped: it used all {self.declared} AI calls it was "
                "approved for (some replies needed repairs). Nothing more was charged."
            ),
            "advice": [
                "What was finished before it stopped is kept. Start the job again for the rest.",
            ],
            "severity": "warning",
            "retryAfter": None,
            "latched": False,
            "window": "plan",
        }


@dataclass(eq=False)
class Plan:
    """Handle for a declared bulk job; pass it to ``gateway.call(plan=...)``."""

    label: str
    declared: int
    expires_at: float
    used: int = 0
    closed: bool = False

    def remaining(self, now: float) -> int:
        """Calls still covered (0 once used up, closed or expired)."""
        return 0 if self.closed or now >= self.expires_at else self.declared - self.used


@dataclass(frozen=True)
class Window:
    name: str
    seconds: float
    limit: int
    cooldown: float  # seconds to stay open after a trip; LATCH = manual reset


def _window(name: str, seconds: float, limit: int, cooldown: float) -> Window:
    """Build a window, allowing env overrides like ``ANKI_DEFS_AI_SHORT_LIMIT``."""
    prefix = f"ANKI_DEFS_AI_{name.upper()}"
    limit = int(os.environ.get(f"{prefix}_LIMIT", limit))
    seconds = float(os.environ.get(f"{prefix}_SECONDS", seconds))
    return Window(name=name, seconds=seconds, limit=limit, cooldown=cooldown)


def _window_from(spec: dict[str, Any]) -> Window:
    """A window from ``limits.json`` (``latch: true`` means a manual reset, else
    ``cooldownSeconds``)."""
    cooldown = LATCH if spec.get("latch") else float(spec["cooldownSeconds"])
    return _window(spec["name"], seconds=spec["seconds"], limit=spec["limit"], cooldown=cooldown)


# Thresholds are data (shared/data/limits.json, "aiBreaker"); the Kotlin backend reads the same.
# Ordered longest-last so eviction below uses windows[-1].seconds as horizon.
WINDOWS: tuple[Window, ...] = tuple(_window_from(w) for w in AI_BREAKER["aiWindows"])

# Allowance for declared work plans (bulk jobs the user started on purpose).
# Env: ANKI_DEFS_AI_PLAN_LIMIT / ANKI_DEFS_AI_PLAN_SECONDS. Must stay below the
# long (latched) window so the ceiling always leaves room for normal use.
PLAN_WINDOW = _window_from(AI_BREAKER["planWindow"])

# Bulk fan-outs run at most this many calls concurrently, so their rate is
# bounded by construction (calls in flight) rather than by racing a window.
BULK_WORKERS: int = AI_BREAKER["bulkWorkers"]

# A bulk job expected to make more AI calls than this needs the user's
# confirmation before it starts (CLAUDE.md "estimate before fanning out").
# shared/types.ts reads the same value.
CONFIRM_ABOVE_CALLS: int = AI_BREAKER["confirmAboveCalls"]

# How long a refused plan stays visible in ``status()`` for the UI banner.
_REFUSAL_VISIBLE_S = float(AI_BREAKER["refusalVisibleSeconds"])

# TTS fragments are cheap and a single bulk card creation legitimately makes
# many sequential calls, so the TTS meter has its own, higher limits. The
# long window still latches: thousands of TTS calls in an hour is a loop.
TTS_WINDOWS: tuple[Window, ...] = tuple(_window_from(w) for w in AI_BREAKER["ttsWindows"])

# Character budget for TTS, alongside the call-count windows above. Clips are capped
# per request (``tts.MAX_SPEAK_CHARS``), so call counts alone let a loop of max-length
# clips spend 500 chars x 2000 calls = 1M chars per hour. The budget is sized in
# DOLLARS at the registry's most expensive ``pricePerChar`` (currently 4e-5, so
# $4.00 / 4e-5 = 100,000 chars per hour; ~1,600 typical 60-char clips), then
# converted to characters. It latches like the other long windows.
# Env: ANKI_DEFS_TTS_CHARS_LIMIT overrides the character count.
TTS_CHAR_BUDGET_USD = float(AI_BREAKER["ttsCharBudgetUsd"])
TTS_CHAR_WINDOW_S = float(AI_BREAKER["ttsCharWindowSeconds"])


def _max_tts_price_per_char() -> float:
    with open(DATA_DIR / "tts-models.json", encoding="utf-8") as f:
        return max(float(m["pricePerChar"]) for m in json.load(f)["models"])


MAX_TTS_PRICE_PER_CHAR = _max_tts_price_per_char()
TTS_CHAR_LIMIT = int(
    os.environ.get("ANKI_DEFS_TTS_CHARS_LIMIT", TTS_CHAR_BUDGET_USD / MAX_TTS_PRICE_PER_CHAR)
)


class _Breaker:
    """Sliding-window state for one meter."""

    def __init__(self, windows: tuple[Window, ...], char_limit: int | None = None) -> None:
        self.windows = windows
        self.char_limit = char_limit  # hourly character budget (TTS only)
        self.chars: deque[tuple[float, int]] = deque()  # (monotonic ts, characters)
        self.horizon = max(w.seconds for w in windows)
        self.lock = threading.Lock()
        self.calls: deque[float] = deque()  # monotonic timestamps of accepted (storm-metered) calls
        self.plan_calls: deque[float] = deque()  # accepted calls made under a plan
        self.plans: list[Plan] = []
        self.last_refusal: PlanRefused | None = None
        self.refusal_until = 0.0
        self.open_until = 0.0  # monotonic deadline; LATCH while latched
        self.last_trip: AICircuitTripped | None = None
        self.trip_total = 0  # cumulative trips since process start (observability)

    def reset(self) -> None:
        with self.lock:
            self.calls.clear()
            self.plan_calls.clear()
            self.chars.clear()
            self.plans.clear()
            self.last_refusal = None
            self.refusal_until = 0.0
            self.open_until = 0.0
            self.last_trip = None


_breakers: dict[str, _Breaker] = {
    "ai": _Breaker(WINDOWS),
    "tts": _Breaker(TTS_WINDOWS, char_limit=TTS_CHAR_LIMIT),
}

# Set once the long windows were seeded from the persisted usage_log (see ``seed``).
# ``reset()`` clears it; a re-seed after a manual reset only looks at rows newer than
# the persisted reset marker, so a reset is never undone.
_seeded = False
_seed_lock = threading.Lock()


def needs_seed() -> bool:
    return not _seeded


def seed(rows: list[tuple[str, float, float]], now: float | None = None) -> None:
    """Seed the hourly windows from persisted usage so a restart keeps the latch.

    ``rows`` are ``(meter, age_seconds, cost_usd)`` for paid calls in the last hour
    (``session.usage_since``). Each counts toward its meter's long (ceiling) window
    only; the storm windows are never seeded. TTS rows also seed the character budget
    at ``cost / MAX_TTS_PRICE_PER_CHAR`` characters, the same dollar scale the budget
    is sized in. Does not itself trip: the next call over a limit does.
    """
    global _seeded
    with _seed_lock:  # two first calls racing after a restart must not double-count
        if _seeded:
            return
        _seed(rows, _clock(now))
        _seeded = True


def _seed(rows: list[tuple[str, float, float]], t: float) -> None:
    for meter, age, cost in rows:
        b = _breakers.get(meter)
        if b is None:
            continue
        with b.lock:
            ts = t - age
            b.plan_calls.append(ts)
            if b.char_limit is not None:
                b.chars.append((ts, round(cost / MAX_TTS_PRICE_PER_CHAR)))
    for b in _breakers.values():
        with b.lock:
            b.plan_calls = deque(sorted(b.plan_calls))
            b.chars = deque(sorted(b.chars))


def _clock(now: float | None) -> float:
    return time.monotonic() if now is None else now


def padded(calls: int) -> int:
    """Calls to declare for a job expected to make ``calls``: +20% for JSON-heal retries.

    The padding is the job's whole allowance for repairs: the plan is a ceiling, and a job
    whose replies need more repairs than that stops with :class:`PlanExhausted`.
    """
    return calls + max(1, calls // 5)


def _count(calls: deque[float], cutoff: float) -> int:
    return sum(1 for ts in calls if ts >= cutoff)


def record_and_check(
    now: float | None = None, meter: str = "ai", plan: Plan | None = None, units: int = 0
) -> None:
    """Account for one outbound paid call and trip if a window is exceeded.

    Call this immediately before each paid provider request (the gateway
    does; nothing else should). Raises :class:`AICircuitTripped` if the
    breaker is open (either because this call crosses a threshold or because
    a prior trip is still cooling down), or :class:`PlanExhausted` if ``plan`` has no
    calls left (nothing is recorded and the breaker stays closed). ``meter`` selects the independent
    window set (``"ai"`` or ``"tts"``). ``plan`` attributes the call to a
    declared work plan: while the plan still has calls left it is checked
    against the longest (ceiling) window only; otherwise it is treated as an
    ordinary call. ``units`` is the call's size in characters (TTS only): the meter's
    character budget latches when the hour's total would exceed it. The ``now``
    argument is for tests; production passes nothing.
    """
    b = _breakers[meter]

    with b.lock:
        t = _clock(now)

        if plan is not None and meter == "ai" and plan.used >= plan.declared:
            raise PlanExhausted(plan.label, plan.declared)

        # Open (cooling down or latched)? Fail fast WITHOUT recording — a
        # blocked call makes no network request, so it must not count toward
        # the windows.
        if t < b.open_until:
            assert b.last_trip is not None
            raise b.last_trip

        # A short/medium cooldown has elapsed: close the breaker but KEEP the
        # call history. Clearing it here would reset the longer windows every
        # time a shorter one cools down, so the hourly latch could never
        # accumulate. History drains on its own via eviction below.
        if b.open_until:
            b.open_until = 0.0
            b.last_trip = None

        # Evict timestamps older than the longest window.
        _evict(b, t)

        covered = plan is not None and meter == "ai" and plan.remaining(t) > 0
        ceiling = b.windows[-1]

        # Check each window counting *this* call as the (n+1)th. The ceiling
        # window counts plan calls too; the storm windows never do.
        for w in (ceiling,) if covered else b.windows:
            cutoff = t - w.seconds
            count = _count(b.calls, cutoff) + 1
            if w is ceiling:
                count += _count(b.plan_calls, cutoff)
            if count > w.limit:
                retry_after = w.cooldown
                b.open_until = LATCH if retry_after == LATCH else t + retry_after
                b.last_trip = AICircuitTripped(w.name, count, w.limit, w.seconds, retry_after)
                b.trip_total += 1
                log.error(
                    "%s circuit breaker TRIPPED: %s window saw %d calls "
                    "(limit %d / %ds). Blocking further calls (%s).",
                    meter.upper(),
                    w.name,
                    count,
                    w.limit,
                    int(w.seconds),
                    "latched" if retry_after == LATCH else f"cooldown {int(retry_after)}s",
                )
                raise b.last_trip

        if b.char_limit is not None and units:
            cutoff = t - TTS_CHAR_WINDOW_S
            total = sum(n for ts, n in b.chars if ts >= cutoff) + units
            if total > b.char_limit:
                b.open_until = LATCH
                b.last_trip = AICircuitTripped(
                    "tts_chars", total, b.char_limit, TTS_CHAR_WINDOW_S, LATCH, unit="characters"
                )
                b.trip_total += 1
                log.error(
                    "TTS circuit breaker TRIPPED: character budget saw %d chars in %ds "
                    "(limit %d). Blocking further calls (latched).",
                    total,
                    int(TTS_CHAR_WINDOW_S),
                    b.char_limit,
                )
                raise b.last_trip
            b.chars.append((t, units))

        if covered:
            assert plan is not None
            plan.used += 1
            b.plan_calls.append(t)
        else:
            b.calls.append(t)


def _evict(b: _Breaker, t: float) -> None:
    horizon = t - b.horizon
    while b.calls and b.calls[0] < horizon:
        b.calls.popleft()
    while b.chars and b.chars[0][0] < t - TTS_CHAR_WINDOW_S:
        b.chars.popleft()
    plan_horizon = t - max(b.horizon, PLAN_WINDOW.seconds)
    while b.plan_calls and b.plan_calls[0] < plan_horizon:
        b.plan_calls.popleft()


def declare_plan(calls: int, label: str, now: float | None = None) -> Plan:
    """Admit a bulk job of ``calls`` paid calls, or raise :class:`PlanRefused`.

    Admission is all-or-nothing and happens before any paid call. The plan must
    fit BOTH the plan allowance and what is left under the hourly ceiling
    (counting calls other live plans have reserved). An open breaker refuses
    too. Close it (or use :func:`work_plan`) to release unused reservation.
    """
    b = _breakers["ai"]
    with b.lock:
        t = _clock(now)
        if t < b.open_until:
            assert b.last_trip is not None
            raise b.last_trip
        _evict(b, t)
        b.plans = [p for p in b.plans if p.remaining(t) > 0]
        reserved = sum(p.remaining(t) for p in b.plans)

        in_plan = [ts for ts in b.plan_calls if ts >= t - PLAN_WINDOW.seconds]
        plan_free = PLAN_WINDOW.limit - len(in_plan) - reserved
        ceiling = b.windows[-1]
        cutoff = t - ceiling.seconds
        ceiling_free = (
            ceiling.limit - _count(b.calls, cutoff) - _count(b.plan_calls, cutoff) - reserved
        )

        if calls > min(plan_free, ceiling_free):
            binding, free, win = (
                (PLAN_WINDOW, plan_free, "plan")
                if plan_free <= ceiling_free
                else (ceiling, ceiling_free, ceiling.name)
            )
            free = max(0, free)
            # Waiting helps only if the missing calls are aged-out history.
            wait: float | None = None
            if calls <= binding.limit:
                missing = calls - free
                stamps = in_plan if win == "plan" else sorted([*b.calls, *b.plan_calls])
                stamps = [ts for ts in stamps if ts >= t - binding.seconds]
                if 0 < missing <= len(stamps):
                    wait = max(1.0, stamps[missing - 1] + binding.seconds - t)
            refusal = PlanRefused(label, calls, free, binding.limit, binding.seconds, wait, win)
            b.last_refusal = refusal
            b.refusal_until = t + _REFUSAL_VISIBLE_S
            log.warning("Work plan refused: %s", refusal)
            raise refusal

        plan = Plan(label=label, declared=calls, expires_at=t + PLAN_WINDOW.seconds)
        b.plans.append(plan)
        return plan


def close_plan(plan: Plan) -> None:
    """Release a plan's unused reservation (idempotent)."""
    with _breakers["ai"].lock:
        plan.closed = True


@contextmanager
def work_plan(calls: int, label: str, now: float | None = None) -> Iterator[Plan]:
    """Declare a plan for the duration of a bulk job."""
    plan = declare_plan(calls, label, now)
    try:
        yield plan
    finally:
        close_plan(plan)


def _window_states(b: _Breaker, t: float, *, ceiling_counts_plans: bool) -> list[dict[str, object]]:
    states: list[dict[str, object]] = []
    for w in b.windows:
        cutoff = t - w.seconds
        count = _count(b.calls, cutoff)
        if ceiling_counts_plans and w is b.windows[-1]:
            count += _count(b.plan_calls, cutoff)
        states.append({"name": w.name, "seconds": w.seconds, "limit": w.limit, "count": count})
    return states


def status(now: float | None = None) -> dict[str, object]:
    """Return a JSON-serializable snapshot of the breaker state for the UI.

    ``windows`` are the AI storm windows (the last one is the latched ceiling,
    counting plan calls too); ``plan`` is the bulk allowance; ``ttsWindows``
    the TTS meter's limits; ``ttsChars`` its hourly character budget with live usage;
    ``refusal`` the notice of a recently refused plan.
    """
    b = _breakers["ai"]
    with b.lock:
        t = _clock(now)
        is_open = t < b.open_until
        windows = _window_states(b, t, ceiling_counts_plans=True)
        plan_used = _count(b.plan_calls, t - PLAN_WINDOW.seconds)
        reserved = sum(p.remaining(t) for p in b.plans)
        refusal = b.last_refusal.to_notice() if b.last_refusal and t < b.refusal_until else None
        tts = _breakers["tts"]
        retry_after: float | None = None
        if is_open and b.open_until != LATCH:
            retry_after = max(0.0, b.open_until - t)
        return {
            "open": is_open,
            "latched": is_open and b.open_until == LATCH,
            "retryAfter": retry_after,
            "reason": str(b.last_trip) if (is_open and b.last_trip) else None,
            "notice": b.last_trip.to_notice() if (is_open and b.last_trip) else None,
            "tripCount": b.trip_total,
            "windows": windows,
            "plan": {
                "seconds": PLAN_WINDOW.seconds,
                "limit": PLAN_WINDOW.limit,
                "used": plan_used,
                "reserved": reserved,
            },
            "refusal": refusal,
            "ttsWindows": [
                {"name": w.name, "seconds": w.seconds, "limit": w.limit} for w in tts.windows
            ],
            "ttsChars": {
                "seconds": TTS_CHAR_WINDOW_S,
                "limit": tts.char_limit,
                "used": sum(n for ts, n in tts.chars if ts >= t - TTS_CHAR_WINDOW_S),
            },
        }


def reset() -> None:
    """Clear all state on every meter and close the breakers (manual recovery / tests)."""
    global _seeded
    with _seed_lock:
        _seeded = False
    for b in _breakers.values():
        b.reset()
