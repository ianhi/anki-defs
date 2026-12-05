"""The prompt templates and language files (``shared/prompts``, ``shared/languages``) as ONE
snapshot.

Every request reads one snapshot from start to end: the web app pins it to the request's thread
(``pinned``), and work handed to another thread takes it along (``bind``). The files are read
once at startup; with ``ANKI_DEFS_DEV`` set, a request that starts after a file changed gets a
fresh snapshot, while requests already running keep theirs. So a prompt or language edit never
reaches a request halfway through.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeVar

from ..config import LANGUAGES_DIR, PROMPTS_DIR

log = logging.getLogger(__name__)

_PROMPT_FILES = {
    "word": "single-word.json",
    "focusedWords": "focused-words.json",
    "relemmatize": "relemmatize.json",
    "englishToTarget": "english-to-target.json",
    "sentence": "sentence.json",
    "distractors": "distractors.json",
    "photoExtract": "photo-extract.json",
    "photoGenerate": "photo-generate.json",
    "pdfScout": "pdf-scout.json",
    "pdfVocabExtract": "pdf-vocab-extract.json",
    "pdfPassageExtract": "pdf-passage-extract.json",
    "photoClozeTranscribe": "photo-cloze-transcribe.json",
    "photoClozeExtract": "photo-cloze-extract.json",
    "translatePassage": "translate-passage.json",
    "lemmatizeBatch": "lemmatize-batch.json",
    "gradedStory": "graded-story.json",
    "readerTranscribe": "reader-transcribe.json",
    "textTitle": "text-title.json",
    "shortenSentence": "shorten-sentence.json",
    "templateMerge": "template-merge.json",
}

Stamp = tuple[tuple[str, int], ...]


@dataclass(frozen=True)
class SharedFiles:
    variables: dict[str, Any]
    prompts: dict[str, Any]
    languages: dict[str, dict[str, Any]]
    """File-backed language definitions, keyed by code."""
    stamp: Stamp


def _read_json(path: Path) -> Any:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _load_languages() -> dict[str, dict[str, Any]]:
    langs: dict[str, dict[str, Any]] = {}
    if not LANGUAGES_DIR.exists():
        return langs
    for path in LANGUAGES_DIR.glob("*.json"):
        try:
            lang = _read_json(path)
            langs[lang["code"]] = lang
        except (json.JSONDecodeError, KeyError, OSError) as e:
            log.warning("Failed to load language file %s: %s", path, e)
    return langs


def _stamp() -> Stamp:
    """Every file's path and modification time: any edit, addition or removal changes it."""
    paths = [*PROMPTS_DIR.glob("*.json"), *LANGUAGES_DIR.glob("*.json")]
    return tuple(sorted((str(p), p.stat().st_mtime_ns) for p in paths))


def _load() -> SharedFiles:
    stamp = _stamp()
    return SharedFiles(
        variables=_read_json(PROMPTS_DIR / "variables.json"),
        prompts={key: _read_json(PROMPTS_DIR / name) for key, name in _PROMPT_FILES.items()},
        languages=_load_languages(),
        stamp=stamp,
    )


_latest = _load()
_reload_lock = threading.Lock()
_pin = threading.local()


def current() -> SharedFiles:
    """The snapshot pinned to this thread, else the latest one."""
    pinned_files: SharedFiles | None = getattr(_pin, "files", None)
    return pinned_files or _latest


def _fresh() -> SharedFiles:
    """The latest snapshot; in dev, reloaded first if a file changed since it was read."""
    global _latest
    if not os.environ.get("ANKI_DEFS_DEV"):
        return _latest
    with _reload_lock:
        try:
            if _stamp() != _latest.stamp:
                _latest = _load()
        except (OSError, json.JSONDecodeError) as e:
            # A file mid-save: keep the last good snapshot; the next request tries again.
            log.warning("Prompt or language files not reloaded: %s", e)
        return _latest


@contextmanager
def pinned(files: SharedFiles | None = None) -> Iterator[SharedFiles]:
    """For the block, this thread reads ``files`` (default: what it already reads if pinned,
    else a fresh snapshot)."""
    held: SharedFiles | None = getattr(_pin, "files", None)
    _pin.files = files or held or _fresh()
    try:
        yield _pin.files
    finally:
        _pin.files = held


R = TypeVar("R")


def bind(fn: Callable[..., R]) -> Callable[..., R]:
    """``fn`` run on any thread with the caller's snapshot (for worker threads and pools)."""
    files = current()

    def run(*args: Any, **kwargs: Any) -> R:
        with pinned(files):
            return fn(*args, **kwargs)

    return run
