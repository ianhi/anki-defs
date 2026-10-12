"""HTTP-level tests: the guard is wired into the Bottle app (hooks + CORS)."""

from __future__ import annotations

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


class TestHttpGuard:
    def test_localhost_curl_ok(self):
        assert client().get("/api/health", headers={"Host": "localhost:3001"}).status_code == 200

    def test_vite_proxy_origin_allowed_and_echoed(self):
        resp = client().get(
            "/api/health",
            headers={"Host": "localhost:3001", "Origin": "http://localhost:5173"},
        )
        assert resp.headers["Access-Control-Allow-Origin"] == "http://localhost:5173"
        assert resp.headers["Vary"] == "Origin"

    def test_tailscale_phone_ok(self):
        resp = client("100.100.1.2").get(
            "/api/health",
            headers={
                "Host": "laptop.tail1.ts.net:3001",
                "Origin": "http://laptop.tail1.ts.net:5173",
            },
        )
        assert resp.status_code == 200

    def test_csrf_foreign_origin_refused(self):
        resp = client().post(
            "/api/session/clear",
            headers={"Host": "localhost:3001", "Origin": "https://evil.example"},
            expect_errors=True,
        )
        assert resp.status_code == 403
        assert "Access-Control-Allow-Origin" not in resp.headers

    def test_rebinding_refused(self):
        resp = client().get(
            "/api/health", headers={"Host": "evil.example:3001"}, expect_errors=True
        )
        assert resp.status_code == 403

    def test_cross_site_refused(self):
        resp = client().get(
            "/api/health",
            headers={"Host": "localhost:3001", "Sec-Fetch-Site": "cross-site"},
            expect_errors=True,
        )
        assert resp.status_code == 403

    def test_null_origin_refused(self):
        resp = client().get(
            "/api/health",
            headers={"Host": "localhost:3001", "Origin": "null"},
            expect_errors=True,
        )
        assert resp.status_code == 403

    def test_remote_non_tailscale_without_token_refused(self):
        resp = client("203.0.113.9").get(
            "/api/health", headers={"Host": "pop-os:3001"}, expect_errors=True
        )
        assert resp.status_code == 401

    @pytest.mark.parametrize("path", ["/", "/index.html"])
    def test_static_paths_not_guarded(self, path: str):
        resp = client().get(path, headers={"Host": "evil.example"}, expect_errors=True)
        assert resp.status_code != 403


class TestPreflight:
    def test_allowed_origin(self):
        resp = client().options(
            "/api/settings",
            headers={"Host": "localhost:3001", "Origin": "http://localhost:5173"},
        )
        assert resp.status_code == 200
        assert resp.headers["Access-Control-Allow-Origin"] == "http://localhost:5173"
        assert "Authorization" in resp.headers["Access-Control-Allow-Headers"]

    def test_foreign_origin_refused(self):
        resp = client().options(
            "/api/settings",
            headers={"Host": "localhost:3001", "Origin": "https://evil.example"},
            expect_errors=True,
        )
        assert resp.status_code == 403
        assert "Access-Control-Allow-Origin" not in resp.headers
