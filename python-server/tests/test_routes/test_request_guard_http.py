"""HTTP-level tests: the guard is wired into the Bottle app (hooks + CORS)."""

from __future__ import annotations

import socket

import pytest
from webtest import TestApp

from anki_defs.main import app


@pytest.fixture(autouse=True)
def _dns(monkeypatch):
    from anki_defs.services import request_guard as g

    g._verdict_cache.clear()
    monkeypatch.setattr(g, "_resolve", lambda h: ["100.100.1.2"])


def client(peer: str = "127.0.0.1") -> TestApp:
    return TestApp(app, extra_environ={"REMOTE_ADDR": peer})


def test_allowed_request_echoes_origin():
    resp = client().get(
        "/api/health",
        headers={"Host": "localhost:3001", "Origin": "http://localhost:5173"},
    )
    assert resp.status_code == 200
    assert resp.headers["Access-Control-Allow-Origin"] == "http://localhost:5173"
    assert resp.headers["Vary"] == "Origin"


def test_tailscale_ts_net_peer_allowed():
    resp = client("100.100.1.2").get(
        "/api/health",
        headers={"Host": "laptop.tail1.ts.net:3001", "Origin": "http://laptop.tail1.ts.net:5173"},
    )
    assert resp.status_code == 200


def test_csrf_foreign_origin_refused():
    resp = client().post(
        "/api/session/clear",
        headers={"Host": "localhost:3001", "Origin": "https://evil.example"},
        expect_errors=True,
    )
    assert resp.status_code == 403
    assert "Access-Control-Allow-Origin" not in resp.headers


def test_remote_non_tailscale_without_token_refused():
    # The machine's own name passes the Host check, so the token check decides.
    host = socket.gethostname().lower()
    resp = client("203.0.113.9").get(
        "/api/health", headers={"Host": f"{host}:3001"}, expect_errors=True
    )
    assert resp.status_code == 401


@pytest.mark.parametrize("path", ["/", "/index.html"])
def test_static_paths_not_guarded(path: str):
    resp = client().get(path, headers={"Host": "evil.example"}, expect_errors=True)
    assert resp.status_code != 403


def test_preflight_allowed_and_refused():
    ok = client().options(
        "/api/settings",
        headers={"Host": "localhost:3001", "Origin": "http://localhost:5173"},
    )
    assert ok.status_code == 200
    assert ok.headers["Access-Control-Allow-Origin"] == "http://localhost:5173"
    assert "Authorization" in ok.headers["Access-Control-Allow-Headers"]
    bad = client().options(
        "/api/settings",
        headers={"Host": "localhost:3001", "Origin": "https://evil.example"},
        expect_errors=True,
    )
    assert bad.status_code == 403
    assert "Access-Control-Allow-Origin" not in bad.headers
