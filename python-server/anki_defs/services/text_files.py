"""Files kept for Texts (PDFs, page photos, audio): ``<data dir>/files/<sha256>.<ext>``.

The data dir is ``config.CONFIG_DIR`` as the session DB sees it (``~/.config/anki-defs`` for
the web server, the add-on's ``user_files`` inside Anki), so both backends share this one
helper. A file is named by its content hash, so equal content is stored once; whether a file
is still referenced is the Text store's question (``texts_store.new_files`` saves under
its lock; ``_release`` removes what no row names).

The media type of an upload is decided here by sniffing its bytes, never by the
client-supplied Content-Type, because the file is served back with that type.
"""

from __future__ import annotations

import hashlib
import os
import re
import stat
import uuid
from pathlib import Path

from . import session

_HASH = re.compile(r"[0-9a-f]{64}")

# Stored media types and their file extensions.
EXTENSIONS = {
    "application/pdf": "pdf",
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "audio/webm": "webm",
    "audio/ogg": "ogg",
    "audio/mp4": "m4a",
    "audio/mpeg": "mp3",
    "audio/wav": "wav",
    "audio/aac": "aac",
}


def files_dir() -> Path:
    return session.CONFIG_DIR / "files"


def file_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sniff_pdf(data: bytes) -> str | None:
    return "application/pdf" if data.startswith(b"%PDF") else None


def sniff_image(data: bytes) -> str | None:
    """``image/jpeg`` / ``image/png`` / ``image/webp`` from the file's first bytes, else None."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def sniff_audio(data: bytes) -> str | None:
    """The audio media type from the file's first bytes, else None."""
    if data.startswith(b"\x1a\x45\xdf\xa3"):
        return "audio/webm"
    if data.startswith(b"OggS"):
        return "audio/ogg"
    if data[4:8] == b"ftyp":
        return "audio/mp4"
    if data.startswith(b"ID3") or (len(data) > 1 and data[0] == 0xFF and data[1] & 0xF6 == 0xF2):
        return "audio/mpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "audio/wav"
    if len(data) > 1 and data[0] == 0xFF and data[1] & 0xF6 == 0xF0:
        return "audio/aac"
    return None


def path_for(digest: str, mime: str) -> Path:
    """The file's path; raises ``ValueError`` for a bad digest or an unknown media type."""
    if not _HASH.fullmatch(digest):
        raise ValueError("not a SHA-256 hex digest")
    ext = EXTENSIONS.get(mime)
    if ext is None:
        raise ValueError(f"unsupported media type: {mime}")
    return files_dir() / f"{digest}.{ext}"


def save(data: bytes, mime: str) -> str:
    """Write the file (owner-only) unless it is already there; returns its digest.
    Raises ``OSError``, or ``ValueError`` for an unknown media type."""
    digest = file_hash(data)
    path = path_for(digest, mime)
    if path.exists():
        return digest
    path.parent.mkdir(parents=True, exist_ok=True, mode=stat.S_IRWXU)
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")  # one per writer
    tmp.write_bytes(data)
    os.chmod(tmp, stat.S_IRUSR | stat.S_IWUSR)
    tmp.replace(path)
    return digest


def read(digest: str, mime: str) -> bytes:
    """The file's bytes. Raises ``OSError`` (missing) or ``ValueError``."""
    return path_for(digest, mime).read_bytes()


def remove(digest: str, mime: str) -> None:
    """Delete the file. Raises ``OSError``; the caller checks it is unreferenced."""
    path_for(digest, mime).unlink(missing_ok=True)
