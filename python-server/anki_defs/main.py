"""Bottle application — main entry point for the Python server."""

from __future__ import annotations

import logging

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

from .config import (  # noqa: E402
    CLIENT_DIST,
    CONFIG_DIR,
    DB_FILE,
    OLD_CONFIG_DIR,
    SETTINGS_FILE,
    load_dotenv,
)
from .services import anki_connect, api_token, secure_files  # noqa: E402
from .services.request_guard import bind_host  # noqa: E402
from .services.settings import run_startup_migrations  # noqa: E402
from .services.web_app import build_app, make_threaded_server  # noqa: E402

# Load .env files
load_dotenv()

app = build_app(
    anki_connect.engine,
    anki_connect.engine.word_cache,
    "web",
    CLIENT_DIST if CLIENT_DIST.exists() else None,
)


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
    host = host or bind_host()
    run_startup_migrations()
    secure_files.sweep(
        files=[SETTINGS_FILE],
        db_file=DB_FILE,
        private_dirs=[CONFIG_DIR / "backups", CONFIG_DIR / "files"],
        stale_dirs=[OLD_CONFIG_DIR],
    )
    ensure_api_token()

    server = make_threaded_server(host, port, app)
    log.info("Server listening on http://%s:%d", host, port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log.info("Shutting down")
        server.shutdown()
