"""The one settings implementation, shared by both servers.

python-server keeps its settings in ``~/.config/anki-defs/settings.json``; the add-on in
Anki's add-on config. That storage is all that differs, so each platform provides only a
:class:`SettingsStore` (read the stored dict, write it, its defaults, a backup) and every
rule lives here: the merge order, secrets in the keyring (or, with consent, in the store),
the languages normalization and the startup migrations.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

from . import settings_base, settings_migration
from .settings_base import SECRET_FIELDS, get_secrets, keyring_available

_CONSENT_FIELD = "_insecureStorageConsent"

# Environment variables override every other source (handy for a one-off run or CI).
_ENV_OVERRIDES = {
    "OPENROUTER_API_KEY": "openRouterApiKey",
    "OPENROUTER_MODEL": "openRouterModel",
    "OPENROUTER_VISION_MODEL": "openRouterVisionModel",
    "DEFAULT_DECK": "defaultDeck",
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

    # Secrets fall back to the store itself when no keyring is available (after consent).
    def _fallback_read(self, field: str) -> str:
        return str(self._store.read().get(field) or "")

    def _fallback_write(self, field: str, value: str) -> None:
        self._set_stored(field, value or None)

    def _set_stored(self, field: str, value: Any) -> None:
        data = self._store.read()
        if value:
            data[field] = value
        else:
            data.pop(field, None)
        self._store.write(data)

    def _stored_without_secrets(self) -> dict[str, Any]:
        data = self._store.read()
        if keyring_available():
            for field in SECRET_FIELDS:  # leaked into the store before the keyring existed
                data.pop(field, None)
        return data

    def has_insecure_consent(self) -> bool:
        """Whether the user agreed to plain-text secret storage."""
        return bool(self._store.read().get(_CONSENT_FIELD, False))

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
        """Apply a partial update: secrets to the keyring (or fallback), the rest to the store."""
        for field in SECRET_FIELDS:
            if field in updates:
                settings_base.write_secret(field, updates[field], self._fallback_write)
        data = self._stored_without_secrets()
        data.update({k: v for k, v in updates.items() if k not in SECRET_FIELDS})
        data["languages"] = settings_base.normalize_languages({**self._store.defaults(), **data})
        self._store.write(data)
        return self.get_settings()

    def run_startup_migrations(self) -> bool:
        """Once-per-start data migrations (see ``settings_migration``)."""
        return settings_migration.run_startup_migrations(
            defaults=self._store.defaults(),
            read_stored=self._store.read,
            write_stored=self._store.write,
            fallback_read=self._fallback_read,
            snapshot_settings=settings_migration.dump_settings_dict(self._store.read),
        )


def json_defaults(path: Path | str, extra: dict[str, Any] | None = None) -> Callable[[], dict]:
    """A ``defaults()`` reading the shared defaults JSON once, plus platform ``extra`` keys."""
    cache: list[dict[str, Any]] = []

    def defaults() -> dict[str, Any]:
        if not cache:
            with open(path, encoding="utf-8") as f:
                cache.append({**json.load(f), **(extra or {})})
        return dict(cache[0])

    return defaults
