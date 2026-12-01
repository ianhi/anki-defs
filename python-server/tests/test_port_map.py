"""``shared/conformance/port-map.json``: every services module has a Kotlin decision.

A new module under ``anki_defs/services/`` fails here until it gets an entry (root ``CLAUDE.md``,
"Two backends, one spec"). The Kotlin side (``PortMapTest``) checks the listed files against
each status.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import anki_defs

from .conformance import runner

SERVICES = Path(anki_defs.__file__).parent / "services"
PORT_MAP = runner.FIXTURES_DIR / "port-map.json"
STATUSES = {"ported", "partial", "pending", "excluded"}


def _modules() -> dict[str, Any]:
    return json.loads(PORT_MAP.read_text(encoding="utf-8"))["modules"]


def _service_modules() -> set[str]:
    return {
        p.relative_to(SERVICES).as_posix()
        for p in SERVICES.rglob("*.py")
        if p.name != "__init__.py" and "__pycache__" not in p.parts
    }


def test_every_services_module_is_mapped() -> None:
    mapped = set(_modules())
    missing = sorted(_service_modules() - mapped)
    stale = sorted(mapped - _service_modules())
    assert not missing, f"services modules without a port-map.json entry: {missing}"
    assert not stale, f"port-map.json entries for modules that do not exist: {stale}"


def test_entries_are_well_formed() -> None:
    for module, entry in _modules().items():
        status = entry.get("status")
        assert status in STATUSES, f"{module}: status {status!r}"
        assert set(entry) <= {"kotlin", "status", "fixtures", "reason", "note"}, module
        if status == "excluded":
            assert entry.get("reason"), f"{module}: excluded needs a reason"
            assert not entry.get("kotlin"), f"{module}: excluded lists Kotlin files"
        else:
            assert entry.get("kotlin"), f"{module}: needs its Kotlin file(s)"
            assert all(k.startswith(("$core/", "$app/")) for k in entry["kotlin"]), module


def test_every_fixture_belongs_to_exactly_one_module() -> None:
    claimed: dict[str, str] = {}
    for module, entry in _modules().items():
        for fixture in entry.get("fixtures", []):
            assert fixture not in claimed, f"{fixture} listed by {claimed[fixture]} and {module}"
            assert (runner.FIXTURES_DIR / fixture).is_file(), f"{module}: no fixture {fixture}"
            claimed[fixture] = module
    files = {p.relative_to(runner.FIXTURES_DIR).as_posix() for p in runner.fixture_paths()}
    unclaimed = sorted(files - claimed.keys())
    assert not unclaimed, f"fixtures no port-map.json module lists: {unclaimed}"
