"""Bottle application for the Anki addon — runs in a daemon thread."""

import json
import mimetypes
import os

from anki_defs._services.request_guard import (
    PREFLIGHT_HEADERS,
    check_preflight,
    check_request,
    cors_headers,
)
from bottle import BaseRequest, Bottle, HTTPResponse, request, response, static_file

mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/svg+xml", ".svg")

BaseRequest.MEMFILE_MAX = 20 * 1024 * 1024  # 20 MB for photo uploads

WEB_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "web")

app = Bottle()

_get_token = None


def configure_auth(get_token_fn):
    global _get_token
    _get_token = get_token_fn


def _reject(rejection):
    return HTTPResponse(
        status=rejection.status,
        body=json.dumps({"error": rejection.message}),
        Content_Type="application/json",
    )


# --- Hooks (thin adapters over the shared request guard) ---


@app.hook("before_request")
def handle_cors_preflight():
    if request.method != "OPTIONS":
        return
    origin = request.get_header("Origin", "")
    if request.path.startswith("/api"):
        rejection = check_preflight(host=request.get_header("Host", ""), origin=origin)
        if rejection:
            raise _reject(rejection)
    raise HTTPResponse(status=200, headers={**cors_headers(origin), **PREFLIGHT_HEADERS})


@app.hook("after_request")
def add_cors_headers():
    for key, value in cors_headers(request.get_header("Origin", "")).items():
        response.set_header(key, value)


@app.hook("before_request")
def check_auth():
    if not request.path.startswith("/api"):
        return
    rejection = check_request(
        host=request.get_header("Host", ""),
        origin=request.get_header("Origin", ""),
        sec_fetch_site=request.get_header("Sec-Fetch-Site", ""),
        peer_ip=request.environ.get("REMOTE_ADDR", ""),
        forwarded_for=request.get_header("X-Forwarded-For", ""),
        authorization=request.get_header("Authorization", ""),
        token=_get_token() if _get_token else None,
        enforce_token=_get_token is not None,
    )
    if rejection:
        raise _reject(rejection)


# --- Error handlers ---


@app.error(404)
def error_404(err):
    response.content_type = "application/json"
    return json.dumps({"error": "Not Found"})


@app.error(500)
def error_500(err):
    response.content_type = "application/json"
    return json.dumps({"error": "Internal Server Error"})


# --- Static file serving with SPA fallback ---


def serve_spa(filepath="index.html"):
    if filepath.startswith("api/"):
        response.status = 404
        response.content_type = "application/json"
        return json.dumps({"error": "Not Found"})

    result = static_file(filepath, root=WEB_DIR)
    if isinstance(result, HTTPResponse) and result.status_code == 404:
        ext = os.path.splitext(filepath)[1]
        if not ext:
            result = static_file("index.html", root=WEB_DIR)

    if isinstance(result, HTTPResponse) and "/assets/" in filepath:
        result.set_header("Cache-Control", "public, max-age=31536000, immutable")
    elif isinstance(result, HTTPResponse):
        result.set_header("Cache-Control", "no-cache")

    return result


def register_spa():
    """Install the SPA catch-all. Must run AFTER every API route is registered:
    Bottle matches dynamic routes in registration order, so an earlier
    ``/<filepath:path>`` would shadow ``/api/anki/notes/<note_id:int>`` and friends."""
    app.route("/", callback=serve_spa)
    app.route("/<filepath:path>", callback=serve_spa)
