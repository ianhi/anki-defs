"""One-time startup migrations of stored settings, shared by both backends.

Each platform adapter's ``run_startup_migrations`` calls :func:`run_startup_migrations`
here, so the web server and the add-on run identical steps, in this order:

1. :func:`migrate_removed_provider_settings` -- off the direct Gemini / Claude providers.
2. :func:`migrate_legacy_renames` -- old setting names and dead fields.
3. :func:`migrate_settings_v2` -- the ``languages[]`` shape.

Step 1 in detail. OpenRouter became the only AI transport, so the settings that
served the other providers are gone. This module is the ONLY code that still knows
their names. On startup:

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
from . import languages, settings_base

log = logging.getLogger(__name__)

REMOVED_SETTINGS = ("aiProvider", "claudeApiKey", "geminiApiKey", "geminiModel")
MIGRATED_MARKER = "_providerMigrationDone"
BACKUP_DIRNAME = "backups"
SETTINGS_BACKUP_NAME = "settings.json"
DB_BACKUP_NAME = "session.db"


def backup_user_data(
    snapshot_settings: Callable[[Path], None], name: str = "pre-openrouter"
) -> Path:
    """Copy settings (via ``snapshot_settings(dest_file)``) and the session DB.

    The directory is ``<config dir>/backups/<name>-<timestamp>``. Returns it.
    Raises ``OSError`` / ``sqlite3.Error``.
    """
    root = CONFIG_DIR / BACKUP_DIRNAME
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dest = root / f"{name}-{stamp}"
    suffix = 1
    while dest.exists():  # two runs inside one second
        suffix += 1
        dest = root / f"{name}-{stamp}-{suffix}"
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


# ---------------------------------------------------------------------------
# Legacy renames (formerly settings_base._migrate_settings)
# ---------------------------------------------------------------------------

# Settings fields that belonged to the old manual-note-type pipeline.
_DEAD_FIELDS = (
    "defaultModel",
    "fieldMapping",
    "clozeNoteType",
    "clozeFieldMapping",
    "mcClozeNoteType",
    "mcClozeFieldMapping",
)


def migrate_legacy_renames(
    *,
    read_stored: Callable[[], dict[str, Any]],
    write_stored: Callable[[dict[str, Any]], None],
) -> bool:
    """Rename ``englishToBanglaPrefix``, strip dead pipeline fields, ``bn`` -> ``bn-IN``."""
    stored = read_stored()
    before = json.dumps(stored, sort_keys=True)
    if "englishToBanglaPrefix" in stored and "translationPrefix" not in stored:
        stored["translationPrefix"] = stored.pop("englishToBanglaPrefix")
    for field in _DEAD_FIELDS:
        stored.pop(field, None)
    if stored.get("targetLanguage") == "bn":
        stored["targetLanguage"] = "bn-IN"
    if json.dumps(stored, sort_keys=True) == before:
        return False
    write_stored(stored)
    return True


# ---------------------------------------------------------------------------
# Settings schema v2: the languages[] list
# ---------------------------------------------------------------------------

SCHEMA_KEY = "_settingsSchema"
SCHEMA_VERSION = 2
V2_BACKUP_NAME = "pre-settings-v2"
# Keys v2 folds into ``languages[]``. ``ttsOpenaiApiKey`` was dead; its keyring
# entry (if any) is deliberately left alone, like the other removed secrets.
V2_REMOVED_SETTINGS = (
    "targetLanguage",
    "customLanguages",
    "ankiTtsLocaleByLanguage",
    "ttsProviderByLanguage",
    "ttsVoicesByProviderLanguage",
    "ttsOpenaiApiKey",
)


def _base(code: str) -> str:
    return code.split("-", 1)[0]


def _old_provider(
    code: str, stored: dict[str, Any], defaults: dict[str, Any], has_key: bool
) -> str | None:
    """The provider the pre-v2 rules would have used for *code*.

    A ``ttsProviderByLanguage`` entry (exact code, then base code) wins, and an
    explicit empty value meant "browser voice". Otherwise ``ttsDefaultProvider``
    applies if it is available, supports the language and (OpenRouter) has a key.
    """
    from . import tts_providers  # lazy: provider modules import the gateway, which imports settings

    by_lang: dict[str, Any] = stored.get("ttsProviderByLanguage") or {}
    for key in (code, _base(code)):
        if key in by_lang:
            pid = by_lang[key] or None
            return pid if pid in tts_providers.PROVIDERS_BY_ID else None
    pid = stored.get("ttsDefaultProvider", defaults.get("ttsDefaultProvider"))
    provider = tts_providers.PROVIDERS_BY_ID.get(pid) if pid else None
    if provider is None or not provider.AVAILABLE or not provider.supports_language(code):
        return None
    if pid == "openrouter" and not has_key:
        return None
    return str(pid)


def _old_pool(pools: dict[str, Any], pid: str, keys: list[str]) -> list[str]:
    """First non-empty old voice pool of *pid* among *keys* (``_`` read as ``-``)."""
    by_locale = {str(k).replace("_", "-"): v for k, v in (pools.get(pid) or {}).items()}
    for key in keys:
        voices = by_locale.get(key)
        if isinstance(voices, list) and voices:
            return [v for v in voices if isinstance(v, str) and v.strip()]
    return []


def convert_to_v2(
    stored: dict[str, Any], defaults: dict[str, Any], has_openrouter_key: bool
) -> dict[str, Any]:
    """The v2 form of *stored* (pure; nothing is read or written here).

    ``languages[]`` is seeded, in order and deduplicated, from: the language of
    ``defaultDeck``; ``targetLanguage``; the ``deckLanguages`` values;
    ``customLanguages``; and ``ttsProviderByLanguage`` keys that name a known
    language. Per language: ``ttsLocale`` only where the old override differed
    from the language file's; ``tts.provider`` from the old resolution; and
    ``tts.voices`` from the old pool (by effective locale, its base, the code, its
    base, then ``"*"``), then filtered to the configured model by
    :func:`settings_base.normalize_languages`. The removed keys are dropped.
    Existing ``languages`` are kept as-is. Secrets are not touched.
    """
    merged = {**defaults, **stored}
    result = {k: v for k, v in stored.items() if k not in V2_REMOVED_SETTINGS}
    result[SCHEMA_KEY] = SCHEMA_VERSION
    if not (isinstance(stored.get("languages"), list) and stored["languages"]):
        result["languages"] = _seed_languages(stored, merged, defaults, has_openrouter_key)
    result["languages"] = settings_base.normalize_languages({**merged, **result})
    return result


def _seed_languages(
    stored: dict[str, Any],
    merged: dict[str, Any],
    defaults: dict[str, Any],
    has_openrouter_key: bool,
) -> list[dict[str, Any]]:
    custom = {
        c["code"]: c.get("name") or c["code"]
        for c in stored.get("customLanguages") or []
        if isinstance(c, dict) and c.get("code")
    }
    deck_langs: dict[str, str] = merged.get("deckLanguages") or {}
    by_lang: dict[str, Any] = stored.get("ttsProviderByLanguage") or {}
    pools: dict[str, Any] = stored.get("ttsVoicesByProviderLanguage") or {}
    overrides: dict[str, Any] = stored.get("ankiTtsLocaleByLanguage") or {}

    deck_code = ""
    parts = str(merged.get("defaultDeck") or "").split("::")
    while parts and not deck_code:
        deck_code = deck_langs.get("::".join(parts)) or ""
        parts.pop()
    candidates = [
        deck_code,
        stored.get("targetLanguage"),
        *deck_langs.values(),
        *custom,
        *(k for k in by_lang if languages.file_language(k) or k in custom),
    ]
    codes = list(dict.fromkeys(c for c in candidates if isinstance(c, str) and c))

    entries: list[dict[str, Any]] = []
    for code in codes:
        file_language = languages.file_language(code)
        entry: dict[str, Any] = {"code": code}
        if code in custom and file_language is None:
            entry["name"] = custom[code]
            entry["custom"] = True
        default_locale = (file_language or {}).get("ttsLocale") or code
        override = str(overrides.get(code) or "").replace("_", "-")
        if override and override != default_locale:
            entry["ttsLocale"] = override
        locale = override or default_locale
        provider = _old_provider(code, stored, defaults, has_openrouter_key)
        voices = (
            _old_pool(pools, provider, [locale, _base(locale), code, _base(code), "*"])
            if provider
            else []
        )
        entry["tts"] = {"provider": provider, "voices": voices}
        entries.append(entry)
    return entries


def migrate_settings_v2(
    *,
    defaults: dict[str, Any],
    read_stored: Callable[[], dict[str, Any]],
    write_stored: Callable[[dict[str, Any]], None],
    fallback_read: Callable[[str], str],
    snapshot_settings: Callable[[Path], None],
) -> bool:
    """Move stored settings to schema v2 (``languages[]``); return True if it changed anything.

    Skipped when ``_settingsSchema >= 2``, and when the store holds nothing to
    convert (a fresh install: no legacy key, no ``deckLanguages``). Otherwise the
    settings and session DB are backed up first (``pre-settings-v2-<timestamp>``);
    if the backup fails nothing is changed and the migration retries on the next start. OpenRouter
    availability for the old default-provider rule comes from the stored/keyring
    key only (an ``OPENROUTER_API_KEY`` env var is not consulted).
    """
    stored = read_stored()
    if int(stored.get(SCHEMA_KEY) or 0) >= SCHEMA_VERSION:
        return False
    if not any(k in stored for k in V2_REMOVED_SETTINGS) and not stored.get("deckLanguages"):
        return False  # nothing to convert (fresh install): no backup, no write

    try:
        backup_dir = backup_user_data(snapshot_settings, V2_BACKUP_NAME)
    except (OSError, sqlite3.Error):
        log.error(
            "Settings v2 migration skipped: could not back up settings/session DB "
            "(nothing was changed; will retry next start)",
            exc_info=True,
        )
        return False
    log.info("Backed up settings and session DB to %s before migrating", backup_dir)

    has_key = bool(settings_base.read_secret("openRouterApiKey", fallback_read))
    write_stored(convert_to_v2(stored, defaults, has_key))
    log.info("Migrated settings to schema v2 (languages list)")
    return True


def run_startup_migrations(
    *,
    defaults: dict[str, Any],
    read_stored: Callable[[], dict[str, Any]],
    write_stored: Callable[[dict[str, Any]], None],
    fallback_read: Callable[[str], str],
    fallback_write: Callable[[str, str], None],
    snapshot_settings: Callable[[Path], None],
) -> bool:
    """Run every startup migration in order; return True if any changed something."""
    changed = migrate_removed_provider_settings(
        read_stored=read_stored,
        write_stored=write_stored,
        fallback_read=fallback_read,
        fallback_write=fallback_write,
        snapshot_settings=snapshot_settings,
    )
    changed |= migrate_legacy_renames(read_stored=read_stored, write_stored=write_stored)
    changed |= migrate_settings_v2(
        defaults=defaults,
        read_stored=read_stored,
        write_stored=write_stored,
        fallback_read=fallback_read,
        snapshot_settings=snapshot_settings,
    )
    return changed
