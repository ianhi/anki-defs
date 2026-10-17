"""The suite's network guard actually blocks real provider traffic."""

import os

import httpx
import pytest

from tests.no_network import NetworkBlocked


def test_real_http_is_blocked_and_provider_keys_are_gone():
    assert "OPENROUTER_API_KEY" not in os.environ
    with pytest.raises(NetworkBlocked):
        httpx.Client().get("https://openrouter.ai/api/v1/models")
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200))) as c:
        assert c.get("https://example.invalid/").status_code == 200
