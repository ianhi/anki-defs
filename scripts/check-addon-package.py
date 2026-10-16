#!/usr/bin/env python3
"""Verify a built .ankiaddon archive: no user data in, Bottle vendored.

Usage: check-addon-package.py path/to/anki-defs.ankiaddon
Exit status 1 (with a message on stderr) if the archive would ship Anki's
``meta.json`` (may hold API keys), the ``.dev-install`` marker (enables the
dev-only reload route), anything under ``user_files/`` (session
database, backups), or lacks ``_vendor/bottle.py`` (the add-on imports it).
"""

from __future__ import annotations

import sys
import zipfile


def problems(names: list[str]) -> list[str]:
    found = []
    for name in names:
        if name == "meta.json" or name.endswith("/meta.json"):
            found.append(f"contains {name} (user config, may hold secrets)")
        elif name == ".dev-install":
            found.append("contains .dev-install (would enable the dev reload route)")
        elif name.startswith("user_files/") or "/user_files/" in name:
            found.append(f"contains {name} (user data)")
    if "_vendor/bottle.py" not in names:
        found.append("missing _vendor/bottle.py (the add-on imports bottle from _vendor)")
    return found


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    with zipfile.ZipFile(argv[0]) as archive:
        issues = problems(archive.namelist())
    for issue in issues:
        print(f"ERROR: {argv[0]} {issue}", file=sys.stderr)
    return 1 if issues else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
