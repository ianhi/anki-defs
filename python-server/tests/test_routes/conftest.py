from __future__ import annotations

import pytest
from webtest import TestApp

from anki_defs.main import app
from anki_defs.services import gateway

from .texts_helpers import _Vision


@pytest.fixture
def vision(monkeypatch: pytest.MonkeyPatch) -> _Vision:
    fake = _Vision()
    monkeypatch.setattr(gateway, "call", fake)
    return fake


@pytest.fixture
def client() -> TestApp:
    return TestApp(app, extra_environ={"REMOTE_ADDR": "127.0.0.1"})
