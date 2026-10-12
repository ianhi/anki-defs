"""Shared keyring/consent/masking logic for settings — platform-agnostic.

Both python-server and anki-addon import from this module. Platform-specific
storage (JSON file vs Anki config) is handled via fallback callbacks passed
by each adapter.

This module MUST NOT import aqt, fastapi, or any platform-specific packages.
"""

from __future__ import annotations

import logging
import os
import sys
from typing import Any, Callable

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

KEYRING_SERVICE = "anki-defs"

SECRET_FIELDS = (
    "claudeApiKey",
    "geminiApiKey",
    "openRouterApiKey",
    "apiToken",
    "kurdishttsApiKey",
    "ttsOpenaiApiKey",
)

# API key fields shown to users (excludes apiToken which is internal)
VISIBLE_SECRET_FIELDS = (
    "claudeApiKey",
    "geminiApiKey",
    "openRouterApiKey",
    "kurdishttsApiKey",
    "ttsOpenaiApiKey",
)

# Fields the server owns. They are read internally (e.g. the bearer-token
# middleware) but never returned to the browser and never settable through
# the client-facing settings API. Server-side code may still write them via
# save_settings() directly (e.g. ensure_api_token at startup).
SERVER_OWNED_FIELDS = ("apiToken",)

MASK_CHAR = "\u2022"
_MASK_PREFIX = MASK_CHAR * 8

# ---------------------------------------------------------------------------
# D-Bus environment fix
# ---------------------------------------------------------------------------


def ensure_dbus() -> None:
    """Set DBUS_SESSION_BUS_ADDRESS if missing on Linux.

    Desktop sessions always have the D-Bus socket at /run/user/<uid>/bus but
    some environments (SSH, cron, systemd services, Anki's embedded Python)
    don't export the env var. The keyring SecretService backend needs it.
    """
    if sys.platform != "linux":
        return
    if os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        return
    bus = f"/run/user/{os.getuid()}/bus"
    if os.path.exists(bus):
        os.environ["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={bus}"


# Run before keyring is used
ensure_dbus()

# Now import keyring (after D-Bus is set up)
import keyring  # noqa: E402
import keyring.errors  # noqa: E402

# ---------------------------------------------------------------------------
# Keyring probe
# ---------------------------------------------------------------------------

_keyring_available: bool = False

# How long to wait for the keyring backend to answer the import-time probe.
# A locked or hung gnome-keyring-daemon would otherwise block the whole
# process indefinitely (observed in the wild). Override via the
# ``ANKI_DEFS_KEYRING_PROBE_TIMEOUT`` env var (seconds, float).
_KEYRING_PROBE_TIMEOUT = float(os.environ.get("ANKI_DEFS_KEYRING_PROBE_TIMEOUT", "2.0"))


def _probe_keyring() -> bool:
    """Test whether a usable keyring backend exists by doing a real read.

    Bounded by ``_KEYRING_PROBE_TIMEOUT`` so a wedged daemon can't hang
    process startup. If the probe times out we fall back to insecure
    storage with a warning, same as if the backend reported Fail.
    """
    import threading

    backend = keyring.get_keyring()
    if type(backend).__name__.startswith("Fail"):
        return False

    result: dict[str, bool] = {"ok": False}

    def _do_probe() -> None:
        try:
            keyring.get_password(KEYRING_SERVICE, "_probe")
            result["ok"] = True
        except (RuntimeError, keyring.errors.KeyringError):
            result["ok"] = False

    thread = threading.Thread(target=_do_probe, daemon=True)
    thread.start()
    thread.join(timeout=_KEYRING_PROBE_TIMEOUT)
    if thread.is_alive():
        log.warning(
            "Keyring probe timed out after %.1fs — backend (%s) appears wedged. "
            "Falling back to insecure storage.",
            _KEYRING_PROBE_TIMEOUT,
            type(backend).__name__,
        )
        return False
    return result["ok"]


_keyring_available = _probe_keyring()

if _keyring_available:
    log.info("Keyring backend: %s", type(keyring.get_keyring()).__name__)
else:
    log.info("No system keyring — will use fallback storage")

# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


# Settings fields that belonged to the old manual-note-type pipeline.
# When loading on-disk settings we delete these outright -- they are no
# longer referenced anywhere in the codebase, and leaving them around only
# confuses anyone reading the config file.
_DEAD_FIELDS = (
    "defaultModel",
    "fieldMapping",
    "clozeNoteType",
    "clozeFieldMapping",
    "mcClozeNoteType",
    "mcClozeFieldMapping",
)


def _migrate_settings(data: dict[str, Any]) -> dict[str, Any]:
    """Rewrite legacy on-disk settings to the current shape.

    This is a one-shot cleanup, not a compatibility shim: dead fields from
    the manual note-type pipeline are stripped, and pre-locale language
    codes (``bn`` -> ``bn-IN``) are promoted to the BCP-47 form the shared
    language files and TTS templates now expect.
    """
    if "englishToBanglaPrefix" in data and "translationPrefix" not in data:
        data["translationPrefix"] = data.pop("englishToBanglaPrefix")

    for field in _DEAD_FIELDS:
        data.pop(field, None)

    if data.get("targetLanguage") == "bn":
        data["targetLanguage"] = "bn-IN"

    if "noteTypePrefix" not in data:
        data["noteTypePrefix"] = "anki-defs"

    if "vocabCardTemplates" not in data:
        data["vocabCardTemplates"] = {
            "recognition": True,
            "production": False,
            "listening": True,
        }

    # Multi-provider TTS — provider is a per-language choice (no global default).
    # Migration: existing installs that had ttsDefaultProvider set get a
    # ttsProviderByLanguage entry for each language they use, so embedded
    # audio keeps working without a config rewrite.
    if "ttsProviderByLanguage" not in data:
        data["ttsProviderByLanguage"] = {}
    legacy_default = data.pop("ttsDefaultProvider", None)
    if legacy_default and isinstance(legacy_default, str):
        deck_languages = data.get("deckLanguages") or {}
        target_lang = data.get("targetLanguage")
        codes_in_use = set(deck_languages.values())
        if target_lang:
            codes_in_use.add(target_lang)
        for code in codes_in_use:
            data["ttsProviderByLanguage"].setdefault(code, legacy_default)
    if "ttsProviderConfig" not in data:
        data["ttsProviderConfig"] = {}
    if "ttsVoicesByProviderLanguage" not in data:
        data["ttsVoicesByProviderLanguage"] = {}

    return data


def keyring_available() -> bool:
    """Return whether a secure keyring backend is available."""
    return _keyring_available


def read_secret(field: str, fallback_read: Callable[[str], str]) -> str:
    """Read a secret from keyring, falling back to platform storage.

    Args:
        field: The secret field name (e.g. "geminiApiKey")
        fallback_read: Platform callback that reads a field from config storage
    """
    if _keyring_available:
        try:
            value = keyring.get_password(KEYRING_SERVICE, field)
            if value:
                return value
        except keyring.errors.KeyringError:
            log.debug("Keyring read failed for %s, using fallback", field)
    return fallback_read(field)


def write_secret(
    field: str, value: str, fallback_write: Callable[[str, str], None]
) -> None:
    """Write a secret to keyring, falling back to platform storage.

    Args:
        field: The secret field name
        value: The value to store (empty string to delete)
        fallback_write: Platform callback that writes a field to config storage
    """
    if _keyring_available:
        try:
            if value:
                keyring.set_password(KEYRING_SERVICE, field, value)
            else:
                try:
                    keyring.delete_password(KEYRING_SERVICE, field)
                except keyring.errors.PasswordDeleteError:
                    pass
            return
        except keyring.errors.KeyringError:
            log.debug("Keyring write failed for %s, using fallback", field)
    fallback_write(field, value)


def get_secrets(fallback_read: Callable[[str], str]) -> dict[str, str]:
    """Read all secret fields."""
    return {field: read_secret(field, fallback_read) for field in SECRET_FIELDS}


def mask_key(key: str) -> str:
    """Mask an API key for display (show last 4 chars)."""
    if not key:
        return ""
    return _MASK_PREFIX + key[-4:]


def is_masked(value: str) -> bool:
    """Check if a value is a masked key (starts with mask character)."""
    return isinstance(value, str) and value.startswith(MASK_CHAR)


def get_masked(settings: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of settings safe to send to the browser.

    API keys are masked; server-owned fields (the API token) are removed.
    """
    masked = dict(settings)
    for key in VISIBLE_SECRET_FIELDS:
        val = masked.get(key, "")
        masked[key] = mask_key(val) if val else ""
    for key in SERVER_OWNED_FIELDS:
        masked.pop(key, None)
    return masked


def strip_server_owned(updates: dict[str, Any]) -> dict[str, Any]:
    """Remove server-owned fields from a client-supplied settings update."""
    return {k: v for k, v in updates.items() if k not in SERVER_OWNED_FIELDS}


def has_new_secrets(updates: dict[str, Any]) -> bool:
    """Check if updates contain non-empty API key values."""
    return any(
        key in updates and updates[key] for key in VISIBLE_SECRET_FIELDS
    )


def strip_masked_keys(updates: dict[str, Any]) -> dict[str, Any]:
    """Remove masked API key values from updates (they haven't changed)."""
    result = dict(updates)
    for key in VISIBLE_SECRET_FIELDS:
        val = result.get(key, "")
        if is_masked(val):
            del result[key]
    return result
