"""Bottle application — main entry point for the Python server."""

from __future__ import annotations

import json
import logging
import os
import uuid

# Configure logging before importing modules that log at import time
logging.basicConfig(level=logging.INFO, format="%(name)s %(levelname)s: %(message)s")
log = logging.getLogger(__name__)


class _RedactSecretsFilter(logging.Filter):
    """Strip ``key=``/``api_key=`` query params and bearer tokens from logs.

    Defense in depth: httpx logs the full request URL at INFO, which for
    Gemini includes ``?key=<API_KEY>``. We silence httpx below, but any
    other logger that echoes a URL or header is scrubbed here too.
    """

    import re as _re

    _patterns = [
        (_re.compile(r"(?i)([?&](?:key|api_key|token|access_token)=)[^&\s\"']+"), r"\1<redacted>"),
        (_re.compile(r"(?i)(authorization:\s*bearer\s+)\S+"), r"\1<redacted>"),
    ]

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        redacted = msg
        for pat, repl in self._patterns:
            redacted = pat.sub(repl, redacted)
        if redacted != msg:
            record.msg = redacted
            record.args = ()
        return True


# httpx/httpcore log every request URL at INFO — that line carried the Gemini
# API key in plaintext and dominated log volume (millions of lines). Quiet
# them to WARNING; the circuit breaker and route handlers log what matters.
for _noisy in ("httpx", "httpcore"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)

# Apply the redaction filter to the root handler so nothing slips through.
for _h in logging.getLogger().handlers:
    _h.addFilter(_RedactSecretsFilter())

import bottle  # noqa: E402
from bottle import Bottle, HTTPResponse, request, response, static_file  # noqa: E402

# Allow large JSON bodies (base64 images can be several MB)
bottle.BaseRequest.MEMFILE_MAX = 20 * 1024 * 1024  # 20 MB

from .config import CLIENT_DIST, load_dotenv, migrate_config_dir  # noqa: E402
from .middleware.auth import check_auth  # noqa: E402
from .services import anki_connect  # noqa: E402
from .services.routes import (  # noqa: E402
    anki,
    chat,
    pdf,
    photo,
    prompts,
    session,
    settings,
    translate,
    usage,
)
from .services.settings import get_settings, save_settings  # noqa: E402

# Migrate config dir from old name and load .env files
migrate_config_dir()
load_dotenv()

app = Bottle()

# --- CORS ---

ALLOWED_ORIGINS = {
    "http://localhost:5173",
    "http://localhost:3001",
    "http://127.0.0.1:5173",
    "http://127.0.0.1:3001",
}


@app.hook("before_request")
def handle_cors_preflight() -> None:
    if request.method == "OPTIONS":
        origin = request.get_header("Origin", "")
        if origin in ALLOWED_ORIGINS:
            raise HTTPResponse(
                status=200,
                headers={
                    "Access-Control-Allow-Origin": origin,
                    "Access-Control-Allow-Methods": "GET, POST, PUT, DELETE, OPTIONS",
                    "Access-Control-Allow-Headers": "Content-Type, Authorization",
                    "Access-Control-Max-Age": "86400",
                },
            )
        raise HTTPResponse(status=200)


@app.hook("after_request")
def add_cors_headers() -> None:
    origin = request.get_header("Origin", "")
    if origin in ALLOWED_ORIGINS:
        response.set_header("Access-Control-Allow-Origin", origin)


# --- Auth ---


@app.hook("before_request")
def auth_hook() -> None:
    check_auth()


# --- JSON error handler ---


@app.error(404)
def error_404(err: Exception) -> str:
    response.content_type = "application/json"
    return json.dumps({"error": "Not Found"})


@app.error(500)
def error_500(err: Exception) -> str:
    response.content_type = "application/json"
    # Bottle wraps the real exception — extract it
    detail = ""
    exc = getattr(err, "exception", None)
    body = getattr(err, "body", None)
    if exc:
        detail = str(exc)
    elif body:
        detail = str(body)
    if os.environ.get("ANKI_DEFS_DEV") and detail:
        log.error("500 error: %s", detail)
        return json.dumps({"error": detail})
    return json.dumps({"error": "Internal Server Error"})


# --- Platform routes ---


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/platform")
def platform() -> dict:
    return {"platform": "web"}


# --- Mount route modules ---

anki.register(app, anki_connect)
chat.register(app, anki_connect)
pdf.register(app, anki_connect)
photo.register(app, anki_connect)
prompts.register(app)
session.register(app)
translate.register(app)
settings.register(app)
usage.register(app)

# --- Static file serving (production) ---

_WEB_DIR = str(CLIENT_DIST) if CLIENT_DIST.exists() else ""


if _WEB_DIR:

    @app.route("/")
    @app.route("/<filepath:path>")
    def serve_spa(filepath: str = "index.html") -> HTTPResponse:
        result = static_file(filepath, root=_WEB_DIR)
        if isinstance(result, HTTPResponse) and result.status_code == 404:
            ext = os.path.splitext(filepath)[1]
            if not ext:
                result = static_file("index.html", root=_WEB_DIR)
        return result


# --- Startup ---


def ensure_api_token() -> None:
    """Generate API token on first startup."""
    current = get_settings()
    if not current.get("apiToken"):
        token = str(uuid.uuid4())
        save_settings({"apiToken": token})
        log.info("Generated API token: %s", token)
    else:
        log.info("API token: ...%s", current["apiToken"][-4:])


def run(host: str = "0.0.0.0", port: int = 3001) -> None:
    """Run the server with a threaded WSGI backend."""
    from wsgiref.simple_server import WSGIRequestHandler, make_server

    ensure_api_token()

    class QuietHandler(WSGIRequestHandler):
        def log_request(self, code: str | int = "-", size: str | int = "-") -> None:
            pass

    from socketserver import ThreadingMixIn
    from wsgiref.simple_server import WSGIServer

    class ThreadedWSGIServer(ThreadingMixIn, WSGIServer):
        daemon_threads = True

    server = make_server(
        host, port, app, server_class=ThreadedWSGIServer, handler_class=QuietHandler  # type: ignore[arg-type]
    )
    log.info("Server listening on http://%s:%d", host, port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log.info("Shutting down")
        server.shutdown()
