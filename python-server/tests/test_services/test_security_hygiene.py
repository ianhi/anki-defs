"""Startup permission sweep and log redaction."""

from __future__ import annotations

import logging
import os
import stat
from pathlib import Path

import httpx

from anki_defs.services import log_redaction, secure_files


def mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_sweep_sets_modes_and_warns_about_stale_dir(tmp_path: Path, caplog):
    settings = tmp_path / "settings.json"
    db = tmp_path / "session.db"
    wal = tmp_path / "session.db-wal"
    backups = tmp_path / "backups"
    (backups / "2026-10-01").mkdir(parents=True)
    inner = backups / "2026-10-01" / "settings.json"
    stale = tmp_path / "bangla-anki"
    stale.mkdir()
    for f in (settings, db, wal, inner):
        f.write_text("x")
        os.chmod(f, 0o664)
    os.chmod(backups, 0o755)

    with caplog.at_level(logging.WARNING):
        secure_files.sweep(files=[settings], db_file=db, private_dirs=[backups], stale_dirs=[stale])

    assert [mode(f) for f in (settings, db, wal, inner)] == [0o600] * 4
    assert mode(backups) == 0o700 and mode(backups / "2026-10-01") == 0o700
    assert stale.exists() and "bangla-anki" in caplog.text


def test_redaction_covers_traceback_with_key_in_url():
    url = "https://example.test/v1?key=SECRETKEY123&alt=sse"
    logger = logging.getLogger("redaction-test")
    logger.propagate = False
    lines: list[str] = []

    class Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            lines.append(logging.Formatter().format(record))

    handler = Capture()
    handler.addFilter(log_redaction.RedactSecretsFilter())
    logger.addHandler(handler)
    try:
        raise httpx.ConnectError("failed: " + url, request=httpx.Request("GET", url))
    except httpx.ConnectError:
        logger.exception("model call failed")

    assert "SECRETKEY123" not in lines[0]
    assert "ConnectError" in lines[0] and "key=<redacted>" in lines[0]
