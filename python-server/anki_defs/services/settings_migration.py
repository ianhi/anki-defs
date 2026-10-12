"""One-time migration off the direct Gemini / Claude providers.

OpenRouter became the only AI transport, so the settings that served the
other providers are gone. This module is the ONLY code that still knows
their names. On startup (each platform adapter calls
:func:`migrate_removed_provider_settings`):

1. It runs only if a removed setting is still in the stored settings (file /
   add-on config), or if a Gemini key exists, ``ttsGoogleApiKey`` is empty and
   the stored ``_providerMigrationDone`` marker is absent. Otherwise it does
   nothing and creates no backup.
2. It backs up the settings and the session DB to a timestamped directory
   under ``<config dir>/backups/``. If the backup fails, nothing is changed
   and the migration is retried on the next start.
3. The old ``geminiApiKey`` also served Google Cloud TTS, so it is copied to
   ``ttsGoogleApiKey`` (unless that is set, or the marker shows the migration
   already ran, so clearing ``ttsGoogleApiKey`` on purpose sticks).
4. The removed settings are dropped from the stored settings and the marker is
   written (server-owned: never sent to or accepted from the browser).

Keyring entries for ``geminiApiKey`` / ``claudeApiKey`` are NOT deleted: they
are not part of the backup, so deleting them would make a code revert lose the
user's keys. They simply become unused. (Plaintext-fallback secrets live in
the settings file, so they are removed from it, and the backup holds them.)

Key values are never logged, and never written into the backup unless the
platform already keeps them in the settings file (keyring-stored secrets are
not exported). ``scripts/restore-settings-backup.py`` restores a backup.

Platform-agnostic: storage is reached through callbacks, like
``settings_base``.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import sqlite3
import stat
import time
from pathlib import Path
from typing import Any, Callable

from ..config import CONFIG_DIR, DB_FILE
from . import settings_base

log = logging.getLogger(__name__)

REMOVED_SETTINGS = ("aiProvider", "claudeApiKey", "geminiApiKey", "geminiModel")
MIGRATED_MARKER = "_providerMigrationDone"
BACKUP_DIRNAME = "backups"
SETTINGS_BACKUP_NAME = "settings.json"
DB_BACKUP_NAME = "session.db"


def backup_user_data(snapshot_settings: Callable[[Path], None]) -> Path:
    """Copy settings (via ``snapshot_settings(dest_file)``) and the session DB.

    Returns the new backup directory. Raises ``OSError`` / ``sqlite3.Error``.
    """
    root = CONFIG_DIR / BACKUP_DIRNAME
    dest = root / ("pre-openrouter-" + time.strftime("%Y%m%d-%H%M%S"))
    suffix = 1
    while dest.exists():  # two runs inside one second
        suffix += 1
        dest = root / f"pre-openrouter-{time.strftime('%Y%m%d-%H%M%S')}-{suffix}"
    dest.mkdir(parents=True, mode=stat.S_IRWXU)

    snapshot_settings(dest / SETTINGS_BACKUP_NAME)
    os.chmod(dest / SETTINGS_BACKUP_NAME, stat.S_IRUSR | stat.S_IWUSR)

    if DB_FILE.exists():
        # sqlite3's online backup is safe while the DB is open (WAL mode).
        src = sqlite3.connect(str(DB_FILE))
        try:
            dst = sqlite3.connect(str(dest / DB_BACKUP_NAME))
            try:
                src.backup(dst)
            finally:
                dst.close()
        finally:
            src.close()
        os.chmod(dest / DB_BACKUP_NAME, stat.S_IRUSR | stat.S_IWUSR)
    return dest


def copy_settings_file(src: Path) -> Callable[[Path], None]:
    """Snapshot callback for platforms whose settings are a JSON file."""

    def _snapshot(dest: Path) -> None:
        if src.exists():
            shutil.copy2(src, dest)
        else:
            dest.write_text("{}", encoding="utf-8")

    return _snapshot


def dump_settings_dict(read_stored: Callable[[], dict[str, Any]]) -> Callable[[Path], None]:
    """Snapshot callback for platforms whose settings live in a config store."""

    def _snapshot(dest: Path) -> None:
        dest.write_text(json.dumps(read_stored(), indent=2), encoding="utf-8")

    return _snapshot


def migrate_removed_provider_settings(
    *,
    read_stored: Callable[[], dict[str, Any]],
    write_stored: Callable[[dict[str, Any]], None],
    fallback_read: Callable[[str], str],
    fallback_write: Callable[[str, str], None],
    snapshot_settings: Callable[[Path], None],
) -> bool:
    """Run the migration; return True if it changed anything."""
    stored = read_stored()
    done = bool(stored.get(MIGRATED_MARKER))
    gemini_key = settings_base.read_secret("geminiApiKey", fallback_read) or str(
        stored.get("geminiApiKey") or ""
    )
    has_tts_key = bool(settings_base.read_secret("ttsGoogleApiKey", fallback_read))
    present = [f for f in REMOVED_SETTINGS if f in stored]
    needs_copy = bool(gemini_key) and not has_tts_key and not done
    if not present and not needs_copy:
        return False

    try:
        backup_dir = backup_user_data(snapshot_settings)
    except (OSError, sqlite3.Error):
        log.error(
            "Settings migration skipped: could not back up settings/session DB "
            "(nothing was changed; will retry next start)",
            exc_info=True,
        )
        return False
    log.info("Backed up settings and session DB to %s before migrating", backup_dir)

    if needs_copy:
        settings_base.write_secret("ttsGoogleApiKey", gemini_key, fallback_write)
        log.info("Copied the Gemini API key to ttsGoogleApiKey (Google Cloud TTS)")

    # Keyring entries for the removed secrets are deliberately left alone: they
    # are not in the backup, and a code revert must still find them.
    stored = read_stored()  # fallback_write may have changed it
    for field in REMOVED_SETTINGS:
        stored.pop(field, None)
    stored[MIGRATED_MARKER] = True
    write_stored(stored)
    log.info("Removed obsolete AI provider settings from storage: %s", ", ".join(present) or "none")
    return True
