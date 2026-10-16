"""Language definition files (``shared/languages/*.json``).

Settings-free on purpose: the settings migration, the TTS locale resolver and
the prompt builder all need the file-backed language data, and none of them may
import each other's settings machinery.
"""

from __future__ import annotations

import json
import logging
from functools import lru_cache
from typing import Any

from ..config import LANGUAGES_DIR

log = logging.getLogger(__name__)


def load_all_languages() -> dict[str, dict[str, Any]]:
    """Load all language files from shared/languages/, keyed by code."""
    langs: dict[str, dict[str, Any]] = {}
    if not LANGUAGES_DIR.exists():
        return langs
    for path in LANGUAGES_DIR.glob("*.json"):
        try:
            with open(path, encoding="utf-8") as f:
                lang = json.load(f)
                langs[lang["code"]] = lang
        except (json.JSONDecodeError, KeyError, OSError) as e:
            log.warning("Failed to load language file %s: %s", path, e)
    return langs


@lru_cache(maxsize=1)
def _cached() -> dict[str, dict[str, Any]]:
    return load_all_languages()


def file_language(code: str) -> dict[str, Any] | None:
    """The language file for *code* (exact, then its base code), or ``None`` if custom/unknown."""
    langs = _cached()
    if code in langs:
        return langs[code]
    if "-" in code:
        return langs.get(code.split("-", 1)[0])
    return None
