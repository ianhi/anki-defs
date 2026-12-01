#!/usr/bin/env python3
"""Check or fill the conformance fixtures (``shared/conformance/``) from the Python backend.

The fixtures are the spec both backends must pass (``shared/DOCS/conformance.md``).

    uv run --project python-server python scripts/conformance.py --check   # fail on disagreement
    uv run --project python-server python scripts/conformance.py --write   # fill expected/error

``--write`` rewrites only each case's ``expected``/``error`` (names, order and comments stay),
then formats the changed files with Prettier so ``npm run check`` stays green. Review the diff:
a rewritten ``expected`` is a behavior change both backends must agree on.
"""

from __future__ import annotations

import argparse
import logging
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "python-server"))

from tests.conformance import runner  # noqa: E402
from tests.conformance.registry import ERRORS, FUNCTIONS  # noqa: E402


def _check(fixtures: list[runner.Fixture]) -> int:
    failures = 0
    for fixture in fixtures:
        for case in fixture.cases:
            problem = runner.mismatch(case, runner.run_case(case, FUNCTIONS, ERRORS))
            if problem:
                failures += 1
                rel = fixture.path.relative_to(ROOT)
                print(f"FAIL {rel} :: {case.name}: {problem}")
    total = sum(len(f.cases) for f in fixtures)
    print(f"conformance: {total - failures}/{total} cases agree with Python")
    return 1 if failures else 0


def _write(fixtures: list[runner.Fixture]) -> int:
    changed: list[Path] = []
    for fixture in fixtures:
        outcomes = {c.name: runner.run_case(c, FUNCTIONS, ERRORS) for c in fixture.cases}
        if runner.rewrite_outcomes(fixture.path, outcomes):
            changed.append(fixture.path)
    for path in changed:
        print(f"wrote {path.relative_to(ROOT)}")
    if changed:
        npx = shutil.which("npx")
        if npx:
            subprocess.run([npx, "prettier", "--write", *map(str, changed)], cwd=ROOT, check=True)
        else:
            print("npx not found: run `npm run format` before committing")
    print(f"conformance: {len(changed)} file(s) changed")
    return 0


def main() -> int:
    # The rules under test log (breaker trips, unpriced calls); fixtures trip them on purpose.
    logging.disable(logging.CRITICAL)
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="fail when Python disagrees")
    mode.add_argument("--write", action="store_true", help="fill expected/error from Python")
    args = parser.parse_args()

    fixtures = runner.load_all()
    unknown = sorted({f.function for f in fixtures} - FUNCTIONS.keys())
    if unknown:
        print(f"fixtures name functions missing from the registry: {unknown}")
        return 1
    return _write(fixtures) if args.write else _check(fixtures)


if __name__ == "__main__":
    sys.exit(main())
