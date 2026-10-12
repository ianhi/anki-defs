"""API token management — answers only to a peer on this machine.

``GET /api/auth/token`` returns the bearer token, ``POST`` sets a custom one or
rotates to a random one. Unlike every other route, a valid token is not enough:
the effective peer (see ``request_guard.effective_peer``) must be loopback.
Tailscale and remote peers are refused, so a stolen token or a phone on the
tailnet can never read or replace the token.
"""

from __future__ import annotations

from typing import Any

from bottle import request, response

from .. import api_token
from ..request_guard import effective_peer, is_loopback_ip


def _local_only() -> dict[str, str] | None:
    # Never request.remote_addr: Bottle trusts the left-most X-Forwarded-For.
    socket_peer = request.environ.get("REMOTE_ADDR", "")  # pyright: ignore[reportAttributeAccessIssue]
    peer = effective_peer(socket_peer, request.get_header("X-Forwarded-For", ""))
    if is_loopback_ip(peer):
        return None
    response.status = 403
    return {"error": "Token management is available only from this computer"}


def register(app: Any) -> None:
    @app.get("/api/auth/token")
    def get_token() -> dict[str, str]:
        return _local_only() or {"token": api_token.get_token()}

    @app.post("/api/auth/token")
    def set_token() -> dict[str, str]:
        refused = _local_only()
        if refused:
            return refused
        body = request.json or {}
        if body.get("rotate"):
            token = api_token.generate_token()
        else:
            token = body.get("token")
            error = api_token.validate_token(token)
            if error:
                response.status = 400
                return {"error": error}
        api_token.set_token(str(token))
        return {"token": str(token)}
