"""Language definition files (``shared/languages/*.json``).

Settings-free on purpose: the settings migration, the TTS locale resolver and
the prompt builder all need the file-backed language data, and none of them may
import each other's settings machinery.
"""

from __future__ import annotations

from typing import Any

from . import shared_files


def file_language(code: str) -> dict[str, Any] | None:
    """The language file for *code* (exact, then its base code), or ``None`` if custom/unknown."""
    langs = shared_files.current().languages
    if code in langs:
        return langs[code]
    if "-" in code:
        return langs.get(code.split("-", 1)[0])
    return None
