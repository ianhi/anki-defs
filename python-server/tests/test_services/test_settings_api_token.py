"""The server's bearer token must never reach the browser or be set by it."""

from __future__ import annotations

import pytest
from webtest import TestApp

from anki_defs.main import app
from anki_defs.services.settings import get_settings, save_settings
from anki_defs.services.settings_base import get_masked

SERVER_TOKEN = "server-generated-token-1234"


@pytest.fixture
def client():
    return TestApp(app, extra_environ={"REMOTE_ADDR": "127.0.0.1"})


def test_get_masked_omits_api_token() -> None:
    masked = get_masked({"apiToken": SERVER_TOKEN, "openRouterApiKey": ""})
    assert "apiToken" not in masked


def test_settings_response_omits_api_token(client) -> None:
    save_settings({"apiToken": SERVER_TOKEN})
    resp = client.get("/api/settings")
    assert resp.status_code == 200
    assert "apiToken" not in resp.json
    assert SERVER_TOKEN not in resp.text


def test_client_put_cannot_change_api_token(client) -> None:
    save_settings({"apiToken": SERVER_TOKEN})

    resp = client.put_json("/api/settings", {"apiToken": "attacker-token"})
    assert resp.status_code == 200
    assert "apiToken" not in resp.json
    assert get_settings()["apiToken"] == SERVER_TOKEN


def test_client_put_cannot_clear_api_token(client) -> None:
    save_settings({"apiToken": SERVER_TOKEN})

    client.put_json("/api/settings", {"apiToken": ""})
    assert get_settings()["apiToken"] == SERVER_TOKEN


def test_server_save_still_sets_api_token() -> None:
    """ensure_api_token() writes through save_settings directly; that must still work."""
    save_settings({"apiToken": SERVER_TOKEN})
    assert get_settings()["apiToken"] == SERVER_TOKEN
