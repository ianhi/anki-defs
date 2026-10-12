"""The server's bearer token: generation, validation, storage.

Shared by both servers, the ``token`` CLI and the ``/api/auth/token`` route.
Storage goes through ``settings`` (keyring first), which the add-on replaces
with its own wrapper, so this module is identical on both backends.
"""

from __future__ import annotations

import secrets

from .settings import get_settings, save_settings

MIN_TOKEN_LENGTH = 16
MAX_TOKEN_LENGTH = 256


def generate_token() -> str:
    return secrets.token_urlsafe(32)


def validate_token(value: object) -> str | None:
    """Return an error message, or None if ``value`` is an acceptable token."""
    if not isinstance(value, str):
        return "Token must be a string"
    if not MIN_TOKEN_LENGTH <= len(value) <= MAX_TOKEN_LENGTH:
        return f"Token must be {MIN_TOKEN_LENGTH}-{MAX_TOKEN_LENGTH} characters"
    if not value.isascii() or not value.isprintable() or any(c.isspace() for c in value):
        return "Token must be printable ASCII without whitespace"
    return None


def get_token() -> str:
    return str(get_settings().get("apiToken") or "")


def set_token(value: str) -> None:
    """Store ``value`` (already validated by the caller)."""
    save_settings({"apiToken": value})


def ensure_token() -> tuple[str, bool]:
    """Return ``(token, generated)``, creating a token on first run."""
    current = get_token()
    if current:
        return current, False
    token = generate_token()
    set_token(token)
    return token, True
