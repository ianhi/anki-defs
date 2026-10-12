"""Thin Bottle adapter over the shared request guard."""

from __future__ import annotations

import json

from bottle import HTTPResponse, request

from ..services.request_guard import Rejection, check_request
from ..services.settings import get_settings


def reject(rejection: Rejection) -> HTTPResponse:
    return HTTPResponse(
        status=rejection.status,
        body=json.dumps({"error": rejection.message}),
        Content_Type="application/json",
    )


def check_auth() -> None:
    """Before-request hook: run the shared guard on /api/* requests."""
    if not request.path.startswith("/api"):
        return
    rejection = check_request(
        host=request.get_header("Host", ""),
        origin=request.get_header("Origin", ""),
        sec_fetch_site=request.get_header("Sec-Fetch-Site", ""),
        peer_ip=request.remote_addr or "",
        authorization=request.get_header("Authorization", ""),
        token=get_settings().get("apiToken", ""),
    )
    if rejection:
        raise reject(rejection)
