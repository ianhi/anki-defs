"""Helpers shared by registry parts (no rules here: only input plumbing)."""

from __future__ import annotations

import json
from typing import Any

from .runner import ROOT

Json = Any


def language(code: str) -> dict[str, Json]:
    """A ``shared/languages`` file, read directly (no settings)."""
    return json.loads((ROOT / "shared" / "languages" / f"{code}.json").read_text(encoding="utf-8"))
