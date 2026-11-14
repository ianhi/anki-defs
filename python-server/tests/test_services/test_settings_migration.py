"""Startup settings migrations (schema v2, v3 and legacy renames).

Everything runs in temp dirs against the in-memory fake keyring from
``conftest.py``; the real ``~/.config/anki-defs`` and system keyring are never
touched.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import keyring
import pytest

from anki_defs import config
from anki_defs.services import settings_base, settings_migration
from anki_defs.services.settings import run_startup_migrations


@pytest.fixture(autouse=True)
def _patch_migration_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings_migration, "CONFIG_DIR", config.CONFIG_DIR)
    monkeypatch.setattr(settings_migration, "DB_FILE", config.DB_FILE)
    # Safety net: tests must never be pointed at the real config dir.
    assert "tmp" in str(config.CONFIG_DIR) or "pytest" in str(config.CONFIG_DIR)


def _write_old_settings(**extra: object) -> None:
    data = {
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


def test_google_tts_reads_its_own_key() -> None:
    from anki_defs.services.tts_providers import google

    assert google.PROVIDER._api_key({"ttsGoogleApiKey": "k"}) == "k"
    assert google.PROVIDER._api_key({"geminiApiKey": "old"}) == ""
    assert "ttsGoogleApiKey" in settings_base.SECRET_FIELDS
    assert "ttsGoogleApiKey" in settings_base.VISIBLE_SECRET_FIELDS
    for gone in ("geminiApiKey", "claudeApiKey"):
        assert gone not in settings_base.SECRET_FIELDS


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
    assert stored["_settingsSchema"] == 3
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


# ---------------------------------------------------------------------------
# Settings schema v3: a Chat deck per language
# ---------------------------------------------------------------------------


def test_v3_migration_turns_the_default_deck_into_per_language_chat_decks() -> None:
    config.SETTINGS_FILE.write_text(
        json.dumps(
            {
                "_settingsSchema": 2,
                "defaultDeck": "Spanish::Verbs",  # maps to es-MX through its parent
                "deckLanguages": {
                    "Spanish": "es-MX",
                    "Immersion": "es-MX",
                    "Bangla::Vocab": "bn-IN",
                },
                "languages": [{"code": "bn-IN"}, {"code": "es-MX", "readerDeck": "Immersion"}],
            }
        ),
        encoding="utf-8",
    )
    _make_db()

    assert run_startup_migrations() is True

    stored = _stored()
    by_code = {e["code"]: e for e in stored["languages"]}
    assert stored["_settingsSchema"] == 3 and "defaultDeck" not in stored
    assert stored["activeLanguage"] == "es-MX"
    assert by_code["es-MX"]["chatDeck"] == "Spanish::Verbs"  # the old default deck
    assert by_code["es-MX"]["readerDeck"] == "Immersion"  # kept as set
    assert by_code["bn-IN"]["chatDeck"] == "Bangla::Vocab"  # first deck mapped to it
    assert "readerDeck" not in by_code["bn-IN"]  # unset = the Chat deck
    assert len([b for b in _backups() if b.name.startswith("pre-settings-v3-")]) == 1
    assert run_startup_migrations() is False  # once
