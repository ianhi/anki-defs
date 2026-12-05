"""python-server settings: the shared ``SettingsService`` over a JSON file.

Non-secret settings live in ``~/.config/anki-defs/settings.json`` (owner-only); secrets in
the system keyring. Only the file I/O is here; every rule is in ``settings_core``, which the
add-on shares.
"""

from __future__ import annotations

import json
import logging
import os
import stat
from typing import Any

from ..config import CONFIG_DIR, DEFAULTS_DIR, SETTINGS_FILE
from .settings_base import keyring_available, mask_key
from .settings_core import SettingsService, json_defaults

log = logging.getLogger(__name__)

__all__ = [
    "get_settings",
    "save_settings",
    "run_startup_migrations",
    "has_insecure_consent",
    "set_insecure_consent",
    "keyring_available",
    "mask_key",
]


class _FileStore:
    """``SettingsStore`` over ``SETTINGS_FILE``, re-read only when its mtime changes."""

    def __init__(self) -> None:
        self.defaults = json_defaults(DEFAULTS_DIR / "settings.json")
        self.reset()

    def reset(self) -> None:
        self._cached: dict[str, Any] | None = None
        self._mtime = 0.0

    def read(self) -> dict[str, Any]:
        try:
            mtime = SETTINGS_FILE.stat().st_mtime
        except OSError:
            return {}
        if self._cached is None or mtime != self._mtime:
            try:
                with open(SETTINGS_FILE, encoding="utf-8") as f:
                    data = json.load(f)
            except (json.JSONDecodeError, OSError) as e:
                log.error("Error reading settings: %s", e)
                data = {}
            self._cached = data if isinstance(data, dict) else {}
            self._mtime = mtime
        return dict(self._cached)

    def write(self, data: dict[str, Any]) -> None:
        # Whole or not at all: written beside the file, made owner-only, then swapped in, so
        # a reader (or a crash) never meets a half-written file.
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        self._set_aside_if_unreadable()
        tmp = SETTINGS_FILE.with_name(f"{SETTINGS_FILE.name}.{os.getpid()}.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.chmod(tmp, stat.S_IRUSR | stat.S_IWUSR)
        os.replace(tmp, SETTINGS_FILE)
        self.reset()

    @staticmethod
    def _set_aside_if_unreadable() -> None:
        """An unreadable settings file reads as empty, so a write would replace the user's
        settings with only the saved change: move it aside first, to the first free
        ``.unreadable-<n>`` name."""
        try:
            with open(SETTINGS_FILE, encoding="utf-8") as f:
                if isinstance(json.load(f), dict):
                    return
        except FileNotFoundError:
            return
        except (json.JSONDecodeError, UnicodeDecodeError):
            pass
        n = 1
        while (aside := SETTINGS_FILE.with_name(f"{SETTINGS_FILE.name}.unreadable-{n}")).exists():
            n += 1
        os.replace(SETTINGS_FILE, aside)
        log.error("Unreadable settings file kept as %s", aside)


_store = _FileStore()
_service = SettingsService(_store)

get_settings = _service.get_settings
save_settings = _service.save_settings
run_startup_migrations = _service.run_startup_migrations
has_insecure_consent = _service.has_insecure_consent
set_insecure_consent = _service.set_insecure_consent
