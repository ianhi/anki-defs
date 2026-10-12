"""Unit tests for the shared request guard (pure functions, no Bottle)."""

from __future__ import annotations

import pytest

from anki_defs.services import request_guard as g
from anki_defs.services.request_guard import check_request, cors_headers

TOKEN = "s3cret-token"
REAL_RESOLVE = g._resolve
DNS = {
    "laptop.tail1234.ts.net": ["100.101.102.103"],
    "funnel.tail9.ts.net": ["198.51.100.7"],
    "mixed.tail9.ts.net": ["100.101.102.103", "198.51.100.7"],
}


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(g.socket, "gethostname", lambda: "Pop-OS.example")
    monkeypatch.delenv(g.ALLOWED_HOSTS_ENV, raising=False)
    g._verdict_cache.clear()
    monkeypatch.setattr(g, "_resolve", lambda h: DNS.get(h, []))


def guard(
    host: str = "localhost:3001",
    origin: str = "",
    sec_fetch_site: str = "",
    peer: str = "127.0.0.1",
    auth: str = "",
    token: str | None = TOKEN,
):
    return check_request(
        host=host,
        origin=origin,
        sec_fetch_site=sec_fetch_site,
        peer_ip=peer,
        authorization=auth,
        token=token,
    )


class TestLegitimateWorkflows:
    @pytest.mark.parametrize("port", [3001, 5173, 28735])
    @pytest.mark.parametrize("name", ["localhost", "127.0.0.1", "[::1]", "pop-os"])
    def test_same_origin_browser_on_desktop_or_phone(self, name: str, port: int):
        origin_host = name
        assert guard(host=f"{name}:{port}", origin=f"http://{origin_host}:{port}") is None

    def test_vite_proxy_host_is_backend_origin_is_page(self):
        assert guard(host="localhost:3001", origin="http://localhost:5173") is None

    def test_vite_proxy_for_phone(self):
        # Phone loads http://pop-os:5173; proxy rewrites Host to localhost:3001.
        assert guard(host="localhost:3001", origin="http://pop-os:5173", peer="127.0.0.1") is None

    @pytest.mark.parametrize(
        "host", ["laptop.tail1234.ts.net:5173", "100.101.102.103:28735", "100.64.0.1", "PoP-oS:1"]
    )
    def test_tailscale_names_and_ips(self, host: str):
        origin = f"http://{host}"
        assert guard(host=host, origin=origin, peer="100.101.102.103") is None

    def test_ts_net_origin_and_host_resolving_to_cgnat(self):
        assert (
            guard(host="laptop.tail1234.ts.net:3001", origin="http://laptop.tail1234.ts.net:5173")
            is None
        )

    def test_short_form_of_own_hostname(self):
        assert guard(host="pop-os.example:3001") is None

    def test_curl_from_localhost_without_origin(self):
        assert guard(host="127.0.0.1:3001") is None

    def test_remote_with_valid_token(self):
        r = guard(host="pop-os:3001", peer="203.0.113.9", auth=f"Bearer {TOKEN}")
        assert r is None

    def test_extra_allowed_hosts_env(self, monkeypatch: pytest.MonkeyPatch):
        assert guard(host="anki.example.org") is not None
        monkeypatch.setenv(g.ALLOWED_HOSTS_ENV, "foo.test, Anki.Example.org")
        assert guard(host="anki.example.org:3001", origin="https://anki.example.org") is None


class TestAttacksRefused:
    def test_csrf_post_from_loopback_with_foreign_origin(self):
        r = guard(host="localhost:28735", origin="https://evil.example", peer="127.0.0.1")
        assert r is not None and r.status == 403

    def test_dns_rebinding_host_no_origin(self):
        r = guard(host="evil.example:28735", origin="", peer="127.0.0.1")
        assert r is not None and r.status == 403

    def test_cross_site_fetch_metadata_without_origin(self):
        r = guard(sec_fetch_site="cross-site")
        assert r is not None and r.status == 403

    @pytest.mark.parametrize("site", ["same-origin", "same-site", "none", ""])
    def test_other_fetch_metadata_values_allowed(self, site: str):
        assert guard(sec_fetch_site=site) is None

    def test_null_origin(self):
        r = guard(origin="null")
        assert r is not None and r.status == 403

    def test_remote_without_token(self):
        r = guard(host="pop-os:3001", peer="203.0.113.9")
        assert r is not None and r.status == 401

    def test_remote_wrong_token(self):
        r = guard(host="pop-os:3001", peer="203.0.113.9", auth="Bearer nope")
        assert r is not None and r.status == 401

    def test_remote_no_token_configured(self):
        r = guard(host="pop-os:3001", peer="203.0.113.9", token="")
        assert r is not None and r.status == 401

    def test_empty_host(self):
        r = guard(host="")
        assert r is not None and r.status == 403

    @pytest.mark.parametrize(
        "host", ["localhost.evil.example", "evil.ts.net.evil.example", "100.200.1.1", "[::2]"]
    )
    def test_lookalike_hosts(self, host: str):
        r = guard(host=host)
        assert r is not None and r.status == 403

    def test_host_checked_before_token(self):
        r = guard(host="evil.example", peer="203.0.113.9")
        assert r is not None and r.status == 403


class TestTsNet:
    def test_funnel_origin_from_loopback_refused(self):
        r = guard(host="localhost:28735", origin="https://funnel.tail9.ts.net")
        assert r is not None and r.status == 403

    def test_funnel_host_refused(self):
        r = guard(host="funnel.tail9.ts.net:3001")
        assert r is not None and r.status == 403

    def test_mixed_resolution_refused(self):
        r = guard(host="mixed.tail9.ts.net")
        assert r is not None and r.status == 403

    def test_unresolvable_refused(self):
        r = guard(host="nope.tail9.ts.net")
        assert r is not None and r.status == 403

    def test_cache_prevents_second_lookup(self, monkeypatch: pytest.MonkeyPatch):
        calls: list[str] = []

        def fake(h: str) -> list[str]:
            calls.append(h)
            return ["100.64.1.1"]

        monkeypatch.setattr(g, "_resolve", fake)
        assert guard(host="a.tail1.ts.net") is None
        assert guard(host="a.tail1.ts.net") is None
        assert calls == ["a.tail1.ts.net"]

    def test_cache_is_bounded(self, monkeypatch: pytest.MonkeyPatch):
        for i in range(g._CACHE_MAX * 2):
            guard(host=f"x{i}.tail1.ts.net")
        assert len(g._verdict_cache) <= g._CACHE_MAX

    def test_env_listed_ts_net_allowed_without_lookup(self, monkeypatch: pytest.MonkeyPatch):
        def boom(h: str) -> list[str]:
            raise AssertionError("no lookup expected")

        monkeypatch.setattr(g, "_resolve", boom)
        monkeypatch.setenv(g.ALLOWED_HOSTS_ENV, "funnel.tail9.ts.net")
        assert guard(host="funnel.tail9.ts.net") is None

    def test_resolver_catches_only_resolver_errors(self, monkeypatch: pytest.MonkeyPatch):
        def raising(*a, **k):
            raise g.socket.gaierror("fail")

        monkeypatch.setattr(g.socket, "getaddrinfo", raising)
        assert REAL_RESOLVE("x.ts.net") == []


class TestCors:
    def test_echoes_allowed_origin(self):
        h = cors_headers("http://pop-os:5173")
        assert h["Access-Control-Allow-Origin"] == "http://pop-os:5173"
        assert h["Vary"] == "Origin"

    def test_no_acao_for_foreign_or_null_or_missing(self):
        for origin in ("https://evil.example", "null", ""):
            assert "Access-Control-Allow-Origin" not in cors_headers(origin)

    def test_preflight_checks(self):
        assert g.check_preflight(host="localhost:3001", origin="http://localhost:5173") is None
        r = g.check_preflight(host="localhost:3001", origin="https://evil.example")
        assert r is not None and r.status == 403
