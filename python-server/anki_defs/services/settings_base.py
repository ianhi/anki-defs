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

from .limits import SETTINGS_FIELDS, STORY

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

KEYRING_SERVICE = "anki-defs"

# Field lists both backends use: shared/data/settings-fields.json.
SECRET_FIELDS: tuple[str, ...] = tuple(SETTINGS_FIELDS["secretFields"])

# API key fields shown to users (excludes apiToken which is internal)
VISIBLE_SECRET_FIELDS: tuple[str, ...] = tuple(SETTINGS_FIELDS["visibleSecretFields"])

# Fields the server owns. They are read internally (e.g. the bearer-token
# middleware) but never returned to the browser and never settable through
# the client-facing settings API. Server-side code may still write them via
# save_settings() directly (e.g. ensure_api_token at startup).
SERVER_OWNED_FIELDS: tuple[str, ...] = tuple(SETTINGS_FIELDS["serverOwnedFields"])

# Graded reader: share of a story's running words the user should already know.
STORY_PCT_MIN: int = STORY["knownPctMin"]
STORY_PCT_MAX: int = STORY["knownPctMax"]
STORY_PCT_DEFAULT: int = STORY["knownPctDefault"]

# Graded reader CEFR levels (shared/types.ts ``STORY_LEVELS`` is checked against the same data).
STORY_LEVELS: tuple[str, ...] = tuple(STORY["levels"])
STORY_LEVEL_DEFAULT: str = STORY["levelDefault"]

MASK_CHAR: str = SETTINGS_FIELDS["maskChar"]
_MASK_PREFIX = MASK_CHAR * SETTINGS_FIELDS["maskPrefixLength"]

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


def _log_missing_backend() -> None:
    """Say why keyring found no backend. On Linux it is usually secretstorage failing to
    import, e.g. a compiled dependency (cffi) built for another Python version."""
    if sys.platform != "linux":
        log.warning("keyring found no usable backend")
        return
    try:
        import secretstorage  # noqa: F401  # pyright: ignore[reportMissingImports]
    except ImportError as e:
        log.warning(
            "keyring found no usable backend: secretstorage cannot import (%s) on Python %s",
            e,
            sys.version.split()[0],
        )
    else:
        log.warning("keyring found no usable backend (secretstorage imports fine)")


def _probe_keyring() -> bool:
    """Test whether a usable keyring backend exists by doing a real read.

    Bounded by ``_KEYRING_PROBE_TIMEOUT`` so a wedged daemon can't hang
    process startup. If the probe times out we fall back to insecure
    storage with a warning, same as if the backend reported Fail.
    """
    import threading

    backend = keyring.get_keyring()
    if type(backend).__module__ == "keyring.backends.fail":
        _log_missing_backend()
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


# Per-language deck choices: where Chat cards go, and where Reader cards go (unset = Chat's).
DECK_CHOICES = ("chatDeck", "readerDeck")


def map_language_decks(settings: dict[str, Any]) -> dict[str, str]:
    """``deckLanguages`` plus each language's Chat/Reader deck mapped to that language.

    A deck already mapped keeps its mapping (the user's explicit choice wins), so a deck
    chosen for a language is always one of its decks, whose words count as known.
    """
    mapped: dict[str, str] = dict(settings.get("deckLanguages") or {})
    for entry in settings.get("languages") or []:
        for key in DECK_CHOICES:
            deck = entry.get(key)
            if deck and entry.get("code"):
                mapped.setdefault(deck, entry["code"])
    return mapped


def normalize_languages(settings: dict[str, Any]) -> list[dict[str, Any]]:
    """The ``languages`` list in its canonical form, for the post-save *settings*.

    Run by both backends on every save (and at the end of the v2 migration):

    - entries without a code are dropped and duplicate codes collapse (first wins);
    - ``ttsLocale`` is stored in hyphen form (``es_US`` -> ``es-US``);
    - ``chatDeck`` / ``readerDeck`` are trimmed and dropped when empty;
    - every ``deckLanguages`` value missing from the list is appended, with
      ``tts.provider = ttsDefaultProvider`` (or ``None``);
    - each ``tts.voices`` is filtered to what the language's provider accepts under
      the post-save ``ttsProviderConfig``, so changing a model prunes stale voices.
      Providers without a static voice list (Google, kurdishtts) are left as-is.
    """
    from . import tts_providers  # lazy: provider modules import route helpers

    out: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add(raw: dict[str, Any]) -> None:
        code = str(raw.get("code") or "").strip()
        if not code:
            return
        if code in seen:
            log.info("Dropping duplicate language entry %s", code)
            return
        seen.add(code)
        entry: dict[str, Any] = {
            k: v for k, v in raw.items() if k not in ("tts", "ttsLocale", *DECK_CHOICES)
        }
        entry["code"] = code
        for key in DECK_CHOICES:
            deck = raw.get(key)
            if isinstance(deck, str) and deck.strip():
                entry[key] = deck.strip()
        locale = str(raw.get("ttsLocale") or "").strip().replace("_", "-")
        if locale:
            entry["ttsLocale"] = locale
        tts_cfg: dict[str, Any] = raw["tts"] if isinstance(raw.get("tts"), dict) else {}
        provider_id = tts_cfg.get("provider") or None
        voices = [v for v in tts_cfg.get("voices") or [] if isinstance(v, str) and v.strip()]
        provider = tts_providers.PROVIDERS_BY_ID.get(provider_id) if provider_id else None
        if provider is not None:
            try:
                allowed = provider.allowed_voices(settings)
            except ValueError:  # unknown model: leave the pool, the provider reports it
                allowed = None
            if allowed is not None:
                kept = [v for v in voices if v in allowed]
                if len(kept) != len(voices):
                    log.info(
                        "Dropped %d voice(s) of %s that its configured model does not offer",
                        len(voices) - len(kept),
                        code,
                    )
                voices = kept
        entry["tts"] = {"provider": provider_id, "voices": voices}
        out.append(entry)

    for raw in settings.get("languages") or []:
        if isinstance(raw, dict):
            add(raw)
    default_provider = settings.get("ttsDefaultProvider") or None
    for code in (settings.get("deckLanguages") or {}).values():
        if code and code not in seen:
            add({"code": code, "tts": {"provider": default_provider, "voices": []}})
    return out


def keyring_available() -> bool:
    """Return whether a secure keyring backend is available."""
    return _keyring_available


def read_secret(field: str, fallback_read: Callable[[str], str]) -> str:
    """Read a secret from keyring, falling back to platform storage.

    Args:
        field: The secret field name (e.g. "openRouterApiKey")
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


def keyring_value(field: str) -> str | None:
    """The keyring's value for ``field`` alone (no fallback); None when absent or unreadable."""
    if not _keyring_available:
        return None
    try:
        return keyring.get_password(KEYRING_SERVICE, field) or None
    except keyring.errors.KeyringError:
        log.debug("Keyring read failed for %s", field)
        return None


def write_secret(field: str, value: str, fallback_write: Callable[[str, str], None]) -> None:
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


def clamp_story_pct(value: Any) -> int:
    """A ``storyTargetKnownPct`` value forced into range (default for anything non-numeric)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return STORY_PCT_DEFAULT
    return max(STORY_PCT_MIN, min(STORY_PCT_MAX, int(value)))


def normalize_story_level(value: Any) -> str:
    """A ``storyLevel`` value, or the default for anything that is not a known level."""
    return value if isinstance(value, str) and value in STORY_LEVELS else STORY_LEVEL_DEFAULT


def normalize_updates(updates: dict[str, Any]) -> dict[str, Any]:
    """Validate/clamp client-supplied settings before they are saved (both backends).

    A ``null`` value means "unchanged", like a missing key: clearing a secret takes ``""``.
    """
    result = {k: v for k, v in updates.items() if v is not None}
    if "storyTargetKnownPct" in result:
        result["storyTargetKnownPct"] = clamp_story_pct(result["storyTargetKnownPct"])
    if "storyLevel" in result:
        result["storyLevel"] = normalize_story_level(result["storyLevel"])
    return result


def has_new_secrets(updates: dict[str, Any]) -> bool:
    """Check if updates contain non-empty API key values."""
    return any(key in updates and updates[key] for key in VISIBLE_SECRET_FIELDS)


def strip_masked_keys(updates: dict[str, Any]) -> dict[str, Any]:
    """Remove masked API key values from updates (they haven't changed)."""
    result = dict(updates)
    for key in VISIBLE_SECRET_FIELDS:
        val = result.get(key, "")
        if is_masked(val):
            del result[key]
    return result
