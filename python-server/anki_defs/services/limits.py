"""Limits both backends share, loaded once from ``shared/data/limits.json``.

The breaker thresholds, input caps, stream timing and graded-story bounds are data so the Kotlin
backend reads the same numbers (root ``CLAUDE.md``, "Two backends, one spec"). Modules keep their
own constant names and take the values from here; environment overrides stay in those modules.
"""

from __future__ import annotations

import json
from typing import Any

from ..config import DATA_DIR


def _load(name: str) -> dict[str, Any]:
    with open(DATA_DIR / name, encoding="utf-8") as f:
        return json.load(f)


LIMITS: dict[str, Any] = _load("limits.json")
AI_BREAKER: dict[str, Any] = LIMITS["aiBreaker"]
AI: dict[str, int] = LIMITS["ai"]
CHAT: dict[str, int] = LIMITS["chat"]
WORD_CACHE: dict[str, int] = LIMITS["wordCache"]
LEMMA_INDEX: dict[str, int] = LIMITS["lemmaIndex"]
SESSION: dict[str, int] = LIMITS["session"]
STREAM: dict[str, Any] = LIMITS["stream"]
INPUT: dict[str, int] = LIMITS["input"]
READER: dict[str, int] = LIMITS["reader"]
PDF: dict[str, int] = LIMITS["pdf"]
PHOTO: dict[str, int] = LIMITS["photo"]
STORY: dict[str, Any] = LIMITS["story"]
TTS: dict[str, int] = LIMITS["tts"]

SETTINGS_FIELDS: dict[str, Any] = _load("settings-fields.json")
