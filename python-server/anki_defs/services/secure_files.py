"""Startup sweep: keep files holding user data private to the owning user.

Pure functions over explicit paths so they are testable in a temp dir; each
backend passes its own paths. Failures are logged, never raised: a file we do
not own (cross-user dev setup) cannot be chmod'ed and must not stop startup.
"""

from __future__ import annotations

import logging
import os
import stat
from pathlib import Path

log = logging.getLogger(__name__)

FILE_MODE = stat.S_IRUSR | stat.S_IWUSR  # 0600
DIR_MODE = stat.S_IRWXU  # 0700


def _tighten(path: Path, mode: int) -> None:
    try:
        if stat.S_IMODE(path.stat().st_mode) != mode:
            os.chmod(path, mode)
            log.info("Set %s to %o", path, mode)
    except FileNotFoundError:
        return
    except OSError as e:
        log.warning("Could not set %s to %o: %s", path, mode, e)


def sweep(
    *,
    files: list[Path],
    db_file: Path | None = None,
    private_dirs: list[Path] | None = None,
    stale_dirs: list[Path] | None = None,
) -> None:
    """chmod 0600 ``files`` (+ SQLite ``-wal``/``-shm`` siblings of ``db_file``),
    0700 on ``private_dirs`` (recursively; files inside get 0600), and warn about
    ``stale_dirs`` that still exist (never deleted)."""
    targets = list(files)
    if db_file is not None:
        targets += [db_file, Path(f"{db_file}-wal"), Path(f"{db_file}-shm")]
    for path in targets:
        _tighten(path, FILE_MODE)
    for root in private_dirs or []:
        if not root.is_dir():
            continue
        _tighten(root, DIR_MODE)
        for sub in root.rglob("*"):
            if sub.is_symlink():
                continue
            _tighten(sub, DIR_MODE if sub.is_dir() else FILE_MODE)
    for stale in stale_dirs or []:
        if stale.exists():
            log.warning(
                "Stale config directory %s still exists and may hold old API keys "
                "or settings; review and delete it yourself.",
                stale,
            )
