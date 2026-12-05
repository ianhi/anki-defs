"""Tests for settings service."""

from __future__ import annotations

import json

from anki_defs.services.settings import get_settings, save_settings


def test_save_and_load(tmp_path, monkeypatch):
    from anki_defs import config

    settings_file = config.SETTINGS_FILE
    save_settings({"openRouterModel": "google/gemma-4-31b-it"})
    assert settings_file.exists()

    settings = get_settings()
    assert settings["openRouterModel"] == "google/gemma-4-31b-it"
    # Defaults still present
    assert settings["activeLanguage"] == ""


def test_env_overrides_file_settings(monkeypatch):
    save_settings({"openRouterApiKey": "file-key"})
    monkeypatch.setenv("OPENROUTER_API_KEY", "env-key")
    monkeypatch.setenv("OPENROUTER_VISION_MODEL", "google/gemma-4-31b-it")
    settings = get_settings()
    assert settings["openRouterApiKey"] == "env-key"
    assert settings["openRouterVisionModel"] == "google/gemma-4-31b-it"


def test_removed_provider_env_vars_are_ignored(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "a")
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    settings = get_settings()
    for gone in ("geminiApiKey", "claudeApiKey", "aiProvider", "geminiModel"):
        assert gone not in settings


def test_legacy_renames_run_through_the_shared_startup_path() -> None:
    from anki_defs import config
    from anki_defs.services.settings import run_startup_migrations

    config.SETTINGS_FILE.write_text(
        json.dumps({"englishToBanglaPrefix": "bn:", "fieldMapping": {}, "openRouterModel": "x/y"}),
        encoding="utf-8",
    )
    run_startup_migrations()
    stored = json.loads(config.SETTINGS_FILE.read_text(encoding="utf-8"))
    assert stored["translationPrefix"] == "bn:"
    assert "englishToBanglaPrefix" not in stored and "fieldMapping" not in stored
    assert stored["openRouterModel"] == "x/y"


class TestSaveNormalizesLanguages:
    def test_deck_language_write_adds_the_language(self):
        """A header deck->language write (no languages key) still lists the language."""
        save_settings({"deckLanguages": {"Tamil": "ta-IN"}})
        (entry,) = get_settings()["languages"]
        assert entry == {"code": "ta-IN", "tts": {"provider": "openrouter", "voices": []}}

    def test_changing_the_model_prunes_voices_of_the_old_model(self):
        eleven, grok = "elevenlabs/eleven-v4-turbo", "x-ai/grok-voice-tts-1.0"
        pick = _voices_of("openrouter", eleven)[0]
        assert pick not in _voices_of("openrouter", grok)
        save_settings(
            {
                "ttsProviderConfig": {"openrouter": {"model": eleven}},
                "languages": [
                    {"code": "bn-IN", "tts": {"provider": "openrouter", "voices": [pick]}}
                ],  # noqa: E501
            }
        )
        assert get_settings()["languages"][0]["tts"]["voices"] == [pick]
        save_settings({"ttsProviderConfig": {"openrouter": {"model": grok}}})  # no `languages` sent
        assert get_settings()["languages"][0]["tts"]["voices"] == []

    def test_locale_is_hyphenated_and_duplicates_collapse(self):
        save_settings(
            {
                "languages": [
                    {"code": "es-MX", "ttsLocale": "es_US", "tts": {"provider": None}},
                    {"code": "es-MX", "tts": {"provider": None, "voices": []}},
                ]
            }
        )
        (entry,) = get_settings()["languages"]
        assert entry["ttsLocale"] == "es-US"


def _voices_of(provider_id: str, model: str) -> list[str]:
    from anki_defs.services import tts

    return [v["id"] for v in tts.list_available_voices(provider_id, "en-US", {}, model=model)]


def test_file_permissions():
    import os
    import stat

    from anki_defs import config

    save_settings({"openRouterModel": "x/y"})
    mode = os.stat(config.SETTINGS_FILE).st_mode
    assert mode & stat.S_IRWXG == 0  # No group access
    assert mode & stat.S_IRWXO == 0  # No other access


class _MemoryStore:
    def __init__(self, data: dict) -> None:
        self.data = dict(data)

    def read(self) -> dict:
        return dict(self.data)

    def write(self, data: dict) -> None:
        self.data = dict(data)

    def defaults(self) -> dict:
        return {}


def test_save_keeps_a_store_secret_the_keyring_lacks():
    """A secret saved while no keyring existed must survive a save once one appears."""
    from anki_defs.services.settings_core import SettingsService

    store = _MemoryStore({"openRouterApiKey": "sk-plain", "_insecureStorageConsent": True})
    service = SettingsService(store)
    service.save_settings({"openRouterModel": "google/gemini-3.8-flash"})
    assert store.data["openRouterApiKey"] == "sk-plain"
    assert service.get_settings()["openRouterApiKey"] == "sk-plain"


def test_startup_moves_store_secrets_into_the_keyring():
    import keyring

    from anki_defs.services.settings_base import KEYRING_SERVICE
    from anki_defs.services.settings_core import SettingsService

    keyring.set_password(KEYRING_SERVICE, "apiToken", "token-in-keyring")
    store = _MemoryStore({"openRouterApiKey": "sk-plain", "apiToken": "older-token"})
    service = SettingsService(store)
    assert service.move_store_secrets_to_keyring() == ["openRouterApiKey"]
    assert keyring.get_password(KEYRING_SERVICE, "openRouterApiKey") == "sk-plain"
    assert "openRouterApiKey" not in store.data
    # The keyring already held a different token (it wins on read): the store copy is kept.
    assert store.data["apiToken"] == "older-token"
    assert service.get_settings()["apiToken"] == "token-in-keyring"


def test_saving_a_new_secret_drops_the_older_store_copy():
    import keyring

    from anki_defs.services.settings_base import KEYRING_SERVICE
    from anki_defs.services.settings_core import SettingsService

    keyring.set_password(KEYRING_SERVICE, "apiToken", "token-in-keyring")
    store = _MemoryStore({"kurdishttsApiKey": "old"})
    service = SettingsService(store)
    service.save_settings({"kurdishttsApiKey": "new"})
    assert keyring.get_password(KEYRING_SERVICE, "kurdishttsApiKey") == "new"
    assert "kurdishttsApiKey" not in store.data


def test_a_save_keeps_an_unreadable_file_aside_instead_of_replacing_it():
    from anki_defs import config

    config.SETTINGS_FILE.write_text("{ not json", encoding="utf-8")
    save_settings({"ttsEnabled": True})
    aside = config.SETTINGS_FILE.with_name("settings.json.unreadable-1")
    assert aside.read_text(encoding="utf-8") == "{ not json"
    assert json.loads(config.SETTINGS_FILE.read_text(encoding="utf-8"))["ttsEnabled"] is True
