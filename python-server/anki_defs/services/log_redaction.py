"""Log redaction shared by both servers.

Scrubs ``?key=``/``api_key=`` query params and bearer tokens from messages AND
from tracebacks (an ``httpx`` error carries the full request URL, including
Gemini-style ``?key=...``, in its exception text).
"""

from __future__ import annotations

import logging
import re
import sys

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


def install_for_namespace(name: str) -> None:
    """Give logger ``name`` (and children) its own filtered stderr handler.

    Used by the add-on, which must not touch Anki's root logger or handlers:
    the namespace stops propagating to the root and logs through a handler we own.
    """
    logger = logging.getLogger(name)
    if any(isinstance(f, RedactSecretsFilter) for h in logger.handlers for f in h.filters):
        return
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(name)s %(levelname)s: %(message)s"))
    handler.addFilter(RedactSecretsFilter())
    logger.addHandler(handler)
    logger.propagate = False
    if logger.level == logging.NOTSET:
        logger.setLevel(logging.INFO)
