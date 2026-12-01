"""``"module.function"`` → a callable taking the case ``input``; neutral error kinds.

Every fixture's ``function`` must be here, and every entry must have a fixture file. The Kotlin
runner keeps the same registry (``android/core/src/test/.../conformance/Registry.kt``).
"""

from __future__ import annotations

from anki_defs.services import headwords
from anki_defs.services.http_errors import ClientError

from .runner import ErrorMapper, Function, Json


def _client_error(e: Exception) -> dict[str, Json]:
    assert isinstance(e, ClientError)
    return {"kind": "client_error", "status": e.status}


FUNCTIONS: dict[str, Function] = {
    "headwords.normalize_word": lambda i: headwords.normalize_word(i["text"]),
}

# First match wins: list subclasses before their bases. ``value_error`` stays last because
# ``ValueError`` is a base of many library errors.
ERRORS: list[tuple[type[Exception], ErrorMapper]] = [
    (ClientError, _client_error),
    (ValueError, lambda e: {"kind": "value_error"}),
]
