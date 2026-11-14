"""PDF files kept for Texts: ``<data dir>/files/<sha256>.pdf``.

The data dir is ``config.CONFIG_DIR`` as the session DB sees it (``~/.config/anki-defs`` for
the web server, the add-on's ``user_files`` inside Anki), so both backends share this one
helper. A file is named by its content hash, so two Texts of the same file share one copy.
"""

from __future__ import annotations

import hashlib
import os
import re
import stat
from pathlib import Path

from . import session

_HASH = re.compile(r"[0-9a-f]{64}")


def files_dir() -> Path:
    return session.CONFIG_DIR / "files"


def file_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def path_for(digest: str) -> Path:
    """The file's path; raises ``ValueError`` for anything but a SHA-256 hex digest."""
    if not _HASH.fullmatch(digest):
        raise ValueError("not a SHA-256 hex digest")
    return files_dir() / f"{digest}.pdf"


def save(digest: str, data: bytes) -> None:
    """Write the file (owner-only) unless it is already there. Raises ``OSError``."""
    path = path_for(digest)
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True, mode=stat.S_IRWXU)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(data)
    os.chmod(tmp, stat.S_IRUSR | stat.S_IWUSR)
    tmp.replace(path)


def remove(digest: str) -> None:
    """Delete the file when no Text names it any more. Raises ``OSError``."""
    if session.pdf_hash_in_use(digest):
        return
    path_for(digest).unlink(missing_ok=True)
