"""Shared fixtures for python-server tests."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from .no_network import _no_real_network  # noqa: F401  (autouse fixture)

# Tests must never open Ian's real session DB (it holds paid-for data). Fail loudly if any
# code, at import or in a test, connects to a database under the real config dir.
_REAL_CONFIG_DIR = (Path.home() / ".config" / "anki-defs").resolve()
_real_connect = sqlite3.connect


def _guarded_connect(database: object, *args: object, **kwargs: object) -> sqlite3.Connection:
    path = Path(str(database)).expanduser()
    if path.is_absolute() and path.resolve().is_relative_to(_REAL_CONFIG_DIR):
        raise AssertionError(f"test opened the real session DB: {path}")
    return _real_connect(database, *args, **kwargs)  # type: ignore[arg-type]


sqlite3.connect = _guarded_connect  # type: ignore[assignment]


@pytest.fixture(autouse=True)
def _isolated_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Redirect config/DB paths to temp dir and mock keyring for tests."""
    config_dir = tmp_path / "config"
    config_dir.mkdir()

    import anki_defs.config as cfg

    monkeypatch.setattr(cfg, "CONFIG_DIR", config_dir)
    monkeypatch.setattr(cfg, "SETTINGS_FILE", config_dir / "settings.json")
    monkeypatch.setattr(cfg, "DB_FILE", config_dir / "session.db")

    # Also patch the references imported into service modules
    import anki_defs.services.session as session_mod
    import anki_defs.services.settings as settings_mod

    monkeypatch.setattr(settings_mod, "CONFIG_DIR", config_dir)
    monkeypatch.setattr(settings_mod, "SETTINGS_FILE", config_dir / "settings.json")
    monkeypatch.setattr(session_mod, "CONFIG_DIR", config_dir)
    monkeypatch.setattr(session_mod, "DB_FILE", config_dir / "session.db")

    # Each test's DB is a new file: connections and setup are keyed by its path.

    # The language lemma cache and names are loaded from that DB on first use, and the per-deck
    # build state lives in memory; start each test empty.
    import anki_defs.services.lemma_index as lemma_index_mod

    lemma_index_mod._index.clear()
    lemma_index_mod._names.clear()
    lemma_index_mod._degraded.clear()
    lemma_index_mod._pending.clear()
    lemma_index_mod._failed_at.clear()
    lemma_index_mod._loaded = False

    # Reset settings caches so tests don't bleed
    settings_mod._store.reset()

    # Mock keyring with an in-memory store so tests don't need a real backend
    _store: dict[str, dict[str, str]] = {}

    def _mock_get(service: str, key: str) -> str | None:
        return _store.get(service, {}).get(key)

    def _mock_set(service: str, key: str, value: str) -> None:
        _store.setdefault(service, {})[key] = value

    def _mock_delete(service: str, key: str) -> None:
        import keyring.errors

        if service in _store and key in _store[service]:
            del _store[service][key]
        else:
            raise keyring.errors.PasswordDeleteError(key)

    import keyring

    monkeypatch.setattr(keyring, "get_password", _mock_get)
    monkeypatch.setattr(keyring, "set_password", _mock_set)
    monkeypatch.setattr(keyring, "delete_password", _mock_delete)

    # Tell settings_base that keyring is available (it's mocked)
    import anki_defs.services.settings_base as settings_base_mod

    monkeypatch.setattr(settings_base_mod, "_keyring_available", True)
