"""Runs every conformance fixture in ``shared/conformance/`` against the Python backend."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from .conformance import runner
from .conformance.registry import ERRORS, FUNCTIONS

_FIXTURES = runner.load_all()
_CASES = [(f, c) for f in _FIXTURES for c in f.cases]


@pytest.mark.parametrize(
    ("fixture", "case"),
    _CASES,
    ids=[f"{f.path.parent.name}/{f.path.stem}::{c.name}" for f, c in _CASES],
)
def test_case(fixture: runner.Fixture, case: runner.Case) -> None:
    problem = runner.mismatch(case, runner.run_case(case, FUNCTIONS, ERRORS))
    assert problem is None, f"{fixture.path.name} / {case.name}: {problem}"


def test_every_fixture_function_is_registered() -> None:
    unknown = sorted({f.function for f in _FIXTURES} - FUNCTIONS.keys())
    assert not unknown, f"fixtures name functions missing from the registry: {unknown}"


def test_every_registered_function_has_a_fixture() -> None:
    orphans = sorted(FUNCTIONS.keys() - {f.function for f in _FIXTURES})
    assert not orphans, f"registry entries without a fixture file: {orphans}"


def test_one_file_per_function() -> None:
    functions = [f.function for f in _FIXTURES]
    assert len(functions) == len(set(functions)), "two fixture files name the same function"


# --- the format itself ---


def _write(tmp_path: Path, body: object) -> Path:
    area = tmp_path / "area"
    area.mkdir(exist_ok=True)
    path = area / "f.json"
    path.write_text(json.dumps(body), encoding="utf-8")
    return path


def _file(**case: object) -> dict[str, object]:
    return {"function": "m.f", "description": "d", "cases": [case]}


@pytest.mark.parametrize(
    "body",
    [
        {"function": "m.f", "description": "d", "cases": []},
        {"function": "m.f", "cases": [{"name": "a", "input": 1, "expected": 1}]},
        _file(name="a", input=1),
        _file(name="a", input=1, expected=1, error={"kind": "value_error"}),
        _file(name="a", input=1, expect=1),
        _file(name="", input=1, expected=1),
        _file(name="a", input=1, error={"status": 400}),
        {
            "function": "m.f",
            "description": "d",
            "cases": [{"name": "a", "input": 1, "expected": 1}] * 2,
        },
    ],
    ids=[
        "no cases",
        "no description",
        "no outcome",
        "both outcomes",
        "unknown key",
        "empty name",
        "error without kind",
        "duplicate names",
    ],
)
def test_malformed_fixture_is_refused(tmp_path: Path, body: object) -> None:
    with pytest.raises(runner.FixtureFormatError):
        runner.load_fixture(_write(tmp_path, body))


def test_routes_and_schema_dirs_are_not_fixtures(tmp_path: Path) -> None:
    for area in ("routes", "schema", "headwords"):
        (tmp_path / area).mkdir()
        (tmp_path / area / "x.json").write_text("{}", encoding="utf-8")
    (tmp_path / "port-map.json").write_text("{}", encoding="utf-8")
    assert [p.parent.name for p in runner.fixture_paths(tmp_path)] == ["headwords"]


def test_json_equal_rules() -> None:
    assert runner.json_equal(0.1 + 0.2, 0.3)
    assert runner.json_equal(1, 1.0)
    assert not runner.json_equal(True, 1)
    assert not runner.json_equal({"a": 1}, {"a": 1, "b": 2})
    assert not runner.json_equal(["a", "b"], ["b", "a"])


def test_to_json_sorts_sets_and_lists_tuples() -> None:
    assert runner.to_json({"s": {"b", "a"}, "t": (1, 2)}) == {"s": ["a", "b"], "t": [1, 2]}
    with pytest.raises(TypeError):
        runner.to_json(object())


def test_unregistered_exception_propagates() -> None:
    case = runner.Case("m.f", "a", None, True, None, None)

    def boom(_: object) -> object:
        raise KeyError("x")

    with pytest.raises(KeyError):
        runner.run_case(case, {"m.f": boom}, ERRORS)


def test_rewrite_keeps_names_order_and_comments(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        {
            "function": "m.f",
            "description": "d",
            "cases": [
                {"name": "b", "input": 2, "error": {"kind": "value_error"}, "comment": "c"},
                {"name": "a", "input": 1, "expected": 0},
            ],
        },
    )
    outcomes = {"b": runner.Outcome(value=4), "a": runner.Outcome(error={"kind": "value_error"})}
    assert runner.rewrite_outcomes(path, outcomes)
    cases = json.loads(path.read_text(encoding="utf-8"))["cases"]
    assert cases == [
        {"name": "b", "input": 2, "expected": 4, "comment": "c"},
        {"name": "a", "input": 1, "error": {"kind": "value_error"}},
    ]
    assert not runner.rewrite_outcomes(path, outcomes)
