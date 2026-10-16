"""Log redaction shared by both servers.

Scrubs ``?key=``/``api_key=`` query params and bearer tokens from messages AND
from tracebacks (an ``httpx`` error carries the full request URL, including
Gemini-style ``?key=...``, in its exception text).
"""

from __future__ import annotations

import logging
import os
import re
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

_OWNED = "_anki_defs_handler"

_PATTERNS = [
    (re.compile(r"(?i)([?&](?:key|api_key|token|access_token)=)[^&\s\"']+"), r"\1<redacted>"),
    (re.compile(r"(?i)(authorization:\s*bearer\s+)\S+"), r"\1<redacted>"),
]


def redact(text: str) -> str:
    for pattern, repl in _PATTERNS:
        text = pattern.sub(repl, text)
    return text


class RedactSecretsFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        redacted = redact(msg)
        if redacted != msg:
            record.msg = redacted
            record.args = ()
        if record.exc_info:
            # Render the traceback now so it can be scrubbed; Formatter reuses
            # exc_text and ignores exc_info once it is set.
            if not record.exc_text:
                record.exc_text = logging.Formatter().formatException(record.exc_info)
            record.exc_info = None
        if record.exc_text:
            record.exc_text = redact(record.exc_text)
        if record.stack_info:
            record.stack_info = redact(record.stack_info)
        return True


def install_on_root_handlers() -> None:
    """Filter everything the root logger's handlers emit (python-server)."""
    for handler in logging.getLogger().handlers:
        handler.addFilter(RedactSecretsFilter())


class _ModeRotatingFileHandler(RotatingFileHandler):
    """RotatingFileHandler that sets ``mode`` on every file it opens, rotated ones included."""

    def __init__(self, filename: Path, file_mode: int) -> None:
        self._file_mode = file_mode
        super().__init__(filename, maxBytes=1_000_000, backupCount=2, encoding="utf-8")

    def _open(self):  # type: ignore[override]
        stream = super()._open()
        os.chmod(self.baseFilename, self._file_mode)
        return stream


def install_for_namespace(
    name: str, log_file: Path | None = None, file_mode: int = 0o600
) -> None:
    """Give logger ``name`` (and children) its own filtered handlers.

    Used by the add-on, which must not touch Anki's root logger or handlers:
    the namespace stops propagating to the root and logs through handlers we
    own. Anki shows anything written to stderr as an error dialog, so with
    ``log_file`` set, INFO and up go to that file and only ERROR reaches stderr.
    The file is owner-only unless ``file_mode`` says otherwise (the dev install
    widens it so the other dev user, who does not run Anki, can read it).

    Safe to call again (the add-on's dev hot reload does): handlers from an
    earlier call are replaced, matched by a marker attribute rather than by
    class, since a reload creates new classes.
    """
    logger = logging.getLogger(name)
    for old in [h for h in logger.handlers if getattr(h, _OWNED, False)]:
        logger.removeHandler(old)
        old.close()

    formatter = logging.Formatter("%(asctime)s %(name)s %(levelname)s: %(message)s")
    stream = logging.StreamHandler(sys.stderr)
    stream.setLevel(logging.ERROR if log_file else logging.NOTSET)
    handlers: list[logging.Handler] = [stream]
    if log_file is not None:
        handlers.append(_ModeRotatingFileHandler(log_file, file_mode))
    for handler in handlers:
        handler.setFormatter(formatter)
        handler.addFilter(RedactSecretsFilter())
        setattr(handler, _OWNED, True)
        logger.addHandler(handler)
    logger.propagate = False
    if logger.level == logging.NOTSET:
        logger.setLevel(logging.INFO)
