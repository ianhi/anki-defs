"""/api/auth/token answers only the machine itself, never Tailscale or remote peers."""

from __future__ import annotations

import logging
from typing import Any

import pytest
from webtest import TestApp

from anki_defs.main import app, ensure_api_token
from anki_defs.services import api_token

OLD = "old-token-0123456789"
LOCAL = {"Host": "localhost:3001"}


@pytest.fixture(autouse=True)
def _token() -> None:
    api_token.set_token(OLD)


def client(peer: str = "127.0.0.1") -> Any:  # webtest stubs reject dict params
    return TestApp(app, extra_environ={"REMOTE_ADDR": peer})


@pytest.mark.parametrize(
    ("peer", "forwarded"),
    [
        pytest.param("100.101.102.103", None, id="tailscale-with-valid-token"),
        pytest.param("203.0.113.9", None, id="remote-with-valid-token"),
        pytest.param("127.0.0.1", "100.101.102.103", id="via-proxy-from-tailscale"),
        pytest.param("203.0.113.9", "127.0.0.1", id="remote-spoofing-loopback"),
    ],
)
def test_non_local_peers_can_neither_read_nor_change_token(peer, forwarded):
    headers = {**LOCAL, "Authorization": f"Bearer {OLD}"}
    if forwarded:
        headers["X-Forwarded-For"] = forwarded
    c = client(peer)
    assert c.get("/api/auth/token", headers=headers, expect_errors=True).status_code == 403
    r = c.post_json("/api/auth/token", {"rotate": True}, headers=headers, expect_errors=True)
    assert r.status_code == 403
    assert api_token.get_token() == OLD


def test_loopback_reads_sets_and_rotates():
    c = client()
    assert c.get("/api/auth/token", headers=LOCAL).json == {"token": OLD}
    custom = "my-custom-token-9999"
    assert c.post_json("/api/auth/token", {"token": custom}, headers=LOCAL).json == {
        "token": custom
    }
    rotated = c.post_json("/api/auth/token", {"rotate": True}, headers=LOCAL).json["token"]
    assert rotated != custom
    assert api_token.get_token() == rotated


@pytest.mark.parametrize(
    "bad",
    ["short", "has space in the middle!", "tab\there-0123456789", "naïve-token-0123456789", 12345],
)
def test_custom_token_validation(bad):
    r = client().post_json("/api/auth/token", {"token": bad}, headers=LOCAL, expect_errors=True)
    assert r.status_code == 400
    assert api_token.get_token() == OLD


def test_startup_logs_only_last_four_of_token(caplog):
    api_token.set_token("")
    with caplog.at_level(logging.INFO):
        ensure_api_token()
    token = api_token.get_token()
    assert token and token not in caplog.text
    assert token[-4:] in caplog.text
