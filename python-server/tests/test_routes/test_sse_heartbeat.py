"""An idle SSE stream writes heartbeats so a client disconnect cancels the worker promptly."""

from __future__ import annotations

import queue
import threading
from collections.abc import Generator
from types import SimpleNamespace
from typing import Any, cast

import pytest

from anki_defs.services.routes import _helpers


def test_idle_stream_heartbeats_and_closing_it_sets_cancel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(_helpers, "STREAM_HEARTBEAT_SECONDS", 0.02)
    seen: dict[str, threading.Event] = {}
    started = threading.Event()

    def silent_worker(_q: queue.Queue[str | None], cancel: threading.Event) -> None:
        seen["cancel"] = cancel
        started.set()
        cancel.wait(5)  # a long silent AI call that only stops when cancelled

    response: Any = SimpleNamespace(set_header=lambda *a: None)
    stream = cast(Generator[str], _helpers.sse_stream(response, silent_worker))

    assert next(stream) == ": ping\n\n"
    assert started.wait(1)
    assert not seen["cancel"].is_set()
    stream.close()  # what the WSGI server does when the heartbeat write fails
    assert seen["cancel"].wait(1)
