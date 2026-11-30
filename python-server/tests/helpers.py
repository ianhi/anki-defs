"""Helpers shared by test modules."""

from __future__ import annotations

import json
from typing import Any


def sse_events(resp: Any) -> list[dict[str, Any]]:
    return [
        json.loads(line[len("data: ") :])
        for line in resp.text.splitlines()
        if line.startswith("data: ")
    ]


def sse_body_events(body: bytes | str) -> list[dict[str, Any]]:
    """Parse an SSE response body into a list of {type, data} events."""
    text = body.decode() if isinstance(body, bytes) else body
    events: list[dict[str, Any]] = []
    for chunk in text.split("\n\n"):
        chunk = chunk.strip()
        if not chunk.startswith("data:"):
            continue
        payload = chunk[len("data:") :].strip()
        if payload:
            events.append(json.loads(payload))
    return events
