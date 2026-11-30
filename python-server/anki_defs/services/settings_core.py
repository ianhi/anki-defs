"""The one settings implementation, shared by both servers.

python-server keeps its settings in ``~/.config/anki-defs/settings.json``; the add-on in
Anki's add-on config. That storage is all that differs, so each platform provides only a
:class:`SettingsStore` (read the stored dict, write it, its defaults, a backup) and every
rule lives here: the merge order, secrets in the keyring (or, with consent, in the store),
the languages normalization and the startup migrations.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

from . import settings_base, settings_migration
from .settings_base import SECRET_FIELDS, get_secrets, keyring_available

log = logging.getLogger(__name__)

_CONSENT_FIELD = "_insecureStorageConsent"

# Environment variables override every other source (handy for a one-off run or CI).
_ENV_OVERRIDES = {
    "OPENROUTER_API_KEY": "openRouterApiKey",
    "OPENROUTER_MODEL": "openRouterModel",
    "OPENROUTER_VISION_MODEL": "openRouterVisionModel",
}


class SettingsStore(Protocol):
    """Where a platform keeps its stored settings dict. No rules, only I/O."""

    def read(self) -> dict[str, Any]:
        """The stored dict (``{}`` when nothing is stored yet)."""
        ...

    def write(self, data: dict[str, Any]) -> None: ...

    def defaults(self) -> dict[str, Any]:
        """Shipped defaults (``shared/defaults/settings.json`` plus platform additions)."""
        ...


def _env_overrides() -> dict[str, Any]:
    return {field: os.environ[env] for env, field in _ENV_OVERRIDES.items() if os.environ.get(env)}


class SettingsService:
    """Settings over a :class:`SettingsStore`."""

    def __init__(self, store: SettingsStore) -> None:
        self._store = store
        # Every store read and write, and each read-modify-write as a whole: requests run on
        # their own threads, and a store file read mid-write reads as empty.
        self._lock = threading.RLock()

    def _read(self) -> dict[str, Any]:
        with self._lock:
            return self._store.read()

    def _write(self, data: dict[str, Any]) -> None:
        with self._lock:
            self._store.write(data)

    # Secrets fall back to the store itself when no keyring is available (after consent).
    def _fallback_read(self, field: str) -> str:
        return str(self._read().get(field) or "")

    def _fallback_write(self, field: str, value: str) -> None:
        self._set_stored(field, value or None)

    def _set_stored(self, field: str, value: Any) -> None:
        with self._lock:
            data = self._read()
            if value:
                data[field] = value
            else:
                data.pop(field, None)
            self._write(data)

    def _stored_without_secrets(self) -> dict[str, Any]:
        """The store minus each secret the keyring holds with the same value.

        A secret saved in the store while no keyring existed stays there until it has been
        copied into the keyring (:meth:`move_store_secrets_to_keyring`); dropping it any
        earlier would lose it on the first save after a keyring appears.
        """
        data = self._read()
        for field in SECRET_FIELDS:
            if data.get(field) and settings_base.keyring_value(field) == data[field]:
                data.pop(field)
        return data

    def move_store_secrets_to_keyring(self) -> list[str]:
        """Copy secrets kept in the store into the keyring, then drop the store copies.

        A store copy is dropped only once the keyring reads back the same value. When the
        keyring already holds a different value (it wins on read) the store copy is kept, so
        nothing is ever lost. Returns the fields moved.
        """
        if not keyring_available():
            return []
        with self._lock:
            stored = self._read()
            moved = [
                field
                for field in SECRET_FIELDS
                if stored.get(field)
                and settings_base.keyring_value(field) is None
                and self._copy_to_keyring(field, str(stored[field]))
            ]
            if moved:
                self._write(self._stored_without_secrets())
        return moved

    def _copy_to_keyring(self, field: str, value: str) -> bool:
        def keep_in_store(_field: str, _value: str) -> None:
            pass  # the store already holds it

        settings_base.write_secret(field, value, keep_in_store)
        return settings_base.keyring_value(field) == value

    def has_insecure_consent(self) -> bool:
        """Whether the user agreed to plain-text secret storage."""
        return bool(self._read().get(_CONSENT_FIELD, False))

    def set_insecure_consent(self, value: bool) -> None:
        self._set_stored(_CONSENT_FIELD, True if value else None)

    def get_settings(self) -> dict[str, Any]:
        """Merged settings: defaults < stored < secrets < environment overrides."""
        return {
            **self._store.defaults(),
            **self._stored_without_secrets(),
            **get_secrets(self._fallback_read),
            **_env_overrides(),
        }

    def save_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        """Apply a partial update: secrets to the keyring (or fallback), the rest to the store.
        One save at a time, so two saves at once cannot drop each other's fields."""
        with self._lock:
            for field in SECRET_FIELDS:
                if field in updates:
                    settings_base.write_secret(field, updates[field], self._fallback_write)
            data = self._stored_without_secrets()
            for field in SECRET_FIELDS:  # an older store copy of a secret just saved elsewhere
                if field in updates and data.get(field) != updates[field]:
                    if not updates[field] or settings_base.keyring_value(field) == updates[field]:
                        data.pop(field, None)
            data.update({k: v for k, v in updates.items() if k not in SECRET_FIELDS})
            defaults = self._store.defaults()
            data["languages"] = settings_base.normalize_languages({**defaults, **data})
            data["deckLanguages"] = settings_base.map_language_decks({**data})
            self._write(data)
        return self.get_settings()

    def run_startup_migrations(self) -> bool:
        """Once-per-start data migrations (see ``settings_migration``)."""
        with self._lock:
            moved = self.move_store_secrets_to_keyring()
            if moved:
                log.info("Moved %s from the settings store into the keyring", ", ".join(moved))
            changed = bool(moved) | settings_migration.run_startup_migrations(
                defaults=self._store.defaults(),
                read_stored=self._read,
                write_stored=self._write,
                fallback_read=self._fallback_read,
                snapshot_settings=settings_migration.dump_settings_dict(self._read),
            )
        if not self.get_settings().get("openRouterApiKey"):
            log.warning("No OpenRouter API key: AI features fail until one is added in Settings")
        return changed


def json_defaults(path: Path | str, extra: dict[str, Any] | None = None) -> Callable[[], dict]:
    """A ``defaults()`` reading the shared defaults JSON once, plus platform ``extra`` keys."""
    cache: list[dict[str, Any]] = []

    def defaults() -> dict[str, Any]:
        if not cache:
            with open(path, encoding="utf-8") as f:
                cache.append({**json.load(f), **(extra or {})})
        return dict(cache[0])

    return defaults
