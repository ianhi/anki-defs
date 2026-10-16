"""One-time migration off the removed Gemini/Claude settings.

Everything runs in temp dirs against the in-memory fake keyring from
``conftest.py``; the real ``~/.config/anki-defs`` and system keyring are never
touched.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import subprocess
import sys
from pathlib import Path

import keyring
import pytest

from anki_defs import config
from anki_defs.services import settings as settings_mod
from anki_defs.services import settings_base, settings_migration
from anki_defs.services.settings import get_settings, run_startup_migrations

SECRET_GEMINI = "AIza-gemini-secret-VALUE"
SECRET_CLAUDE = "sk-ant-claude-secret-VALUE"
REPO_ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(autouse=True)
def _patch_migration_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings_migration, "CONFIG_DIR", config.CONFIG_DIR)
    monkeypatch.setattr(settings_migration, "DB_FILE", config.DB_FILE)
    # Safety net: tests must never be pointed at the real config dir.
    assert "tmp" in str(config.CONFIG_DIR) or "pytest" in str(config.CONFIG_DIR)


def _write_old_settings(**extra: object) -> None:
    data = {
        "aiProvider": "gemini",
        "geminiModel": "gemini-2.5-flash",
        "openRouterModel": "deepseek/deepseek-v3.2",
        "defaultDeck": "Spanish",
        **extra,
    }
    config.SETTINGS_FILE.write_text(json.dumps(data), encoding="utf-8")


def _make_db() -> None:
    con = sqlite3.connect(str(config.DB_FILE))
    con.execute("CREATE TABLE marker (v TEXT)")
    con.execute("INSERT INTO marker VALUES ('keepme')")
    con.commit()
    con.close()


def _stored() -> dict:
    return json.loads(config.SETTINGS_FILE.read_text(encoding="utf-8"))


def _backups() -> list[Path]:
    root = config.CONFIG_DIR / "backups"
    return sorted(root.iterdir()) if root.exists() else []


def test_copies_gemini_key_drops_old_keys_and_backs_up() -> None:
    _write_old_settings()
    _make_db()
    keyring.set_password("anki-defs", "geminiApiKey", SECRET_GEMINI)
    keyring.set_password("anki-defs", "claudeApiKey", SECRET_CLAUDE)

    assert run_startup_migrations() is True

    assert keyring.get_password("anki-defs", "ttsGoogleApiKey") == SECRET_GEMINI
    # Keyring entries are not in the backup, so they must survive (code revert).
    assert keyring.get_password("anki-defs", "geminiApiKey") == SECRET_GEMINI
    assert keyring.get_password("anki-defs", "claudeApiKey") == SECRET_CLAUDE
    stored = _stored()
    for gone in ("aiProvider", "geminiModel", "geminiApiKey", "claudeApiKey"):
        assert gone not in stored
    assert stored["defaultDeck"] == "Spanish"  # unrelated settings untouched
    assert get_settings()["ttsGoogleApiKey"] == SECRET_GEMINI

    (backup,) = _backups()
    assert backup.name.startswith("pre-openrouter-")
    old = json.loads((backup / "settings.json").read_text(encoding="utf-8"))
    assert old["aiProvider"] == "gemini" and old["geminiModel"] == "gemini-2.5-flash"
    con = sqlite3.connect(str(backup / "session.db"))
    assert con.execute("SELECT v FROM marker").fetchone() == ("keepme",)
    con.close()
    # Secrets that lived only in the keyring are not exported to the backup.
    assert SECRET_GEMINI not in (backup / "settings.json").read_text(encoding="utf-8")


def test_second_run_is_a_noop() -> None:
    _write_old_settings()
    keyring.set_password("anki-defs", "geminiApiKey", SECRET_GEMINI)
    assert run_startup_migrations() is True
    before = _stored()
    assert run_startup_migrations() is False
    assert _stored() == before
    assert len(_backups()) == 1
    assert keyring.get_password("anki-defs", "ttsGoogleApiKey") == SECRET_GEMINI


def test_existing_tts_google_key_is_not_overwritten() -> None:
    _write_old_settings()
    keyring.set_password("anki-defs", "geminiApiKey", SECRET_GEMINI)
    keyring.set_password("anki-defs", "ttsGoogleApiKey", "already-set")
    run_startup_migrations()
    assert keyring.get_password("anki-defs", "ttsGoogleApiKey") == "already-set"
    assert keyring.get_password("anki-defs", "geminiApiKey") == SECRET_GEMINI


def test_cleared_tts_key_is_not_repopulated() -> None:
    _write_old_settings()
    keyring.set_password("anki-defs", "geminiApiKey", SECRET_GEMINI)
    run_startup_migrations()
    keyring.delete_password("anki-defs", "ttsGoogleApiKey")  # user clears it on purpose
    assert run_startup_migrations() is False
    assert keyring.get_password("anki-defs", "ttsGoogleApiKey") is None
    assert len(_backups()) == 1


def test_marker_is_server_owned_not_sent_to_browser() -> None:
    _write_old_settings()
    run_startup_migrations()
    assert "_providerMigrationDone" in get_settings()
    assert "_providerMigrationDone" not in settings_base.get_masked(get_settings())
    assert "_providerMigrationDone" not in settings_base.strip_server_owned(
        {"_providerMigrationDone": False}
    )


def test_only_claude_key_in_keyring_does_nothing() -> None:
    keyring.set_password("anki-defs", "claudeApiKey", SECRET_CLAUDE)
    assert run_startup_migrations() is False
    assert _backups() == []
    assert keyring.get_password("anki-defs", "claudeApiKey") == SECRET_CLAUDE


def test_clean_install_creates_nothing() -> None:
    assert run_startup_migrations() is False
    assert _backups() == []
    assert not config.SETTINGS_FILE.exists()


def test_key_never_logged(caplog: pytest.LogCaptureFixture) -> None:
    _write_old_settings()
    keyring.set_password("anki-defs", "geminiApiKey", SECRET_GEMINI)
    keyring.set_password("anki-defs", "claudeApiKey", SECRET_CLAUDE)
    with caplog.at_level(logging.DEBUG):
        run_startup_migrations()
    assert "Copied the Gemini API key" in caplog.text
    assert SECRET_GEMINI not in caplog.text and SECRET_CLAUDE not in caplog.text


def test_plaintext_fallback_storage(monkeypatch: pytest.MonkeyPatch) -> None:
    """No keyring: secrets live in the settings file; the key moves within it."""
    monkeypatch.setattr(settings_base, "_keyring_available", False)
    _write_old_settings(geminiApiKey=SECRET_GEMINI, claudeApiKey=SECRET_CLAUDE)
    assert run_startup_migrations() is True
    stored = _stored()
    assert stored["ttsGoogleApiKey"] == SECRET_GEMINI
    assert "geminiApiKey" not in stored and "claudeApiKey" not in stored
    # The backup is the pre-migration file, plaintext keys included (0600).
    (backup,) = _backups()
    saved = json.loads((backup / "settings.json").read_text("utf-8"))
    assert saved["geminiApiKey"] == SECRET_GEMINI
    assert (backup / "settings.json").stat().st_mode & 0o077 == 0
    assert run_startup_migrations() is False


def test_backup_failure_changes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    _write_old_settings()
    keyring.set_password("anki-defs", "geminiApiKey", SECRET_GEMINI)

    def boom(_snapshot: object) -> Path:
        raise OSError("disk full")

    monkeypatch.setattr(settings_migration, "backup_user_data", boom)
    assert run_startup_migrations() is False
    assert keyring.get_password("anki-defs", "geminiApiKey") == SECRET_GEMINI
    assert "aiProvider" in _stored()


def test_dict_store_migration_for_addon_style_config(tmp_path: Path) -> None:
    """Add-on shape: settings in a config dict, snapshot dumped to JSON."""
    store: dict = {"port": 28735, "aiProvider": "claude", "claudeApiKey": "stored-in-config"}

    def fb_read(field: str) -> str:
        return str(store.get(field, ""))

    def fb_write(field: str, value: str) -> None:
        if value:
            store[field] = value
        else:
            store.pop(field, None)

    def write_stored(data: dict) -> None:
        store.clear()
        store.update(data)

    assert settings_migration.migrate_removed_provider_settings(
        read_stored=lambda: dict(store),
        write_stored=write_stored,
        fallback_read=fb_read,
        fallback_write=fb_write,
        snapshot_settings=settings_migration.dump_settings_dict(lambda: dict(store)),
    )
    assert store == {"port": 28735, "_providerMigrationDone": True}
    (backup,) = _backups()
    assert json.loads((backup / "settings.json").read_text("utf-8"))["aiProvider"] == "claude"


def test_google_tts_reads_its_own_key() -> None:
    from anki_defs.services.tts_providers import google

    assert google.PROVIDER._api_key({"ttsGoogleApiKey": "k"}) == "k"
    assert google.PROVIDER._api_key({"geminiApiKey": "old"}) == ""
    assert "ttsGoogleApiKey" in settings_base.SECRET_FIELDS
    assert "ttsGoogleApiKey" in settings_base.VISIBLE_SECRET_FIELDS
    for gone in ("geminiApiKey", "claudeApiKey"):
        assert gone not in settings_base.SECRET_FIELDS


def test_cache_invalidated_after_migration() -> None:
    _write_old_settings()
    assert get_settings()["aiProvider"] == "gemini"  # stale key visible pre-migration
    run_startup_migrations()
    assert "aiProvider" not in get_settings()
    assert settings_mod._cached_file_settings is not None


def test_restore_script_roundtrip(tmp_path: Path) -> None:
    _write_old_settings()
    _make_db()
    run_startup_migrations()
    (backup,) = _backups()
    assert "aiProvider" not in _stored()

    script = REPO_ROOT / "scripts" / "restore-settings-backup.py"
    out = subprocess.run(
        [sys.executable, "-I", str(script), "--config-dir", str(config.CONFIG_DIR), backup.name],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "Restored" in out.stdout
    assert _stored()["aiProvider"] == "gemini"
    # The state being replaced was itself saved first.
    assert any(p.name.startswith("pre-restore-") for p in _backups())

    listing = subprocess.run(
        [sys.executable, "-I", str(script), "--config-dir", str(config.CONFIG_DIR), "--list"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert backup.name in listing.stdout


# ---------------------------------------------------------------------------
# Settings schema v2: languages[]
# ---------------------------------------------------------------------------


def test_v2_migration_builds_languages_from_the_old_shape() -> None:
    _write_old_settings(
        defaultDeck="Bangla",
        deckLanguages={"Bangla": "bn-IN", "Kurdish": "kmr"},
        targetLanguage="es-MX",
        customLanguages=[{"code": "tlh", "name": "Klingon"}],
        ankiTtsLocaleByLanguage={"bn-IN": "bn_BD"},
        ttsProviderByLanguage={"kmr": "kurdishtts"},
        ttsProviderConfig={"openrouter": {"model": "elevenlabs/eleven-v4-turbo"}},
        ttsVoicesByProviderLanguage={
            "kurdishtts": {"kmr": ["kurmanji_236"]},  # keyed by code, read by locale tr-TR
            "openrouter": {"bn-BD": ["george", "eve"]},  # "eve" is not an ElevenLabs voice
        },
        ttsOpenaiApiKey="plaintext-dead-key",
    )
    keyring.set_password("anki-defs", "openRouterApiKey", "or-key")
    _make_db()

    assert run_startup_migrations() is True

    stored = _stored()
    assert stored["_settingsSchema"] == 2
    for gone in settings_migration.V2_REMOVED_SETTINGS:
        assert gone not in stored
    by_code = {e["code"]: e for e in stored["languages"]}
    assert list(by_code) == ["bn-IN", "es-MX", "kmr", "tlh"]  # defaultDeck's language first
    assert by_code["bn-IN"]["ttsLocale"] == "bn-BD"  # differs from the file's bn-IN
    assert by_code["bn-IN"]["tts"] == {"provider": "openrouter", "voices": ["george"]}
    assert "ttsLocale" not in by_code["es-MX"]  # nothing to override
    assert by_code["kmr"]["tts"] == {"provider": "kurdishtts", "voices": ["kurmanji_236"]}
    assert by_code["tlh"]["custom"] is True and by_code["tlh"]["name"] == "Klingon"
    assert keyring.get_password("anki-defs", "openRouterApiKey") == "or-key"  # secrets untouched

    backups = [b for b in _backups() if b.name.startswith("pre-settings-v2-")]
    assert len(backups) == 1
    assert "ttsOpenaiApiKey" in (backups[0] / "settings.json").read_text(encoding="utf-8")
    assert run_startup_migrations() is False  # once
