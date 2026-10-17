"""Autouse guard: tests must never reach a real paid provider.

Imported by python-server/tests/conftest.py and anki-addon/tests/conftest.py (the add-on
shares the same services). Real outbound HTTP from httpx's own transports raises, so a
mis-mocked test fails loudly instead of spending money. ``httpx.MockTransport`` and
tests that replace a client or provider are unaffected.
"""

from __future__ import annotations

import httpx
import pytest

PROVIDER_KEY_ENV_VARS = (
    "OPENROUTER_API_KEY",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "GOOGLE_APPLICATION_CREDENTIALS",
    "ELEVENLABS_API_KEY",
)


class NetworkBlocked(AssertionError):
    """A test tried to make a real outbound HTTP request."""


def _blocked(*args: object, **kwargs: object) -> None:
    request = args[1] if len(args) > 1 else None
    url = getattr(request, "url", "?")
    raise NetworkBlocked(f"test attempted a real outbound HTTP request to {url}")


@pytest.fixture(autouse=True)
def _no_real_network(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in PROVIDER_KEY_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", _blocked)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", _blocked)
