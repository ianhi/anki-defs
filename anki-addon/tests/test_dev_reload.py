"""Dev-only reload: gated on the marker, loopback-only, purge keeps the right modules."""

import sys
import types

import pytest
from bottle import Bottle
from webtest import TestApp

import dev_reload


class FakeReloader:
    def __init__(self):
        self.requested = 0

    def request_reload(self):
        self.requested += 1
        return True

    def status(self):
        return {"state": "ok", "reloadedAt": None, "error": None, "traceback": None}


def client(peer, fake):
    app = Bottle()
    dev_reload.register_routes(app, fake)
    return TestApp(app, extra_environ={"REMOTE_ADDR": peer})


def test_marker_gates_dev_install(tmp_path, monkeypatch):
    monkeypatch.setattr(dev_reload, "MARKER", tmp_path / ".dev-install")
    assert not dev_reload.is_dev_install()
    (tmp_path / ".dev-install").touch()
    assert dev_reload.is_dev_install()


@pytest.mark.parametrize(
    ("peer", "headers"),
    [
        ("100.101.1.1", {}),  # Tailscale: trusted elsewhere, not here
        ("203.0.113.9", {"Authorization": "Bearer anything"}),
        ("203.0.113.9", {"X-Forwarded-For": "127.0.0.1"}),  # spoofed loopback
    ],
)
def test_reload_refused_for_non_loopback(peer, headers):
    fake = FakeReloader()
    web = client(peer, fake)
    assert web.post("/api/dev/reload", headers=headers, expect_errors=True).status_code == 403
    assert web.get("/api/dev/reload/status", headers=headers, expect_errors=True).status_code == 403
    assert fake.requested == 0


def test_reload_from_loopback_triggers_reload():
    fake = FakeReloader()
    assert client("127.0.0.1", fake).post("/api/dev/reload").status_code == 202
    assert fake.requested == 1


def test_purge_keeps_package_and_dev_reload(monkeypatch):
    for name in ("anki_defs.fake_a", "anki_defs._services.fake_b"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    purged = dev_reload.purge_modules()
    assert {"anki_defs.fake_a", "anki_defs._services.fake_b"} <= set(purged)
    assert "anki_defs" in sys.modules
    assert "anki_defs.dev_reload" not in purged
