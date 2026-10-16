#!/usr/bin/env python3
"""Restore settings.json and session.db from a pre-migration backup.

The server (and the add-on) back up the settings file and the session DB to
``<config dir>/backups/pre-openrouter-<timestamp>/`` (migration off the
Gemini/Claude providers) or ``pre-settings-v2-<timestamp>/`` (the languages-list
settings migration) before each one-time migration. This script copies a chosen backup
back over the live files. The files being replaced are first saved to
``<config dir>/backups/pre-restore-<timestamp>/`` so a restore is itself
undoable.

Stop the server (or quit Anki) first; a running server would overwrite the
restored files.

Usage:
    scripts/restore-settings-backup.py --list
    scripts/restore-settings-backup.py                      # restore the newest backup
    scripts/restore-settings-backup.py pre-openrouter-20261011-231500
    scripts/restore-settings-backup.py --config-dir DIR ... # default ~/.config/anki-defs
                                                            # (add-on: <addon>/user_files)

Notes:
- Secrets stored in the system keyring are not part of a backup, and the
  migration never deletes them, so the old Gemini/Claude keys are still there.
- For the add-on, settings.json holds a dump of the add-on config; paste it
  into Anki's Tools > Add-ons > Config editor if you need to roll that back.
- Restoring old settings does not bring the old code back: use git
  (`git checkout pre-overhaul-2026-10`) for that.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import time
from pathlib import Path

FILES = ("settings.json", "session.db")
PREFIXES = ("pre-openrouter-", "pre-settings-v2-")
DEFAULT_CONFIG_DIR = Path.home() / ".config" / "anki-defs"


def _backups(config_dir: Path) -> list[Path]:
    root = config_dir / "backups"
    if not root.is_dir():
        return []
    return sorted(
        (p for p in root.iterdir() if p.is_dir() and p.name.startswith(PREFIXES)),
        key=lambda p: p.stat().st_mtime,
    )


def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("backup", nargs="?", help="backup directory name (default: newest)")
    ap.add_argument("--config-dir", type=Path, default=DEFAULT_CONFIG_DIR)
    ap.add_argument("--list", action="store_true", help="list available backups and exit")
    args = ap.parse_args()

    config_dir: Path = args.config_dir
    available = _backups(config_dir)
    if args.list:
        for p in available:
            print(p.name)
        return 0
    if not available:
        print("No backups found in %s" % (config_dir / "backups"), file=sys.stderr)
        return 1

    if args.backup:
        chosen = config_dir / "backups" / args.backup
        if not chosen.is_dir():
            print("No such backup: %s" % chosen, file=sys.stderr)
            return 1
    else:
        chosen = available[-1]

    safety = config_dir / "backups" / ("pre-restore-" + time.strftime("%Y%m%d-%H%M%S"))
    safety.mkdir(parents=True, mode=0o700, exist_ok=True)
    for name in FILES:
        live = config_dir / name
        if live.exists():
            shutil.copy2(live, safety / name)

    restored = []
    for name in FILES:
        src = chosen / name
        if src.exists():
            shutil.copy2(src, config_dir / name)
            restored.append(name)
    print("Restored %s from %s" % (", ".join(restored) or "nothing", chosen))
    print("Previous files saved to %s" % safety)
    return 0


if __name__ == "__main__":
    sys.exit(main())
