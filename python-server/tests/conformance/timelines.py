"""Breaker timelines: ``ai_circuit`` driven step by step with an explicit clock.

A case's ``input`` is ``{"steps": [...]}``; the expected value is one outcome per step. Ops:

- ``{"at", "op": "call", "meter"?: "ai"|"tts", "units"?: int, "plan"?: name}`` -> ``"ok"``,
  ``{"exhausted": {label, declared}}`` (the plan has no calls left) or ``{"tripped": ...}``
- ``{"at", "op": "repeat", "count", "every", "call": {...call fields}}`` -> the call outcomes,
  run-length encoded: ``[{"outcome": ..., "times": n}, ...]``
- ``{"at", "op": "declare", "name", "calls", "label"}`` -> ``"ok"``, ``{"refused": ...}`` or
  ``{"tripped": ...}``
- ``{"op": "close", "name"}`` -> ``"ok"``
- ``{"at", "op": "seed", "rows": [[meter, ageSeconds, costUsd], ...]}`` -> ``"ok"``
- ``{"op": "reset"}`` -> ``"ok"``
- ``{"at", "op": "status"}`` -> ``ai_circuit.status()``

Every case starts from a fresh breaker (``reset`` plus a zero trip count).
"""

from __future__ import annotations

from typing import Any

from anki_defs.services import ai_circuit

Json = Any


def _trip(e: ai_circuit.AICircuitTripped) -> Json:
    latched = e.retry_after == ai_circuit.LATCH
    return {
        "tripped": {
            "window": e.window,
            "unit": e.unit,
            "count": e.count,
            "limit": e.limit,
            "seconds": e.seconds,
            "retryAfter": None if latched else e.retry_after,
            "latched": latched,
        }
    }


def _refused(e: ai_circuit.PlanRefused) -> Json:
    return {
        "refused": {
            "window": e.window,
            "requested": e.count,
            "available": e.available,
            "limit": e.limit,
            "seconds": e.seconds,
            "retryAfter": e.retry_after if e.can_wait else None,
        }
    }


def _exhausted(e: ai_circuit.PlanExhausted) -> Json:
    return {"exhausted": {"label": e.label, "declared": e.declared}}


def _fresh() -> None:
    ai_circuit.reset()
    for breaker in ai_circuit._breakers.values():  # pyright: ignore[reportPrivateUsage]
        breaker.trip_total = 0


def _call(step: Json, at: float, plans: dict[str, ai_circuit.Plan]) -> Json:
    plan = plans[step["plan"]] if "plan" in step else None
    try:
        ai_circuit.record_and_check(
            now=at, meter=step.get("meter", "ai"), plan=plan, units=step.get("units", 0)
        )
        return "ok"
    except ai_circuit.PlanExhausted as e:
        return _exhausted(e)
    except ai_circuit.AICircuitTripped as e:
        return _trip(e)


def _rle(outcomes: list[Json]) -> list[Json]:
    runs: list[Json] = []
    for outcome in outcomes:
        if runs and runs[-1]["outcome"] == outcome:
            runs[-1]["times"] += 1
        else:
            runs.append({"outcome": outcome, "times": 1})
    return runs


def run(steps: list[Json]) -> list[Json]:
    _fresh()
    plans: dict[str, ai_circuit.Plan] = {}
    outcomes: list[Json] = []
    try:
        for step in steps:
            op = step["op"]
            if op == "call":
                outcomes.append(_call(step, step["at"], plans))
            elif op == "repeat":
                calls = [
                    _call(step["call"], step["at"] + i * step["every"], plans)
                    for i in range(step["count"])
                ]
                outcomes.append(_rle(calls))
            elif op == "declare":
                try:
                    plans[step["name"]] = ai_circuit.declare_plan(
                        step["calls"], step["label"], now=step["at"]
                    )
                    outcomes.append("ok")
                except ai_circuit.PlanRefused as e:
                    outcomes.append(_refused(e))
                except ai_circuit.AICircuitTripped as e:
                    outcomes.append(_trip(e))
            elif op == "close":
                ai_circuit.close_plan(plans[step["name"]])
                outcomes.append("ok")
            elif op == "seed":
                ai_circuit.seed([tuple(r) for r in step["rows"]], now=step["at"])
                outcomes.append("ok")
            elif op == "reset":
                ai_circuit.reset()
                outcomes.append("ok")
            elif op == "status":
                outcomes.append(ai_circuit.status(now=step["at"]))
            else:
                raise ValueError(f"unknown timeline op {op!r}")
    finally:
        _fresh()
    return outcomes
