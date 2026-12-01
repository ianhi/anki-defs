"""Environment overrides for the path constants in anki_defs.config."""

from __future__ import annotations

import importlib
from collections.abc import Iterator
from pathlib import Path

import pytest

import anki_defs.config as cfg

_OVERRIDES = ("ANKI_DEFS_DATA_DIR", "ANKI_DEFS_SHARED_DIR", "ANKI_DEFS_WEB_DIR")


@pytest.fixture
def reload_config(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Reload anki_defs.config after the test so later tests see the default paths again."""
    yield
    for name in _OVERRIDES:
        monkeypatch.delenv(name, raising=False)
    importlib.reload(cfg)


def test_overrides_move_every_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, reload_config: None
) -> None:
    data, shared, web = tmp_path / "data", tmp_path / "shared", tmp_path / "web"
    monkeypatch.setenv("ANKI_DEFS_DATA_DIR", str(data))
    monkeypatch.setenv("ANKI_DEFS_SHARED_DIR", str(shared))
    monkeypatch.setenv("ANKI_DEFS_WEB_DIR", str(web))

    importlib.reload(cfg)

    assert cfg.CONFIG_DIR == data
    assert cfg.SETTINGS_FILE == data / "settings.json"
    assert cfg.DB_FILE == data / "session.db"
    assert cfg.SHARED_DIR == shared
    assert cfg.PROMPTS_DIR == shared / "prompts"
    assert cfg.LANGUAGES_DIR == shared / "languages"
    assert cfg.DEFAULTS_DIR == shared / "defaults"
    assert cfg.DATA_DIR == shared / "data"
    assert cfg.CLIENT_DIST == web


def test_unset_overrides_keep_default_paths(
    monkeypatch: pytest.MonkeyPatch, reload_config: None
) -> None:
    for name in _OVERRIDES:
        monkeypatch.delenv(name, raising=False)

    importlib.reload(cfg)

    root = cfg.PROJECT_ROOT
    assert cfg.CONFIG_DIR == Path.home() / ".config" / "anki-defs"
    assert cfg.SHARED_DIR == root / "shared"
    assert cfg.CLIENT_DIST == root / "client" / "dist"


def test_empty_override_counts_as_unset(
    monkeypatch: pytest.MonkeyPatch, reload_config: None
) -> None:
    # An empty CONFIG_DIR would resolve to the working directory and write settings there.
    for name in _OVERRIDES:
        monkeypatch.setenv(name, "  ")

    importlib.reload(cfg)

    assert cfg.CONFIG_DIR == Path.home() / ".config" / "anki-defs"
    assert cfg.SHARED_DIR == cfg.PROJECT_ROOT / "shared"
    assert cfg.CLIENT_DIST == cfg.PROJECT_ROOT / "client" / "dist"
