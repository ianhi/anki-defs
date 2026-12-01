"""Load, run and compare conformance fixtures; shared by pytest and ``scripts/conformance.py``.

Format: ``shared/DOCS/conformance.md``. A fixture file is ``shared/conformance/<area>/<name>.json``
(``routes/`` and ``schema/`` hold other formats and are skipped, as are top-level files).
"""

from __future__ import annotations

import dataclasses
import json
import math
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
FIXTURES_DIR = ROOT / "shared" / "conformance"
NON_FIXTURE_AREAS = frozenset({"routes", "schema"})

FILE_KEYS = frozenset({"function", "description", "cases"})
CASE_KEYS = frozenset({"name", "input", "expected", "error", "comment"})
FLOAT_TOLERANCE = 1e-12

Json = Any


class FixtureFormatError(ValueError):
    """A fixture file does not follow the format."""


@dataclass(frozen=True)
class Case:
    function: str
    name: str
    input: Json
    # Exactly one of ``expected`` / ``error`` is present in the file.
    has_expected: bool
    expected: Json
    error: dict[str, Json] | None


@dataclass(frozen=True)
class Fixture:
    path: Path
    function: str
    description: str
    cases: tuple[Case, ...]


@dataclass(frozen=True)
class Outcome:
    """What running a case produced: a JSON value, or an error in neutral form."""

    value: Json = None
    error: dict[str, Json] | None = None


def fixture_paths(root: Path = FIXTURES_DIR) -> list[Path]:
    return sorted(
        p
        for area in root.iterdir()
        if area.is_dir() and area.name not in NON_FIXTURE_AREAS
        for p in area.glob("*.json")
    )


def _parse_case(path: Path, function: str, raw: Json) -> Case:
    if not isinstance(raw, dict):
        raise FixtureFormatError(f"{path}: a case must be an object")
    unknown = set(raw) - CASE_KEYS
    if unknown:
        raise FixtureFormatError(f"{path}: unknown case keys {sorted(unknown)}")
    name = raw.get("name")
    if not isinstance(name, str) or not name:
        raise FixtureFormatError(f"{path}: every case needs a non-empty 'name'")
    if "input" not in raw:
        raise FixtureFormatError(f"{path}: case {name!r} has no 'input'")
    if ("expected" in raw) == ("error" in raw):
        raise FixtureFormatError(f"{path}: case {name!r} needs exactly one of expected/error")
    error = raw.get("error")
    if error is not None and not (isinstance(error, dict) and isinstance(error.get("kind"), str)):
        raise FixtureFormatError(f"{path}: case {name!r} 'error' needs a string 'kind'")
    return Case(
        function=function,
        name=name,
        input=raw["input"],
        has_expected="expected" in raw,
        expected=raw.get("expected"),
        error=error,
    )


def load_fixture(path: Path) -> Fixture:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or set(raw) != FILE_KEYS:
        raise FixtureFormatError(f"{path}: needs exactly the keys {sorted(FILE_KEYS)}")
    function, description, cases = raw["function"], raw["description"], raw["cases"]
    if not isinstance(function, str) or not isinstance(description, str):
        raise FixtureFormatError(f"{path}: 'function' and 'description' must be strings")
    if not isinstance(cases, list) or not cases:
        raise FixtureFormatError(f"{path}: 'cases' must be a non-empty list")
    parsed = tuple(_parse_case(path, function, c) for c in cases)
    names = [c.name for c in parsed]
    duplicates = sorted({n for n in names if names.count(n) > 1})
    if duplicates:
        raise FixtureFormatError(f"{path}: duplicate case names {duplicates}")
    return Fixture(path=path, function=function, description=description, cases=parsed)


def load_all(root: Path = FIXTURES_DIR) -> list[Fixture]:
    return [load_fixture(p) for p in fixture_paths(root)]


def to_json(value: Any) -> Json:
    """A Python result as plain JSON: tuples become lists, sets sorted lists, dataclasses
    objects. Anything else that JSON cannot hold is a registry bug."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, dict):
        return {str(k): to_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_json(v) for v in value]
    if isinstance(value, (set, frozenset)):
        return sorted(to_json(v) for v in value)
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return to_json(dataclasses.asdict(value))
    raise TypeError(f"not JSON-representable: {type(value).__name__}")


Function = Callable[[Json], Any]
ErrorMapper = Callable[[Exception], "dict[str, Json]"]


def run_case(
    case: Case,
    functions: dict[str, Function],
    errors: list[tuple[type[Exception], ErrorMapper]],
) -> Outcome:
    """Runs one case. An exception listed in ``errors`` becomes its neutral form; any other
    exception propagates (a crash is never an expected outcome)."""
    fn = functions[case.function]
    try:
        return Outcome(value=to_json(fn(case.input)))
    except tuple(cls for cls, _ in errors) as e:
        for cls, mapper in errors:
            if isinstance(e, cls):
                return Outcome(error=mapper(e))
        raise


def json_equal(a: Json, b: Json) -> bool:
    """Equality of parsed JSON; numbers compare within ``FLOAT_TOLERANCE``."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(a, b, rel_tol=FLOAT_TOLERANCE, abs_tol=FLOAT_TOLERANCE)
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(json_equal(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(json_equal(x, y) for x, y in zip(a, b))
    return type(a) is type(b) and a == b


def mismatch(case: Case, outcome: Outcome) -> str | None:
    """``None`` when the outcome matches the case, else a readable difference."""
    if case.has_expected:
        if outcome.error is not None:
            return f"expected {_dump(case.expected)}, got error {_dump(outcome.error)}"
        if not json_equal(case.expected, outcome.value):
            return f"expected {_dump(case.expected)}, got {_dump(outcome.value)}"
        return None
    if outcome.error is None:
        return f"expected error {_dump(case.error)}, got {_dump(outcome.value)}"
    if not json_equal(case.error, outcome.error):
        return f"expected error {_dump(case.error)}, got error {_dump(outcome.error)}"
    return None


def _dump(value: Json) -> str:
    return json.dumps(value, ensure_ascii=False)


def rewrite_outcomes(path: Path, outcomes: dict[str, Outcome]) -> bool:
    """Sets each case's ``expected``/``error`` from ``outcomes`` (by case name), keeping names,
    order and every other key. Returns whether the file's content changed."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    new_cases = []
    for case in raw["cases"]:
        outcome = outcomes[case["name"]]
        updated: dict[str, Json] = {}
        for key, value in case.items():
            if key in ("expected", "error"):
                continue
            updated[key] = value
            if key == "input":
                if outcome.error is None:
                    updated["expected"] = outcome.value
                else:
                    updated["error"] = outcome.error
        new_cases.append(updated)
    if new_cases == raw["cases"]:
        return False
    raw["cases"] = new_cases
    path.write_text(json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return True
