"""Bottle application — main entry point for the Python server."""

from __future__ import annotations

import json
import logging
import os

from .services import log_redaction

# Configure logging before importing modules that log at import time
logging.basicConfig(level=logging.INFO, format="%(name)s %(levelname)s: %(message)s")
log = logging.getLogger(__name__)


# httpx/httpcore log every request URL at INFO — that line carried the Gemini
# API key in plaintext and dominated log volume (millions of lines). Quiet
# them to WARNING; the circuit breaker and route handlers log what matters.
for _noisy in ("httpx", "httpcore"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)

# Apply the redaction filter to the root handler so nothing slips through.
log_redaction.install_on_root_handlers()

import bottle  # noqa: E402
from bottle import Bottle, HTTPResponse, request, response, static_file  # noqa: E402

# Allow large JSON bodies (base64 images can be several MB)
bottle.BaseRequest.MEMFILE_MAX = 20 * 1024 * 1024  # 20 MB

from .config import (  # noqa: E402
    CLIENT_DIST,
    CONFIG_DIR,
    DB_FILE,
    OLD_CONFIG_DIR,
    SETTINGS_FILE,
    load_dotenv,
    migrate_config_dir,
)
from .middleware.auth import check_auth, reject  # noqa: E402
from .services import anki_connect, api_token, secure_files  # noqa: E402
from .services.request_guard import (  # noqa: E402
    PREFLIGHT_HEADERS,
    bind_host,
    check_preflight,
    cors_headers,
)
from .services.routes import (  # noqa: E402
    anki,
    auth,
    chat,
    pdf,
    photo,
    prompts,
    session,
    settings,
    translate,
    usage,
)
from .services.settings import run_startup_migrations  # noqa: E402

# Migrate config dir from old name and load .env files
migrate_config_dir()
load_dotenv()

app = Bottle()

# --- CORS + Auth (shared request guard) ---


@app.hook("before_request")
def handle_cors_preflight() -> None:
    if request.method != "OPTIONS":
        return
    origin = request.get_header("Origin", "")
    if request.path.startswith("/api"):
        rejection = check_preflight(host=request.get_header("Host", ""), origin=origin)
        if rejection:
            raise reject(rejection)
    raise HTTPResponse(status=200, headers={**cors_headers(origin), **PREFLIGHT_HEADERS})


@app.hook("after_request")
def add_cors_headers() -> None:
    for key, value in cors_headers(request.get_header("Origin", "")).items():
        response.set_header(key, value)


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
auth.register(app)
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
    """Generate API token on first startup (never log it in full)."""
    token, generated = api_token.ensure_token()
    log.info(
        "%s API token: ...%s (show or change it in Settings on this computer, "
        "or run `python -m anki_defs token`)",
        "Generated" if generated else "Using",
        token[-4:],
    )


def run(host: str | None = None, port: int = 3001) -> None:
    """Run the server with a threaded WSGI backend."""
    from wsgiref.simple_server import WSGIRequestHandler, make_server

    host = host or bind_host()
    run_startup_migrations()
    secure_files.sweep(
        files=[SETTINGS_FILE],
        db_file=DB_FILE,
        private_dirs=[CONFIG_DIR / "backups"],
        stale_dirs=[OLD_CONFIG_DIR],
    )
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
