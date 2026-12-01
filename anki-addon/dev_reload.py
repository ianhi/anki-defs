"""Dev-only hot reload for the add-on (``POST /api/dev/reload``).

Only active when the ``.dev-install`` marker (written by scripts/install-dev.sh,
refused by the packaging scripts) sits next to this file.

This module is the one part of the add-on that is NOT purged on reload: it holds
the reload state and the fallback server, which must survive a broken import of
everything else. Keep it stdlib-only at import time (no ``anki_defs`` submodules,
no bottle). Changes to it, like changes to the top-level ``__init__.py``, need an
Anki restart.

Reload sequence (runs on Anki's main thread after the 202 response):
  stop server -> sync ``_services/`` symlinks -> purge ``anki_defs.*`` modules
  -> start server again. The sync links files added to python-server's
  ``services/`` since install-dev.sh ran, so new modules don't need a reinstall.
If that raises, a stdlib fallback server takes over the port so the failure can be
read (``GET /api/dev/reload/status``) and retried (``POST /api/dev/reload``).
"""

from __future__ import annotations

import ipaddress
import json
import logging
import sys
import threading
import traceback
from collections.abc import Callable
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

log = logging.getLogger("anki_defs.dev_reload")

MARKER = Path(__file__).resolve().parent / ".dev-install"
RELOAD_PATH = "/api/dev/reload"
STATUS_PATH = "/api/dev/reload/status"

# Never purged: the package itself (holds the addon instance and hooks) and this module.
_KEEP = {"anki_defs", "anki_defs.dev_reload"}


def is_dev_install() -> bool:
    return MARKER.is_file()


def purge_modules() -> list[str]:
    """Drop every ``anki_defs.*`` submodule so the next import re-reads from disk."""
    names = [m for m in list(sys.modules) if m.startswith("anki_defs.") and m not in _KEEP]
    for name in names:
        del sys.modules[name]
    # Parent-package attributes for dropped submodules are rebound on re-import.
    import importlib

    importlib.invalidate_caches()
    return names


# Same exclusions as scripts/install-dev.sh: top-level only (the add-on ships its own
# settings wrapper and has no AnkiConnect); same-named files in subpackages are real.
_SKIP_TOP_LEVEL = {"settings.py", "anki_connect.py"}


def sync_service_links(services_dst: Path | None = None) -> tuple[int, int]:
    """Mirror python-server's ``services/**/*.py`` into ``_services/`` as symlinks.

    The source is found from an existing link, so this is a no-op for a packaged
    add-on (real files, no links). Adds missing links and removes dangling ones.
    Returns ``(added, removed)``.
    """
    dst_root = services_dst or Path(__file__).resolve().parent / "_services"
    anchor = dst_root / "ai.py"
    if not anchor.is_symlink():
        return 0, 0
    src_root = anchor.resolve().parent
    added = removed = 0
    for src in src_root.rglob("*.py"):
        rel = src.relative_to(src_root)
        if "__pycache__" in rel.parts or (len(rel.parts) == 1 and rel.name in _SKIP_TOP_LEVEL):
            continue
        dst = dst_root / rel
        if not dst.exists() and not dst.is_symlink():
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.symlink_to(src)
            added += 1
    for link in dst_root.rglob("*.py"):
        if link.is_symlink() and not link.exists():
            link.unlink()
            removed += 1
    return added, removed


class DevReloader:
    def __init__(
        self,
        *,
        stop_server: Callable[[], None],
        start_server: Callable[[], None],
        get_port: Callable[[], int],
        run_on_main: Callable[[Callable[[], None]], None],
    ) -> None:
        self._stop_server = stop_server
        self._start_server = start_server
        self._get_port = get_port
        self._run_on_main = run_on_main
        self._lock = threading.Lock()
        self._state: dict[str, Any] = {
            "state": "ok",
            "reloadedAt": None,
            "error": None,
            "traceback": None,
        }
        self._fallback: ThreadingHTTPServer | None = None

    def status(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._state)

    def request_reload(self) -> bool:
        """Mark reloading and schedule the reload on the main thread.

        False when one is already pending or running (the caller still answers 202).
        """
        with self._lock:
            if self._state["state"] == "reloading":
                return False
            self._state.update(state="reloading", error=None, traceback=None)
        self._run_on_main(self._reload)
        return True

    def stop_fallback(self) -> None:
        fallback, self._fallback = self._fallback, None
        if fallback is not None:
            fallback.shutdown()
            fallback.server_close()

    def _set(self, **fields: Any) -> None:
        with self._lock:
            self._state.update(fields)

    def _reload(self) -> None:
        # Deliberately broad: import-time errors in edited user code are arbitrary
        # (SyntaxError, AttributeError, ...) and must never escape into Anki's error dialog.
        try:
            self.stop_fallback()
            self._stop_server()
            added, removed = sync_service_links()
            purged = purge_modules()
            self._start_server()
            log.info(
                "dev reload ok (%d modules purged, %d links added, %d removed)",
                len(purged),
                added,
                removed,
            )
            self._set(state="ok", reloadedAt=_now(), error=None, traceback=None)
        except Exception as exc:  # noqa: BLE001 - see comment above the try
            tb = traceback.format_exc()
            # WARNING, not ERROR: ERROR reaches stderr, which Anki shows as a dialog;
            # the failure is reported by GET /api/dev/reload/status instead.
            log.warning("dev reload failed: %s", exc)
            self._set(
                state="failed",
                reloadedAt=_now(),
                error=f"{type(exc).__name__}: {exc}",
                traceback=tb,
            )
            self._start_fallback()

    def _start_fallback(self) -> None:
        try:
            self._stop_server()  # release the port if startup half-succeeded
        except (OSError, RuntimeError):
            log.exception("could not stop server before starting fallback")
        reloader = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                pass

            def _allowed(self) -> bool:
                # Bound to loopback only; additionally refuse anything that looks
                # proxied or browser-originated (CSRF / DNS rebinding).
                host = self.headers.get("Host", "").rsplit(":", 1)[0].strip("[]").lower()
                return (
                    _is_loopback(self.client_address[0])
                    and "X-Forwarded-For" not in self.headers
                    and "Origin" not in self.headers
                    and host in {"localhost", "127.0.0.1", "::1"}
                )

            def _send(self, code: int, body: dict[str, Any]) -> None:
                data = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:
                if not self._allowed():
                    self._send(403, {"error": "Forbidden"})
                elif self.path == STATUS_PATH:
                    self._send(200, reloader.status())
                else:
                    self._send(
                        404,
                        {
                            "error": "anki-defs reload fallback: only dev reload routes are available"
                        },
                    )

            def do_POST(self) -> None:
                if not self._allowed():
                    self._send(403, {"error": "Forbidden"})
                elif self.path == RELOAD_PATH:
                    reloader.request_reload()
                    self._send(202, {"state": "reloading"})
                else:
                    self._send(404, {"error": "Not Found"})

        try:
            server = ThreadingHTTPServer(("127.0.0.1", self._get_port()), Handler)
        except OSError as exc:
            log.error("dev reload fallback could not bind port: %s", exc)
            self._set(error=f"{self._state['error']} (fallback server failed to bind: {exc})")
            return
        server.daemon_threads = True
        self._fallback = server
        threading.Thread(target=server.serve_forever, daemon=True).start()


def register_routes(app: Any, reloader: DevReloader) -> None:
    """Add the reload routes to the normal Bottle app (call only in a dev install)."""
    from anki_defs._services.request_guard import effective_peer, is_loopback_ip
    from bottle import HTTPResponse, request

    if getattr(app, "_dev_reload_registered", False):  # profile re-open reuses the app
        return
    app._dev_reload_registered = True

    def loopback_only() -> HTTPResponse | None:
        # Stricter than the global guard (which also admits Tailscale and token holders).
        peer = effective_peer(
            request.environ.get("REMOTE_ADDR", ""), request.get_header("X-Forwarded-For", "")
        )
        if is_loopback_ip(peer):
            return None
        return HTTPResponse(
            status=403,
            body=json.dumps({"error": "Forbidden: loopback only"}),
            Content_Type="application/json",
        )

    @app.post(RELOAD_PATH)
    def reload_route() -> HTTPResponse:
        denied = loopback_only()
        if denied:
            return denied
        reloader.request_reload()
        return HTTPResponse(
            status=202, body=json.dumps({"state": "reloading"}), Content_Type="application/json"
        )

    @app.get(STATUS_PATH)
    def status_route() -> HTTPResponse:
        denied = loopback_only()
        if denied:
            return denied
        return HTTPResponse(
            status=200, body=json.dumps(reloader.status()), Content_Type="application/json"
        )


def _is_loopback(ip: str) -> bool:
    try:
        return ipaddress.ip_address(ip).is_loopback
    except ValueError:
        return False


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
