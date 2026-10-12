"""scripts/check-addon-package.py guards the built .ankiaddon archive."""

from __future__ import annotations

import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check-addon-package.py"


def check(tmp_path: Path, names: list[str]) -> subprocess.CompletedProcess[str]:
    archive = tmp_path / "x.ankiaddon"
    with zipfile.ZipFile(archive, "w") as z:
        for n in names:
            z.writestr(n, "x")
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(archive)], capture_output=True, text=True
    )


def test_clean_archive_passes(tmp_path):
    assert check(tmp_path, ["__init__.py", "_vendor/bottle.py"]).returncode == 0


@pytest.mark.parametrize(
    ("names", "message"),
    [
        (["_vendor/bottle.py", "meta.json"], "meta.json"),
        (["_vendor/bottle.py", "user_files/session.db"], "user_files"),
        (["__init__.py"], "bottle"),
    ],
)
def test_archive_with_user_data_or_without_bottle_fails(tmp_path, names, message):
    r = check(tmp_path, names)
    assert r.returncode == 1 and message in r.stderr
