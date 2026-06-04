"""Global circuit breaker for outbound *paid* AI requests.

Every paid provider call funnels through ``ai.py``'s dispatch functions,
which call :func:`record_and_check` here BEFORE making the network request.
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


class AICircuitTripped(RuntimeError):
    """Raised when an outbound AI call is blocked by the circuit breaker.

    Subclasses :class:`RuntimeError` so existing ``except RuntimeError``
    handlers degrade gracefully, but carries structured fields so callers
    that care can surface a precise alert to the user.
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
                "paused until you restart the server. Check the Usage page to "
                "see what was being called."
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


# Ordered longest-last so eviction below uses WINDOWS[-1].seconds as horizon.
WINDOWS: tuple[Window, ...] = (
    _window("short", seconds=10, limit=25, cooldown=60),
    _window("medium", seconds=300, limit=120, cooldown=300),
    _window("long", seconds=3600, limit=200, cooldown=LATCH),
)
_HORIZON = max(w.seconds for w in WINDOWS)

_lock = threading.Lock()
_calls: deque[float] = deque()  # monotonic timestamps of accepted calls
_open_until: float = 0.0  # monotonic deadline; LATCH while latched
_last_trip: AICircuitTripped | None = None
_trip_total = 0  # cumulative trips since process start (observability)


def _clock(now: float | None) -> float:
    return time.monotonic() if now is None else now


def record_and_check(now: float | None = None) -> None:
    """Account for one outbound AI call and trip if a window is exceeded.

    Call this immediately before each paid provider request. Raises
    :class:`AICircuitTripped` if the breaker is open (either because this
    call crosses a threshold or because a prior trip is still cooling down).
    The ``now`` argument is for tests; production passes nothing.
    """
    global _open_until, _last_trip, _trip_total

    with _lock:
        t = _clock(now)

        # Open (cooling down or latched)? Fail fast WITHOUT recording — a
        # blocked call makes no network request, so it must not count toward
        # the windows.
        if t < _open_until:
            assert _last_trip is not None
            raise _last_trip

        # A short/medium cooldown has elapsed: close the breaker but KEEP the
        # call history. Clearing it here would reset the longer windows every
        # time a shorter one cools down, so the hourly latch could never
        # accumulate. History drains on its own via eviction below.
        if _open_until:
            _open_until = 0.0
            _last_trip = None

        # Evict timestamps older than the longest window.
        horizon = t - _HORIZON
        while _calls and _calls[0] < horizon:
            _calls.popleft()

        # Check each window counting *this* call as the (n+1)th.
        for w in WINDOWS:
            cutoff = t - w.seconds
            count = sum(1 for ts in _calls if ts >= cutoff) + 1
            if count > w.limit:
                retry_after = w.cooldown
                _open_until = LATCH if retry_after == LATCH else t + retry_after
                _last_trip = AICircuitTripped(w.name, count, w.limit, w.seconds, retry_after)
                _trip_total += 1
                log.error(
                    "AI circuit breaker TRIPPED: %s window saw %d calls "
                    "(limit %d / %ds). Blocking further AI calls (%s).",
                    w.name,
                    count,
                    w.limit,
                    int(w.seconds),
                    "latched" if retry_after == LATCH else f"cooldown {int(retry_after)}s",
                )
                raise _last_trip

        _calls.append(t)


def status(now: float | None = None) -> dict[str, object]:
    """Return a JSON-serializable snapshot of breaker state for the UI."""
    with _lock:
        t = _clock(now)
        is_open = t < _open_until
        windows = []
        for w in WINDOWS:
            cutoff = t - w.seconds
            windows.append(
                {
                    "name": w.name,
                    "seconds": w.seconds,
                    "limit": w.limit,
                    "count": sum(1 for ts in _calls if ts >= cutoff),
                }
            )
        retry_after: float | None = None
        if is_open and _open_until != LATCH:
            retry_after = max(0.0, _open_until - t)
        return {
            "open": is_open,
            "latched": is_open and _open_until == LATCH,
            "retryAfter": retry_after,
            "reason": str(_last_trip) if (is_open and _last_trip) else None,
            "notice": _last_trip.to_notice() if (is_open and _last_trip) else None,
            "tripCount": _trip_total,
            "windows": windows,
        }


def reset() -> None:
    """Clear all state and close the breaker (manual recovery / tests)."""
    global _open_until, _last_trip
    with _lock:
        _calls.clear()
        _open_until = 0.0
        _last_trip = None
