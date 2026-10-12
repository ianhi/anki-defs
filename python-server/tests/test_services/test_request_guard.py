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


ALLOWED = [
    pytest.param(
        dict(host="localhost:3001", origin="http://localhost:3001"), id="desktop-same-origin"
    ),
    pytest.param(dict(host="[::1]:5173", origin="http://[::1]:5173"), id="ipv6-loopback"),
    pytest.param(dict(host="pop-os:28735", origin="http://pop-os:28735"), id="own-hostname"),
    pytest.param(dict(host="pop-os.example:3001"), id="own-hostname-short-form"),
    pytest.param(dict(host="localhost:3001", origin="http://pop-os:5173"), id="vite-proxy-phone"),
    pytest.param(dict(host="127.0.0.1:3001"), id="curl-no-origin"),
    pytest.param(
        dict(
            host="100.101.102.103:28735",
            origin="http://100.101.102.103:28735",
            peer="100.101.102.103",
        ),
        id="tailscale-ip",
    ),
    pytest.param(
        dict(host="laptop.tail1234.ts.net:3001", origin="http://laptop.tail1234.ts.net:5173"),
        id="ts-net-resolving-to-cgnat",
    ),
    pytest.param(
        dict(host="pop-os:3001", peer="203.0.113.9", auth=f"Bearer {TOKEN}"),
        id="remote-valid-token",
    ),
    pytest.param(dict(sec_fetch_site="same-origin"), id="fetch-site-same-origin"),
    pytest.param(dict(sec_fetch_site="none"), id="fetch-site-none"),
]

REFUSED = [
    pytest.param(
        dict(host="localhost:28735", origin="https://evil.example"), 403, id="csrf-foreign-origin"
    ),
    pytest.param(dict(host="evil.example:28735"), 403, id="dns-rebinding"),
    pytest.param(dict(sec_fetch_site="cross-site"), 403, id="cross-site"),
    pytest.param(dict(origin="null"), 403, id="null-origin"),
    pytest.param(dict(host=""), 403, id="empty-host"),
    pytest.param(dict(host="localhost.evil.example"), 403, id="lookalike-localhost"),
    pytest.param(dict(host="evil.ts.net.evil.example"), 403, id="lookalike-ts-net"),
    pytest.param(dict(host="100.200.1.1"), 403, id="outside-cgnat"),
    pytest.param(dict(host="[::2]"), 403, id="non-loopback-ipv6"),
    pytest.param(
        dict(host="evil.example", peer="203.0.113.9"), 403, id="host-checked-before-token"
    ),
    pytest.param(dict(host="pop-os:3001", peer="203.0.113.9"), 401, id="remote-no-token"),
    pytest.param(
        dict(host="pop-os:3001", peer="203.0.113.9", auth="Bearer nope"),
        401,
        id="remote-wrong-token",
    ),
    pytest.param(
        dict(host="pop-os:3001", peer="203.0.113.9", token=""), 401, id="remote-token-unconfigured"
    ),
    pytest.param(
        dict(host="localhost:28735", origin="https://funnel.tail9.ts.net"), 403, id="funnel-origin"
    ),
    pytest.param(dict(host="funnel.tail9.ts.net:3001"), 403, id="ts-net-resolving-public"),
    pytest.param(dict(host="mixed.tail9.ts.net"), 403, id="ts-net-mixed-resolution"),
    pytest.param(dict(host="nope.tail9.ts.net"), 403, id="ts-net-unresolvable"),
]


@pytest.mark.parametrize("kwargs", ALLOWED)
def test_allowed_workflows(kwargs):
    assert guard(**kwargs) is None


@pytest.mark.parametrize(("kwargs", "status"), REFUSED)
def test_refused(kwargs, status):
    r = guard(**kwargs)
    assert r is not None and r.status == status


def test_extra_allowed_hosts_env(monkeypatch: pytest.MonkeyPatch):
    assert guard(host="anki.example.org") is not None
    monkeypatch.setenv(g.ALLOWED_HOSTS_ENV, "foo.test, Anki.Example.org")
    assert guard(host="anki.example.org:3001", origin="https://anki.example.org") is None


def test_env_listed_ts_net_allowed_without_lookup(monkeypatch: pytest.MonkeyPatch):
    def boom(h: str) -> list[str]:
        raise AssertionError("no lookup expected")

    monkeypatch.setattr(g, "_resolve", boom)
    monkeypatch.setenv(g.ALLOWED_HOSTS_ENV, "funnel.tail9.ts.net")
    assert guard(host="funnel.tail9.ts.net") is None


def test_ts_net_cache_prevents_second_lookup(monkeypatch: pytest.MonkeyPatch):
    calls: list[str] = []

    def fake(h: str) -> list[str]:
        calls.append(h)
        return ["100.64.1.1"]

    monkeypatch.setattr(g, "_resolve", fake)
    assert guard(host="a.tail1.ts.net") is None
    assert guard(host="a.tail1.ts.net") is None
    assert calls == ["a.tail1.ts.net"]


def test_ts_net_cache_is_bounded():
    for i in range(g._CACHE_MAX * 2):
        guard(host=f"x{i}.tail1.ts.net")
    assert len(g._verdict_cache) <= g._CACHE_MAX


def test_resolver_catches_only_resolver_errors(monkeypatch: pytest.MonkeyPatch):
    def raising(*a, **k):
        raise g.socket.gaierror("fail")

    monkeypatch.setattr(g.socket, "getaddrinfo", raising)
    assert REAL_RESOLVE("x.ts.net") == []


def test_cors_echoes_allowed_origin_only():
    h = cors_headers("http://pop-os:5173")
    assert h["Access-Control-Allow-Origin"] == "http://pop-os:5173"
    assert h["Vary"] == "Origin"
    for origin in ("https://evil.example", "null", ""):
        assert "Access-Control-Allow-Origin" not in cors_headers(origin)


def test_preflight_checks():
    assert g.check_preflight(host="localhost:3001", origin="http://localhost:5173") is None
    r = g.check_preflight(host="localhost:3001", origin="https://evil.example")
    assert r is not None and r.status == 403
