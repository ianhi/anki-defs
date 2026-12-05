"""The one Bottle app both servers run: request guard, CORS, errors, every route, the SPA.

python-server (``main.py``) and the Anki add-on (``server/app.py``) each call
:func:`build_app` with their ``AnkiEngine`` and serve the result with
:func:`make_threaded_server`. Nothing about request handling is per-platform, so the two
cannot drift; a platform only chooses its engine, its platform name, where the built client
lives and any dev-only routes.
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Callable
from pathlib import Path
from socketserver import ThreadingMixIn
from typing import Any
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

import bottle
from bottle import Bottle, HTTPResponse, request, response, static_file

from . import api_token
from .request_guard import (
    PREFLIGHT_HEADERS,
    Rejection,
    check_preflight,
    check_request,
    cors_headers,
)
from .routes import (
    anki,
    auth,
    chat,
    common,
    names,
    pdf,
    photo,
    prompts,
    session,
    settings,
    story,
    texts,
    translate,
    usage,
)
from .routes._protocol import AnkiBackend, WordCacheBackend

log = logging.getLogger(__name__)

# Large JSON / multipart bodies: base64 photos can be several MB.
bottle.BaseRequest.MEMFILE_MAX = 20 * 1024 * 1024


def _reject(rejection: Rejection) -> HTTPResponse:
    return HTTPResponse(
        status=rejection.status,
        body=json.dumps({"error": rejection.message}),
        Content_Type="application/json",
    )


def _install_guard(app: Bottle) -> None:
    @app.hook("before_request")
    def handle_cors_preflight() -> None:
        if request.method != "OPTIONS":
            return
        origin = request.get_header("Origin", "")
        if request.path.startswith("/api"):
            rejection = check_preflight(host=request.get_header("Host", ""), origin=origin)
            if rejection:
                raise _reject(rejection)
        raise HTTPResponse(status=200, headers={**cors_headers(origin), **PREFLIGHT_HEADERS})

    @app.hook("after_request")
    def add_cors_headers() -> None:
        for key, value in cors_headers(request.get_header("Origin", "")).items():
            response.set_header(key, value)

    @app.hook("before_request")
    def check_auth() -> None:
        if not request.path.startswith("/api"):
            return
        # TCP peer, never request.remote_addr (Bottle trusts the left-most XFF).
        socket_peer = request.environ.get("REMOTE_ADDR", "")  # pyright: ignore[reportAttributeAccessIssue]
        rejection = check_request(
            peer_ip=socket_peer,
            host=request.get_header("Host", ""),
            origin=request.get_header("Origin", ""),
            sec_fetch_site=request.get_header("Sec-Fetch-Site", ""),
            forwarded_for=request.get_header("X-Forwarded-For", ""),
            authorization=request.get_header("Authorization", ""),
            token=api_token.get_token(),
        )
        if rejection:
            raise _reject(rejection)


def _install_errors(app: Bottle) -> None:
    @app.error(404)
    def error_404(err: Exception) -> str:
        response.content_type = "application/json"
        return json.dumps({"error": "Not Found"})

    @app.error(405)
    def error_405(err: Exception) -> str:
        # A method no route answers (the API has no DELETE) is answered like any unknown route.
        response.status = 404
        response.content_type = "application/json"
        return json.dumps({"error": "Not Found"})

    @app.error(500)
    def error_500(err: Exception) -> str:
        response.content_type = "application/json"
        # Bottle wraps the real exception; show it only in dev.
        exc = getattr(err, "exception", None)
        detail = str(exc) if exc else str(getattr(err, "body", "") or "")
        if os.environ.get("ANKI_DEFS_DEV") and detail:
            log.error("500 error: %s", detail)
            return json.dumps({"error": detail})
        return json.dumps({"error": "Internal Server Error"})


def _install_spa(app: Bottle, web_dir: Path) -> None:
    root = str(web_dir)

    def serve_spa(filepath: str = "index.html") -> Any:
        if filepath.startswith("api/"):
            response.status = 404
            response.content_type = "application/json"
            return json.dumps({"error": "Not Found"})
        result = static_file(filepath, root=root)
        if isinstance(result, HTTPResponse) and result.status_code == 404:
            if not os.path.splitext(filepath)[1]:
                result = static_file("index.html", root=root)
        if isinstance(result, HTTPResponse):
            immutable = "/assets/" in filepath  # Vite's content-hashed bundles
            result.set_header(
                "Cache-Control", "public, max-age=31536000, immutable" if immutable else "no-cache"
            )
        return result

    app.route("/", callback=serve_spa)
    app.route("/<filepath:path>", callback=serve_spa)


def build_app(
    engine: AnkiBackend,
    word_cache: WordCacheBackend,
    platform: str,
    web_dir: Path | None,
    extra_routes: Callable[[Bottle], None] | None = None,
) -> Bottle:
    """The full app. ``web_dir`` is the built client (``None``: API only, e.g. Vite dev).

    ``extra_routes`` (dev-only routes) are added before the SPA catch-all, which must come
    last: Bottle matches dynamic routes in registration order, so an earlier
    ``/<filepath:path>`` would shadow ``/api/anki/notes/<note_id:int>`` and friends.
    """
    app = Bottle()
    _install_guard(app)
    _install_errors(app)

    common.register(app, platform)  # health/platform + AICircuitTripped -> 429
    anki.register(app, engine, word_cache)
    auth.register(app)
    chat.register(app, engine)
    names.register(app)
    pdf.register(app, engine)
    photo.register(app, engine)
    prompts.register(app)
    session.register(app)
    settings.register(app)
    story.register(app, engine)
    texts.register(app)
    translate.register(app)
    usage.register(app)
    if extra_routes is not None:
        extra_routes(app)

    if web_dir is not None and web_dir.is_dir():
        _install_spa(app, web_dir)
    return app


class _QuietHandler(WSGIRequestHandler):
    def log_request(self, code: int | str = "-", size: int | str = "-") -> None:
        pass

    def handle(self) -> None:
        try:
            super().handle()
        except (ConnectionResetError, BrokenPipeError) as e:
            # The client went away mid-request: normal with mobile browsers.
            log.debug("Client disconnected: %s", e)

    def get_stderr(self) -> Any:
        # wsgiref needs flush(); Anki's error handler (the add-on's stderr) lacks it.
        stderr = super().get_stderr()
        if hasattr(stderr, "flush"):
            return stderr

        class _Flushable:
            def write(self, msg: str) -> Any:
                return stderr.write(msg)

            def writelines(self, lines: list[str]) -> None:
                for line in lines:
                    stderr.write(line)

            def flush(self) -> None:
                pass

        return _Flushable()


class _ThreadedWSGIServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True


def make_threaded_server(host: str, port: int, app: Bottle) -> WSGIServer:
    """A threaded WSGI server for ``app`` (raises ``OSError`` when the port is taken)."""
    return make_server(
        host,
        port,
        app,
        server_class=_ThreadedWSGIServer,
        handler_class=_QuietHandler,
    )
