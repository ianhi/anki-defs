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
"""

from __future__ import annotations

import logging
import os
import threading
import time
from collections import deque
from dataclasses import dataclass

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
        self, window: str, count: int, limit: int, seconds: float, retry_after: float
    ) -> None:
        self.window = window
        self.count = count
        self.limit = limit
        self.seconds = seconds
        self.retry_after = retry_after  # seconds until auto-reset; inf = latched
        when = "manual reset required" if retry_after == LATCH else f"retry in ~{int(retry_after)}s"
        super().__init__(
            f"AI request blocked by circuit breaker: {count} calls in "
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
        rate = f"{self.count} AI requests in {int(self.seconds)} seconds"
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


# Ordered longest-last so eviction below uses windows[-1].seconds as horizon.
WINDOWS: tuple[Window, ...] = (
    _window("short", seconds=10, limit=25, cooldown=60),
    _window("medium", seconds=300, limit=120, cooldown=300),
    _window("long", seconds=3600, limit=200, cooldown=LATCH),
)

# TTS fragments are cheap and a single bulk card creation legitimately makes
# many sequential calls, so the TTS meter has its own, higher limits. The
# long window still latches: thousands of TTS calls in an hour is a loop.
TTS_WINDOWS: tuple[Window, ...] = (
    _window("tts_short", seconds=10, limit=60, cooldown=60),
    _window("tts_medium", seconds=300, limit=600, cooldown=300),
    _window("tts_long", seconds=3600, limit=2000, cooldown=LATCH),
)


class _Breaker:
    """Sliding-window state for one meter."""

    def __init__(self, windows: tuple[Window, ...]) -> None:
        self.windows = windows
        self.horizon = max(w.seconds for w in windows)
        self.lock = threading.Lock()
        self.calls: deque[float] = deque()  # monotonic timestamps of accepted calls
        self.open_until = 0.0  # monotonic deadline; LATCH while latched
        self.last_trip: AICircuitTripped | None = None
        self.trip_total = 0  # cumulative trips since process start (observability)

    def reset(self) -> None:
        with self.lock:
            self.calls.clear()
            self.open_until = 0.0
            self.last_trip = None


_breakers: dict[str, _Breaker] = {
    "ai": _Breaker(WINDOWS),
    "tts": _Breaker(TTS_WINDOWS),
}


def _clock(now: float | None) -> float:
    return time.monotonic() if now is None else now


def record_and_check(now: float | None = None, meter: str = "ai") -> None:
    """Account for one outbound paid call and trip if a window is exceeded.

    Call this immediately before each paid provider request (the gateway
    does; nothing else should). Raises :class:`AICircuitTripped` if the
    breaker is open (either because this call crosses a threshold or because
    a prior trip is still cooling down). ``meter`` selects the independent
    window set (``"ai"`` or ``"tts"``). The ``now`` argument is for tests;
    production passes nothing.
    """
    b = _breakers[meter]

    with b.lock:
        t = _clock(now)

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
        horizon = t - b.horizon
        while b.calls and b.calls[0] < horizon:
            b.calls.popleft()

        # Check each window counting *this* call as the (n+1)th.
        for w in b.windows:
            cutoff = t - w.seconds
            count = sum(1 for ts in b.calls if ts >= cutoff) + 1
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

        b.calls.append(t)


def status(now: float | None = None) -> dict[str, object]:
    """Return a JSON-serializable snapshot of the AI breaker state for the UI."""
    b = _breakers["ai"]
    with b.lock:
        t = _clock(now)
        is_open = t < b.open_until
        windows = []
        for w in b.windows:
            cutoff = t - w.seconds
            windows.append(
                {
                    "name": w.name,
                    "seconds": w.seconds,
                    "limit": w.limit,
                    "count": sum(1 for ts in b.calls if ts >= cutoff),
                }
            )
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
        }


def reset() -> None:
    """Clear all state on every meter and close the breakers (manual recovery / tests)."""
    for b in _breakers.values():
        b.reset()
