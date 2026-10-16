"""anki-defs: Vocabulary flashcard tool for Anki Desktop.

Runs a local HTTP server inside Anki, serving the React frontend and
implementing the same API contract as the Python/FastAPI backend.
"""

import os
import sys
import threading
import webbrowser
from pathlib import Path

# Add bundled vendor packages (httpx, keyring, bottle, etc.) to import path
_vendor_dir = os.path.join(os.path.dirname(__file__), "_vendor")
if os.path.isdir(_vendor_dir) and _vendor_dir not in sys.path:
    sys.path.insert(0, _vendor_dir)

# D-Bus fix and keyring probe run at import time in settings_base
from anki_defs import dev_reload  # noqa: E402
from aqt import gui_hooks, mw  # noqa: E402
from aqt.qt import QAction, qconnect  # noqa: E402

PORT = 28735


class AnkiDefsAddon:
    def __init__(self):
        self._server = None
        self._thread = None
        # Dev installs only (marker file written by scripts/install-dev.sh).
        self._reloader = None
        if dev_reload.is_dev_install():
            self._reloader = dev_reload.DevReloader(
                stop_server=self.stop_server,
                start_server=self.start_server,
                get_port=self._port,
                run_on_main=lambda fn: mw.taskman.run_on_main(fn),
            )

    def _get_token(self):
        """Return the current API token (called per-request by auth hook)."""
        from anki_defs._services import api_token

        return api_token.get_token()

    def on_profile_loaded(self):
        """Called when user profile is loaded (collection available)."""
        try:
            self.start_server()
        except OSError as e:
            from aqt.utils import showWarning

            showWarning(
                f"anki-defs: Could not start server on port {self._port()}: {e}\n"
                "Check if another instance is running."
            )
            self._server = None
            self._thread = None

    def _port(self):
        config = mw.addonManager.getConfig(__name__) or {}
        return config.get("port", PORT)

    def start_server(self):
        """Build the app and start serving. Raises OSError if the port is taken.

        Re-runnable (the dev hot reload calls it again after purging the
        ``anki_defs.*`` modules), so everything here must be idempotent.
        """
        from anki_defs._services import api_token, log_redaction, secure_files
        from anki_defs._services.request_guard import bind_host
        from anki_defs.config import CONFIG_DIR, DB_FILE

        from .handlers import register_routes
        from .server.app import app, configure_auth
        from .services.settings_service import run_startup_migrations

        # Owner-only, except on the dev install where the other dev user reads it.
        log_redaction.install_for_namespace(
            "anki_defs",
            log_file=CONFIG_DIR / "anki_defs.log",
            file_mode=0o644 if dev_reload.is_dev_install() else 0o600,
        )
        run_startup_migrations()
        secure_files.sweep(
            files=[Path(__file__).resolve().parent / "meta.json"],
            db_file=DB_FILE,
            private_dirs=[CONFIG_DIR / "backups"],
        )
        api_token.ensure_token()
        port = self._port()

        configure_auth(self._get_token)
        if self._reloader is not None:
            dev_reload.register_routes(app, self._reloader)
        register_routes()

        from socketserver import ThreadingMixIn
        from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

        class QuietHandler(WSGIRequestHandler):
            def log_request(self, code="-", size="-"):
                pass

            def handle(self):
                try:
                    super().handle()
                except (ConnectionResetError, BrokenPipeError) as e:
                    # Client disconnected before we could read/write.
                    # Normal with mobile browsers — not worth an error dialog.
                    import logging
                    logging.getLogger("anki_defs.server").debug(
                        "Client disconnected: %s", e
                    )

            def get_stderr(self):
                # Anki's ErrorHandler lacks flush(), which wsgiref requires.
                # Wrap it so error dialogs still work without mutating the original.
                stderr = super().get_stderr()
                if hasattr(stderr, "flush"):
                    return stderr

                class _FlushableWrapper:
                    def write(self, msg):
                        return stderr.write(msg)

                    def writelines(self, lines):
                        for line in lines:
                            stderr.write(line)

                    def flush(self):
                        pass

                return _FlushableWrapper()

        class ThreadedWSGIServer(ThreadingMixIn, WSGIServer):
            daemon_threads = True

        self._server = make_server(
            bind_host(), port, app,
            server_class=ThreadedWSGIServer,
            handler_class=QuietHandler,
        )
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            daemon=True,
        )
        self._thread.start()

    def stop_server(self):
        if self._server:
            if self._thread and self._thread.is_alive():
                self._server.shutdown()
            self._server.server_close()
            self._server = None
        self._thread = None

    def on_profile_will_close(self):
        """Cleanup before profile close."""
        if self._reloader is not None:
            self._reloader.stop_fallback()
        self.stop_server()

    def open_browser(self):
        config = mw.addonManager.getConfig(__name__) or {}
        port = config.get("port", PORT)
        webbrowser.open("http://localhost:{}".format(port))


addon = AnkiDefsAddon()

# Register hooks
gui_hooks.profile_did_open.append(addon.on_profile_loaded)
gui_hooks.profile_will_close.append(addon.on_profile_will_close)

# Add menu item
action = QAction("anki-defs", mw)
qconnect(action.triggered, addon.open_browser)
mw.form.menuTools.addAction(action)
