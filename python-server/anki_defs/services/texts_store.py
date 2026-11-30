"""The Reader's Text store: Texts, their pages, word marks and recordings (``session.db``).

A Text is the one saved thing behind pasted text, photos, PDFs and stories (``kind``:
``notes`` / ``pdf`` / ``story``; what each kind allows is ``shared/data/text-kinds.json``).

- ``texts``: common columns plus ``meta`` JSON for one kind's fields (``story`` and
  ``titleTranslation`` for a story, ``pdf`` for a PDF). ``titleAuto`` = the title follows
  the first page with content until the user names the Text.
- ``text_pages``: one row per page with a stable ``id``. ``ord`` is a fractional sort key, so
  moving or inserting a page writes one row. ``content`` is NULL until read; ``revision``
  goes up whenever the content changes. A photo page keeps its image (``imageHash``).
- ``text_marks``: per Text, the words looked up (``lookedUp``) or added to Anki (``added``).
  A mark only upgrades.
- ``text_recordings`` + ``text_recording_segments``: audio clips. A clip names the pages it
  covers explicitly (never "the whole Text"), each with the page's revision when recorded and
  an optional start offset; deleting a page drops its segments, never the audio.

Files (PDF, page images, audio) live in :mod:`text_files`, content-addressed; a file is
removed when the last row naming it is gone (:func:`_release`).
"""

from __future__ import annotations

import json
import logging
import sqlite3
import uuid
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from typing import Any

from ..config import DATA_DIR
from . import session, settings_migration, text_files
from .http_errors import ClientError

log = logging.getLogger(__name__)

with open(DATA_DIR / "text-kinds.json", encoding="utf-8") as _f:
    KIND_RULES: dict[str, dict[str, bool]] = json.load(_f)

MARK_STATES = ("lookedUp", "added")

# An auto-title is a short heading (first line up to this long) or the first few words.
AUTO_TITLE_CHARS = 24
AUTO_TITLE_WORDS = 3
UNTITLED = "Untitled"
# A PDF Text's title when nothing better exists (migrated without its file name).
DEFAULT_PDF_TITLE = "PDF"
MIGRATION_BACKUP_NAME = "pre-texts"
V2_BACKUP_NAME = "pre-texts-v2"

# Below this gap between neighbors, a text's pages are renumbered 0..n-1 before inserting.
_MIN_ORD_GAP = 1e-6


class UnknownPage(ClientError):
    """A page id that is not a page of the Text: a 400 for the request that named it."""

    def __init__(self, page_id: str) -> None:
        super().__init__(400, f"not a page of this text: {page_id}")


class _Unset:
    """Marks an argument that was not passed (distinct from None)."""


UNSET: Any = _Unset()

_DDL = """
    CREATE TABLE IF NOT EXISTS texts (
        id TEXT PRIMARY KEY,
        language TEXT NOT NULL,
        title TEXT NOT NULL,
        titleAuto INTEGER NOT NULL DEFAULT 0,
        kind TEXT NOT NULL,
        meta TEXT NOT NULL DEFAULT '{}',
        lastPageId TEXT,
        createdAt INTEGER NOT NULL,
        updatedAt INTEGER NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_texts_updated ON texts(updatedAt);

    CREATE TABLE IF NOT EXISTS text_pages (
        id TEXT PRIMARY KEY,
        textId TEXT NOT NULL REFERENCES texts(id) ON DELETE CASCADE,
        ord REAL NOT NULL,
        content TEXT,
        origin TEXT NOT NULL,
        revision INTEGER NOT NULL DEFAULT 1,
        imageHash TEXT,
        imageMime TEXT,
        titleHint TEXT,
        translation TEXT,
        createdAt INTEGER NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_text_pages_text ON text_pages(textId, ord);
    CREATE INDEX IF NOT EXISTS idx_text_pages_image ON text_pages(imageHash);

    CREATE TABLE IF NOT EXISTS text_marks (
        textId TEXT NOT NULL REFERENCES texts(id) ON DELETE CASCADE,
        surface TEXT NOT NULL,
        state TEXT NOT NULL,
        updatedAt INTEGER NOT NULL,
        PRIMARY KEY (textId, surface)
    );

    CREATE TABLE IF NOT EXISTS text_recordings (
        id TEXT PRIMARY KEY,
        textId TEXT NOT NULL REFERENCES texts(id) ON DELETE CASCADE,
        kind TEXT NOT NULL,
        label TEXT NOT NULL,
        mime TEXT NOT NULL,
        durationMs INTEGER NOT NULL,
        fileHash TEXT NOT NULL,
        createdAt INTEGER NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_text_recordings_text ON text_recordings(textId);
    CREATE INDEX IF NOT EXISTS idx_text_recordings_file ON text_recordings(fileHash);

    CREATE TABLE IF NOT EXISTS text_recording_segments (
        recordingId TEXT NOT NULL REFERENCES text_recordings(id) ON DELETE CASCADE,
        pageId TEXT NOT NULL REFERENCES text_pages(id) ON DELETE CASCADE,
        ord INTEGER NOT NULL,
        pageRevision INTEGER NOT NULL,
        startMs INTEGER,
        PRIMARY KEY (recordingId, pageId)
    );
    CREATE INDEX IF NOT EXISTS idx_text_segments_page ON text_recording_segments(pageId);
"""


# --- Setup and migrations -------------------------------------------------------------


def init(db: sqlite3.Connection) -> None:
    """Create the tables, after converting older layouts (each backed up first)."""
    _migrate_v1_texts(db)
    db.executescript(_DDL)
    _add_columns(db)
    _migrate_stories_and_pdf_pages(db)


def _add_columns(db: sqlite3.Connection) -> None:
    """Columns added after a table first shipped (no data changes, so no backup)."""
    cols = {r[1] for r in db.execute("PRAGMA table_info(text_pages)").fetchall()}
    if "translation" not in cols:
        db.execute("ALTER TABLE text_pages ADD COLUMN translation TEXT")
        db.commit()
    if "titleHint" not in cols:
        db.execute("ALTER TABLE text_pages ADD COLUMN titleHint TEXT")
        # Auto-titles made by the older, longer rule get the short one (a named Text keeps
        # its name).
        for row in db.execute("SELECT id FROM texts WHERE titleAuto = 1").fetchall():
            _refresh_auto_title(db, row["id"])
        db.commit()


def _tables(db: sqlite3.Connection) -> set[str]:
    return {
        r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    }


def _backup(db: sqlite3.Connection, name: str) -> bool:
    try:
        dest = settings_migration.new_backup_dir(
            session.CONFIG_DIR / settings_migration.BACKUP_DIRNAME, name
        )
        settings_migration.copy_db(db, dest / settings_migration.DB_BACKUP_NAME)
    except (OSError, sqlite3.Error):
        log.error(
            "Texts migration skipped: could not back up the session DB "
            "(nothing was changed; will retry next start)",
            exc_info=True,
        )
        return False
    log.info("Backed up the session DB to %s before migrating texts", dest)
    return True


@contextmanager
def _transaction(db: sqlite3.Connection) -> Iterator[None]:
    """One explicit transaction, DDL included (sqlite3 would autocommit DDL otherwise)."""
    db.commit()
    db.execute("BEGIN")
    try:
        yield
    except BaseException:
        db.execute("ROLLBACK")
        raise
    db.execute("COMMIT")


def _migrate_v1_texts(db: sqlite3.Connection) -> None:
    """Convert v1 Texts (``source`` + ``pageCount``, pages keyed by index) to this layout.

    ``paste``/``photo`` become ``notes``; every page gets an id, its index as ``ord`` and its
    Text's source as ``origin``; ``position`` becomes ``lastPageId``; a title equal to the
    auto-title of the first page keeps following it.
    """
    if "texts" not in _tables(db):
        return
    cols = {r[1] for r in db.execute("PRAGMA table_info(texts)").fetchall()}
    if "source" not in cols:
        return
    if not _backup(db, V2_BACKUP_NAME):
        return
    old_texts = db.execute("SELECT * FROM texts").fetchall()
    old_pages = db.execute("SELECT * FROM text_pages ORDER BY textId, idx").fetchall()
    pages_by_text: dict[str, list[sqlite3.Row]] = {}
    for p in old_pages:
        pages_by_text.setdefault(p["textId"], []).append(p)
    with _transaction(db):
        db.execute("DROP TABLE text_pages")
        db.execute("DROP INDEX IF EXISTS idx_texts_updated")
        db.execute("ALTER TABLE texts RENAME TO texts_v1")
        for stmt in _DDL.split(";"):
            if stmt.strip():
                db.execute(stmt)
        for t in old_texts:
            source = t["source"]
            pages = [(p["idx"], p["content"]) for p in pages_by_text.get(t["id"], [])]
            ids = {idx: uuid.uuid4().hex for idx, _ in pages}
            first = next((c for _, c in pages if c), None)
            title_auto = (
                source in ("paste", "photo")
                and first is not None
                and (t["title"] == _v1_auto_title(first))
            )
            db.execute(
                """INSERT INTO texts (id, language, title, titleAuto, kind, meta, lastPageId,
                   createdAt, updatedAt) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    t["id"],
                    t["language"],
                    t["title"],
                    int(title_auto),
                    source if source in ("pdf", "story") else "notes",
                    t["meta"],
                    ids.get(t["position"]),
                    t["createdAt"],
                    t["updatedAt"],
                ),
            )
            db.executemany(
                """INSERT INTO text_pages (id, textId, ord, content, origin, createdAt)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                [(ids[idx], t["id"], float(idx), c, source, t["createdAt"]) for idx, c in pages],
            )
        db.execute("DROP TABLE texts_v1")


def _migrate_stories_and_pdf_pages(db: sqlite3.Connection) -> None:
    """Convert the old ``stories`` / ``pdf_pages`` tables into Texts, then drop them.

    Runs on every open and does nothing once the old tables are gone. A copy of the DB is
    taken first (``<config dir>/backups/pre-texts-<timestamp>/session.db``); if that fails
    nothing is changed and the migration retries on the next start. Each story becomes a
    story Text (same id, its deck replaced by the deck's language code); the saved pages of
    one PDF hash become one PDF Text titled "PDF" with no file, which opening the same file
    later adopts (:func:`adopt_pdf_text`).
    """
    old = _tables(db) & {"stories", "pdf_pages"}
    if not old or not _backup(db, MIGRATION_BACKUP_NAME):
        return
    with _transaction(db):
        if "stories" in old:
            _convert_stories(db)
            db.execute("DROP TABLE stories")
        if "pdf_pages" in old:
            _convert_pdf_pages(db)
            db.execute("DROP TABLE pdf_pages")


def _convert_stories(db: sqlite3.Connection) -> None:
    from . import language_resolver  # lazy: the resolver reads settings

    cols = {r[1] for r in db.execute("PRAGMA table_info(stories)").fetchall()}
    for row in db.execute("SELECT * FROM stories ORDER BY createdAt").fetchall():
        story: dict[str, Any] = {
            "lengthWords": row["lengthWords"],
            "targetKnownPct": row["targetKnownPct"],
            # Stories saved before levels existed were written for A2.
            "level": row["level"] if "level" in cols else "A2",
            "newWords": json.loads(row["newWords"]),
        }
        if row["topic"]:
            story["topic"] = row["topic"]
        target_words = json.loads(row["targetWords"]) if "targetWords" in cols else []
        if target_words:
            story["targetWords"] = target_words
        text: dict[str, Any] = {
            "id": row["id"],
            "language": str(language_resolver.get_language_for_deck(row["deck"]).get("code", "")),
            "title": row["title"],
            "kind": "story",
            "story": story,
            "createdAt": row["createdAt"],
            "updatedAt": row["createdAt"],
        }
        if row["titleTranslation"]:
            text["titleTranslation"] = row["titleTranslation"]
        if db.execute("SELECT 1 FROM texts WHERE id = ?", (row["id"],)).fetchone() is None:
            _insert_text(db, text, [new_page("\n\n".join(json.loads(row["paragraphs"])), "story")])


def _convert_pdf_pages(db: sqlite3.Connection) -> None:
    by_hash: dict[str, list[sqlite3.Row]] = {}
    for row in db.execute("SELECT * FROM pdf_pages ORDER BY createdAt").fetchall():
        by_hash.setdefault(row["pdfHash"], []).append(row)
    for file_hash, rows in by_hash.items():
        contents: list[str | None] = [None] * max(r["page"] for r in rows)
        for r in rows:  # oldest first, so the latest transcription of a page wins
            contents[r["page"] - 1] = r["text"]
        text = {
            "id": uuid.uuid4().hex,
            "language": max(rows, key=lambda r: r["createdAt"])["language"],
            "title": DEFAULT_PDF_TITLE,
            "kind": "pdf",
            "pdf": {"fileName": "", "fileHash": file_hash, "textLayer": False, "hasFile": False},
            "createdAt": min(r["createdAt"] for r in rows),
            "updatedAt": max(r["createdAt"] for r in rows),
        }
        _insert_text(db, text, [new_page(c, "pdf") for c in contents])


# --- Shapes ---------------------------------------------------------------------------


def _v1_auto_title(content: str) -> str:
    """The v1 rule (first line cut at 40 characters), only to recognize v1 auto-titles."""
    first = next((ln.strip() for ln in content.splitlines() if ln.strip()), "")
    if len(first) > 40:
        return first[:40].rstrip() + "…"
    return first or UNTITLED


def auto_title(content: str) -> str:
    """A short title from the content: its first line when that is short (a heading), else
    its first few words."""
    first = next((ln.strip() for ln in content.splitlines() if ln.strip()), "")
    if not first:
        return UNTITLED
    if len(first) <= AUTO_TITLE_CHARS:
        return first
    words = first.split()
    title = ""
    for word in words[:AUTO_TITLE_WORDS]:
        if title and len(title) + 1 + len(word) > AUTO_TITLE_CHARS:
            break
        title = f"{title} {word}".strip()
    return title[:AUTO_TITLE_CHARS].rstrip(" ,;:।") + "…"


def new_page(
    content: str | None,
    origin: str,
    image: tuple[str, str] | None = None,
) -> dict[str, Any]:
    """A page to insert: ``image`` is ``(hash, mime)`` of a file already saved."""
    return {
        "content": content,
        "origin": origin,
        "imageHash": image[0] if image else None,
        "imageMime": image[1] if image else None,
    }


def _page_out(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "content": row["content"],
        "origin": row["origin"],
        "revision": row["revision"],
        "hasImage": row["imageHash"] is not None,
        "translation": _translation_of(row),
    }


def _translation_of(row: sqlite3.Row) -> dict[str, Any] | None:
    """The page's saved English, only while it matches the page's current revision (an edit
    or a retake retires it)."""
    if not row["translation"]:
        return None
    saved = json.loads(row["translation"])
    if saved.get("revision") != row["revision"]:
        return None
    return {"sentences": saved["sentences"], "translations": saved["translations"]}


_META_KEYS = ("titleTranslation", "story", "pdf")


def _text_head(row: sqlite3.Row) -> dict[str, Any]:
    text: dict[str, Any] = {
        "id": row["id"],
        "language": row["language"],
        "title": row["title"],
        "kind": row["kind"],
        "lastPageId": row["lastPageId"],
        "createdAt": row["createdAt"],
        "updatedAt": row["updatedAt"],
    }
    text.update(json.loads(row["meta"]))
    return text


def _recordings(
    db: sqlite3.Connection, text_id: str, recording_id: str | None = None
) -> list[dict[str, Any]]:
    """A Text's recordings (or the one ``recording_id``) with their segments: two queries."""
    one = " AND r.id = ?" if recording_id else ""
    args = (text_id, recording_id) if recording_id else (text_id,)
    recs = db.execute(
        f"SELECT * FROM text_recordings r WHERE r.textId = ?{one} ORDER BY createdAt, rowid",
        args,
    ).fetchall()
    segments: dict[str, list[dict[str, Any]]] = {r["id"]: [] for r in recs}
    for seg in db.execute(
        f"""SELECT s.recordingId, s.pageId, s.pageRevision, s.startMs
            FROM text_recording_segments s JOIN text_recordings r ON r.id = s.recordingId
            WHERE r.textId = ?{one} ORDER BY s.recordingId, s.ord""",
        args,
    ).fetchall():
        segments[seg["recordingId"]].append(
            {
                "pageId": seg["pageId"],
                "pageRevision": seg["pageRevision"],
                "startMs": seg["startMs"],
            }
        )
    return [
        {
            "id": r["id"],
            "kind": r["kind"],
            "label": r["label"],
            "mime": r["mime"],
            "durationMs": r["durationMs"],
            "segments": segments[r["id"]],
            "createdAt": r["createdAt"],
        }
        for r in recs
    ]


def _exists(db: sqlite3.Connection, text_id: str) -> bool:
    return db.execute("SELECT 1 FROM texts WHERE id = ?", (text_id,)).fetchone() is not None


def _pages_out(
    db: sqlite3.Connection, text_id: str, ids: Sequence[str] | None = None
) -> list[dict[str, Any]]:
    """A Text's pages in order, or only ``ids`` (still in order): one query."""
    rows = db.execute(
        "SELECT * FROM text_pages WHERE textId = ? ORDER BY ord", (text_id,)
    ).fetchall()
    wanted = None if ids is None else set(ids)
    return [_page_out(r) for r in rows if wanted is None or r["id"] in wanted]


# --- Writes (callers hold no lock; each write takes session.DB_LOCK) -------------------


def _insert_text(db: sqlite3.Connection, text: dict[str, Any], pages: list[dict[str, Any]]) -> None:
    meta = {k: text[k] for k in _META_KEYS if k in text}
    db.execute(
        """INSERT INTO texts (id, language, title, titleAuto, kind, meta, lastPageId,
           createdAt, updatedAt) VALUES (?, ?, ?, ?, ?, ?, NULL, ?, ?)""",
        (
            text["id"],
            text["language"],
            text["title"],
            int(bool(text.get("titleAuto"))),
            text["kind"],
            json.dumps(meta, ensure_ascii=False),
            text["createdAt"],
            text["updatedAt"],
        ),
    )
    _insert_pages(db, text["id"], pages, [float(i) for i in range(len(pages))], text["createdAt"])
    if text.get("titleAuto"):
        _refresh_auto_title(db, text["id"])


def _insert_pages(
    db: sqlite3.Connection,
    text_id: str,
    pages: Sequence[dict[str, Any]],
    ords: Sequence[float],
    now: int,
) -> list[str]:
    ids = [uuid.uuid4().hex for _ in pages]
    db.executemany(
        """INSERT INTO text_pages (id, textId, ord, content, origin, imageHash, imageMime,
           createdAt) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        [
            (pid, text_id, o, p["content"], p["origin"], p["imageHash"], p["imageMime"], now)
            for pid, p, o in zip(ids, pages, ords)
        ],
    )
    return ids


def create_text(text: dict[str, Any], pages: list[dict[str, Any]]) -> dict[str, Any]:
    """Insert a Text (``id`` and timestamps are filled in) and its pages; returns it."""
    now = session.now_ms()
    row = {"id": uuid.uuid4().hex, "createdAt": now, "updatedAt": now, **text}
    with session.DB_LOCK:
        db = session.connection()
        with db:
            _insert_text(db, row, pages)
    saved = get_text(row["id"])
    if saved is None:
        raise sqlite3.Error("text vanished after insert")
    return saved


def _touch(db: sqlite3.Connection, text_id: str) -> None:
    db.execute("UPDATE texts SET updatedAt = ? WHERE id = ?", (session.now_ms(), text_id))


def _refresh_auto_title(db: sqlite3.Connection, text_id: str) -> None:
    # The first page with content names the Text: its suggested title (from reading the
    # photo) when it has one, else a short title from its text.
    row = db.execute(
        """SELECT content, titleHint FROM text_pages WHERE textId = ? AND content IS NOT NULL
           ORDER BY ord LIMIT 1""",
        (text_id,),
    ).fetchone()
    title = (row["titleHint"] or auto_title(row["content"])) if row else UNTITLED
    db.execute("UPDATE texts SET title = ? WHERE id = ? AND titleAuto = 1", (title, text_id))


def _ords(
    db: sqlite3.Connection, text_id: str, exclude: str | None = None
) -> list[tuple[str, float]]:
    rows = db.execute(
        "SELECT id, ord FROM text_pages WHERE textId = ? ORDER BY ord", (text_id,)
    ).fetchall()
    return [(r["id"], r["ord"]) for r in rows if r["id"] != exclude]


def _slots(
    db: sqlite3.Connection, text_id: str, after: Any, count: int, exclude: str | None = None
) -> list[float]:
    """Sort keys for ``count`` pages placed after page ``after`` (None = first, UNSET = last).
    Raises ``UnknownPage`` when ``after`` is not a page of the Text."""
    order = _ords(db, text_id, exclude)
    if after is UNSET:
        start = order[-1][1] if order else -1.0
        return [start + i + 1 for i in range(count)]
    if after is None:
        i = -1
    else:
        ids = [pid for pid, _ in order]
        if after not in ids:
            raise UnknownPage(after)
        i = ids.index(after)
    lo = order[i][1] if i >= 0 else None
    hi = order[i + 1][1] if i + 1 < len(order) else None
    if lo is None and hi is None:
        return [float(n) for n in range(count)]
    if hi is None:
        return [lo + n + 1 for n in range(count)]  # type: ignore[operator]
    if lo is None:
        return [hi - count + n for n in range(count)]
    step = (hi - lo) / (count + 1)
    if step < _MIN_ORD_GAP:
        db.executemany(
            "UPDATE text_pages SET ord = ? WHERE id = ?",
            [(float(n), pid) for n, (pid, _) in enumerate(order)],
        )
        return _slots(db, text_id, after, count, exclude)
    return [lo + step * (n + 1) for n in range(count)]


def add_pages(
    text_id: str, pages: list[dict[str, Any]], after: Any = UNSET
) -> list[dict[str, Any]]:
    """Insert pages after page ``after`` (None = first, UNSET = last); returns them.
    Raises ``UnknownPage`` for an unknown ``after`` or Text."""
    with session.DB_LOCK:
        db = session.connection()
        with db:
            if not _exists(db, text_id):
                raise UnknownPage(text_id)
            ids = _insert_pages(
                db, text_id, pages, _slots(db, text_id, after, len(pages)), session.now_ms()
            )
            _refresh_auto_title(db, text_id)
            _touch(db, text_id)
    return _pages_out(session.connection(), text_id, ids)


def _page_row(db: sqlite3.Connection, text_id: str, page_id: str) -> sqlite3.Row | None:
    return db.execute(
        "SELECT * FROM text_pages WHERE id = ? AND textId = ?", (page_id, text_id)
    ).fetchone()


def get_page(text_id: str, page_id: str) -> dict[str, Any] | None:
    row = _page_row(session.connection(), text_id, page_id)
    return _page_out(row) if row else None


def page_image(text_id: str, page_id: str) -> tuple[str, str] | None:
    """``(hash, mime)`` of a page's image, or None."""
    row = _page_row(session.connection(), text_id, page_id)
    if row is None or row["imageHash"] is None:
        return None
    return row["imageHash"], row["imageMime"]


def update_page(
    text_id: str, page_id: str, *, content: Any = UNSET, after: Any = UNSET
) -> dict[str, Any] | None:
    """Edit a page's content and/or move it after page ``after`` (None = first). Returns the
    page, None when missing; ``UnknownPage`` for an unknown ``after``."""
    with session.DB_LOCK:
        db = session.connection()
        with db:
            row = _page_row(db, text_id, page_id)
            if row is None:
                return None
            if after is not UNSET:
                if after == page_id:
                    raise UnknownPage(after)
                (slot,) = _slots(db, text_id, after, 1, exclude=page_id)
                db.execute("UPDATE text_pages SET ord = ? WHERE id = ?", (slot, page_id))
            if content is not UNSET and content != row["content"]:
                db.execute(
                    "UPDATE text_pages SET content = ?, revision = revision + 1 WHERE id = ?",
                    (content, page_id),
                )
            _refresh_auto_title(db, text_id)
            _touch(db, text_id)
    return get_page(text_id, page_id)


def save_read_content(
    text_id: str, page_id: str, image_hash: str, content: str, title_hint: str | None = None
) -> bool:
    """Store a page's content (and the title the reader suggested) from the read job, only
    while the page is still unread and still has the photo that was read (``image_hash``;
    a retake during the read keeps the new photo unread)."""
    with session.DB_LOCK:
        db = session.connection()
        with db:
            cur = db.execute(
                """UPDATE text_pages SET content = ?, titleHint = ?, revision = revision + 1
                   WHERE id = ? AND textId = ? AND content IS NULL AND imageHash = ?""",
                (content, title_hint, page_id, text_id, image_hash),
            )
            if cur.rowcount:
                _refresh_auto_title(db, text_id)
                _touch(db, text_id)
    return cur.rowcount > 0


def set_page_image(
    text_id: str, page_id: str, image: tuple[str, str], *, clear_content: bool
) -> dict[str, Any] | None:
    """Attach a saved image to a page; ``clear_content`` makes it unread again (a retake)."""
    with session.DB_LOCK:
        db = session.connection()
        with db:
            row = _page_row(db, text_id, page_id)
            if row is None:
                return None
            old = (row["imageHash"], row["imageMime"])
            db.execute(
                "UPDATE text_pages SET imageHash = ?, imageMime = ? WHERE id = ?",
                (image[0], image[1], page_id),
            )
            if clear_content and row["content"] is not None:
                db.execute(
                    """UPDATE text_pages SET content = NULL, titleHint = NULL,
                       revision = revision + 1 WHERE id = ?""",
                    (page_id,),
                )
                _refresh_auto_title(db, text_id)
            _touch(db, text_id)
    if old[0] and old != image:
        _release([old])
    return get_page(text_id, page_id)


def save_translation(
    text_id: str, page_id: str, revision: int, sentences: list[str], translations: list[str]
) -> dict[str, Any] | None:
    """Keep a page's English (made by a paid translate call) for page ``revision``, the one
    translated: ``ClientError`` (409) when the page has changed since."""
    with session.DB_LOCK:
        db = session.connection()
        with db:
            row = _page_row(db, text_id, page_id)
            if row is None:
                return None
            if row["revision"] != revision:
                raise ClientError(409, "The page changed while it was translated")
            saved = {
                "revision": revision,
                "sentences": sentences,
                "translations": translations,
            }
            db.execute(
                "UPDATE text_pages SET translation = ? WHERE id = ?",
                (json.dumps(saved, ensure_ascii=False), page_id),
            )
    return get_page(text_id, page_id)


def delete_page(text_id: str, page_id: str) -> bool:
    """Delete a page (its recording segments go with it; the recordings stay). A Text keeps
    at least one page: ``ClientError`` (400) for its last."""
    with session.DB_LOCK:
        db = session.connection()
        with db:
            row = _page_row(db, text_id, page_id)
            if row is None:
                return False
            if _page_count(db, text_id) <= 1:
                raise ClientError(400, "A text keeps at least one page; delete the text instead")
            db.execute("DELETE FROM text_pages WHERE id = ?", (page_id,))
            db.execute(
                "UPDATE texts SET lastPageId = NULL WHERE id = ? AND lastPageId = ?",
                (text_id, page_id),
            )
            _refresh_auto_title(db, text_id)
            _touch(db, text_id)
    if row["imageHash"]:
        _release([(row["imageHash"], row["imageMime"])])
    return True


def update_text(
    text_id: str, *, title: str | None = None, last_page_id: Any = UNSET
) -> dict[str, Any] | None:
    """Name the Text (it stops following its first page) and/or remember the page shown.
    Returns the Text's head (no pages), None when missing; ``UnknownPage`` for a foreign page."""
    with session.DB_LOCK:
        db = session.connection()
        with db:
            if not _exists(db, text_id):
                return None
            if title is not None:
                db.execute(
                    "UPDATE texts SET title = ?, titleAuto = 0 WHERE id = ?", (title, text_id)
                )
            if last_page_id is not UNSET:
                if last_page_id is not None and _page_row(db, text_id, last_page_id) is None:
                    raise UnknownPage(last_page_id)
                db.execute("UPDATE texts SET lastPageId = ? WHERE id = ?", (last_page_id, text_id))
            _touch(db, text_id)
    return get_head(text_id)


def delete_text(text_id: str) -> bool:
    """Delete a Text with its pages, marks and recordings, and every file only it named."""
    with session.DB_LOCK:
        db = session.connection()
        row = db.execute("SELECT * FROM texts WHERE id = ?", (text_id,)).fetchone()
        if row is None:
            return False
        files = [
            (r["imageHash"], r["imageMime"])
            for r in db.execute(
                """SELECT imageHash, imageMime FROM text_pages
                   WHERE textId = ? AND imageHash IS NOT NULL""",
                (text_id,),
            ).fetchall()
        ]
        files += [
            (r["fileHash"], r["mime"])
            for r in db.execute(
                "SELECT fileHash, mime FROM text_recordings WHERE textId = ?", (text_id,)
            ).fetchall()
        ]
        pdf = json.loads(row["meta"]).get("pdf")
        if pdf and pdf.get("hasFile"):
            files.append((pdf["fileHash"], "application/pdf"))
        with db:
            db.execute("DELETE FROM texts WHERE id = ?", (text_id,))
    _release(files)
    return True


def put_mark(text_id: str, surface: str, state: str) -> dict[str, Any] | None:
    """Mark a word in a Text; a mark only upgrades (``lookedUp`` → ``added``). Returns the
    mark as stored, None when the Text is missing."""
    with session.DB_LOCK:
        db = session.connection()
        with db:
            if not _exists(db, text_id):
                return None
            row = db.execute(
                "SELECT state FROM text_marks WHERE textId = ? AND surface = ?",
                (text_id, surface),
            ).fetchone()
            if row is None or MARK_STATES.index(state) > MARK_STATES.index(row["state"]):
                db.execute(
                    "INSERT OR REPLACE INTO text_marks VALUES (?, ?, ?, ?)",
                    (text_id, surface, state, session.now_ms()),
                )
                return {"surface": surface, "state": state}
    return {"surface": surface, "state": row["state"]}


# --- Recordings -----------------------------------------------------------------------


def _write_segments(
    db: sqlite3.Connection, text_id: str, recording_id: str, segments: list[dict[str, Any]]
) -> None:
    """Replace a recording's segments. A segment that already existed keeps its
    ``pageRevision``; a new one takes the page's current revision. ``UnknownPage`` for a page
    not in the Text."""
    kept = {
        r["pageId"]: r["pageRevision"]
        for r in db.execute(
            "SELECT pageId, pageRevision FROM text_recording_segments WHERE recordingId = ?",
            (recording_id,),
        ).fetchall()
    }
    current = {
        r["id"]: r["revision"]
        for r in db.execute(
            "SELECT id, revision FROM text_pages WHERE textId = ?", (text_id,)
        ).fetchall()
    }
    rows = []
    for n, seg in enumerate(segments):
        if seg["pageId"] not in current:
            raise UnknownPage(seg["pageId"])
        revision = kept.get(seg["pageId"], current[seg["pageId"]])
        rows.append((recording_id, seg["pageId"], n, revision, seg.get("startMs")))
    db.execute("DELETE FROM text_recording_segments WHERE recordingId = ?", (recording_id,))
    db.executemany("INSERT INTO text_recording_segments VALUES (?, ?, ?, ?, ?)", rows)


def add_recording(
    text_id: str,
    *,
    kind: str,
    label: str,
    file: tuple[str, str],
    duration_ms: int,
    segments: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Save a recording of a file already stored; None when the Text is missing,
    ``UnknownPage`` for a page not in the Text."""
    rec_id = uuid.uuid4().hex
    with session.DB_LOCK:
        db = session.connection()
        with db:
            if not _exists(db, text_id):
                return None
            db.execute(
                "INSERT INTO text_recordings VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (rec_id, text_id, kind, label, file[1], duration_ms, file[0], session.now_ms()),
            )
            _write_segments(db, text_id, rec_id, segments)
            _touch(db, text_id)
    return get_recording(text_id, rec_id)


def get_recording(text_id: str, recording_id: str) -> dict[str, Any] | None:
    recs = _recordings(session.connection(), text_id, recording_id)
    return recs[0] if recs else None


def recording_file(text_id: str, recording_id: str) -> tuple[str, str] | None:
    row = (
        session.connection()
        .execute(
            "SELECT fileHash, mime FROM text_recordings WHERE id = ? AND textId = ?",
            (recording_id, text_id),
        )
        .fetchone()
    )
    return (row["fileHash"], row["mime"]) if row else None


def update_recording(
    text_id: str,
    recording_id: str,
    *,
    label: str | None = None,
    segments: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    with session.DB_LOCK:
        db = session.connection()
        with db:
            if recording_file(text_id, recording_id) is None:
                return None
            if label is not None:
                db.execute(
                    "UPDATE text_recordings SET label = ? WHERE id = ?", (label, recording_id)
                )
            if segments is not None:
                _write_segments(db, text_id, recording_id, segments)
            _touch(db, text_id)
    return get_recording(text_id, recording_id)


def delete_recording(text_id: str, recording_id: str) -> bool:
    file = recording_file(text_id, recording_id)
    if file is None:
        return False
    with session.DB_LOCK:
        db = session.connection()
        with db:
            db.execute("DELETE FROM text_recordings WHERE id = ?", (recording_id,))
            _touch(db, text_id)
    _release([file])
    return True


# --- Reads ----------------------------------------------------------------------------


def list_texts() -> list[dict[str, Any]]:
    """Library rows, most recently updated first: the head without ``lastPageId`` or kind
    meta, plus ``pageCount``, ``readPages``, ``recordingCount`` and a story's ``level``."""
    db = session.connection()
    rows = db.execute(
        """SELECT t.*,
             (SELECT COUNT(*) FROM text_pages p WHERE p.textId = t.id) AS pageCount,
             (SELECT COUNT(content) FROM text_pages p WHERE p.textId = t.id) AS readPages,
             (SELECT COUNT(*) FROM text_recordings r WHERE r.textId = t.id) AS recordingCount
           FROM texts t ORDER BY t.updatedAt DESC, t.rowid DESC"""
    ).fetchall()
    out: list[dict[str, Any]] = []
    for row in rows:
        head = _text_head(row)
        summary = {
            k: head[k] for k in ("id", "language", "title", "kind", "createdAt", "updatedAt")
        }
        summary.update(
            pageCount=row["pageCount"],
            readPages=row["readPages"],
            recordingCount=row["recordingCount"],
        )
        if "story" in head:
            summary["level"] = head["story"]["level"]
        out.append(summary)
    return out


def get_head(text_id: str) -> dict[str, Any] | None:
    """A Text without its pages, marks and recordings (for checks), or None."""
    row = session.connection().execute("SELECT * FROM texts WHERE id = ?", (text_id,)).fetchone()
    return _text_head(row) if row else None


def _page_count(db: sqlite3.Connection, text_id: str) -> int:
    row = db.execute("SELECT COUNT(*) AS n FROM text_pages WHERE textId = ?", (text_id,)).fetchone()
    return int(row["n"])


def page_count(text_id: str) -> int:
    return _page_count(session.connection(), text_id)


def get_text(text_id: str) -> dict[str, Any] | None:
    """One Text with its pages (in order), marks and recordings, or None."""
    db = session.connection()
    row = db.execute("SELECT * FROM texts WHERE id = ?", (text_id,)).fetchone()
    if row is None:
        return None
    text = _text_head(row)
    text["pages"] = _pages_out(db, text_id)
    text["marks"] = [
        {"surface": m["surface"], "state": m["state"]}
        for m in db.execute(
            "SELECT surface, state FROM text_marks WHERE textId = ? ORDER BY updatedAt",
            (text_id,),
        ).fetchall()
    ]
    text["recordings"] = _recordings(db, text_id)
    return text


def unread_image_pages(text_id: str) -> list[tuple[str, str, str]]:
    """``(pageId, imageHash, imageMime)`` of the pages not read yet that have an image, in
    reading order."""
    rows = (
        session.connection()
        .execute(
            """SELECT id, imageHash, imageMime FROM text_pages
           WHERE textId = ? AND content IS NULL AND imageHash IS NOT NULL ORDER BY ord""",
            (text_id,),
        )
        .fetchall()
    )
    return [(r["id"], r["imageHash"], r["imageMime"]) for r in rows]


def find_pdf_text(file_hash: str, language: str) -> dict[str, Any] | None:
    """The PDF Text of this file in this language (head only), or None."""
    row = (
        session.connection()
        .execute(
            """SELECT * FROM texts WHERE kind = 'pdf' AND language = ?
           AND json_extract(meta, '$.pdf.fileHash') = ? ORDER BY rowid LIMIT 1""",
            (language, file_hash),
        )
        .fetchone()
    )
    return _text_head(row) if row else None


def adopt_pdf_text(
    text_id: str, *, title: str, pdf: dict[str, Any], pages: list[str | None]
) -> None:
    """Attach the file to a PDF Text that was migrated without one.

    Sets the title (when it is still the placeholder) and the ``pdf`` fields, adds the pages
    the file has beyond the saved ones, and fills unread pages with the embedded text.
    """
    with session.DB_LOCK:
        db = session.connection()
        with db:
            row = db.execute("SELECT * FROM texts WHERE id = ?", (text_id,)).fetchone()
            if row is None:
                return
            meta = json.loads(row["meta"])
            meta["pdf"] = pdf
            db.execute(
                "UPDATE texts SET title = ?, meta = ?, updatedAt = ? WHERE id = ?",
                (
                    title if row["title"] == DEFAULT_PDF_TITLE else row["title"],
                    json.dumps(meta, ensure_ascii=False),
                    session.now_ms(),
                    text_id,
                ),
            )
            existing = _ords(db, text_id)
            extra = pages[len(existing) :]
            _insert_pages(
                db,
                text_id,
                [new_page(c, "pdf") for c in extra],
                [float(len(existing) + i) for i in range(len(extra))],
                session.now_ms(),
            )
            for (page_id, _), content in zip(existing, pages):
                if content is not None:
                    db.execute(
                        """UPDATE text_pages SET content = ?, revision = revision + 1
                           WHERE id = ? AND content IS NULL""",
                        (content, page_id),
                    )


# --- Files ----------------------------------------------------------------------------


def files_in_use(digests: Sequence[str]) -> set[str]:
    """Which of these files a page image, a recording or a PDF Text still names."""
    if not digests:
        return set()
    marks = ",".join("?" * len(digests))
    rows = (
        session.connection()
        .execute(
            f"""SELECT imageHash AS h FROM text_pages WHERE imageHash IN ({marks})
            UNION SELECT fileHash FROM text_recordings WHERE fileHash IN ({marks})
            UNION SELECT json_extract(meta, '$.pdf.fileHash') FROM texts
              WHERE kind = 'pdf' AND json_extract(meta, '$.pdf.fileHash') IN ({marks})""",
            [*digests, *digests, *digests],
        )
        .fetchall()
    )
    return {r["h"] for r in rows}


def _release(files: list[tuple[str, str]]) -> None:
    """Remove each file no row names any more (a failure is logged; the row is gone).
    Under the lock, so a file cannot go while a write that names it is under way."""
    unique = set(files)
    with session.DB_LOCK:
        in_use = files_in_use([d for d, _ in unique])
        for digest, mime in unique:
            if digest in in_use:
                continue
            try:
                text_files.remove(digest, mime)
            except (OSError, ValueError) as e:
                log.error("Could not remove an unused Text file: %s", e)


SaveFile = Callable[[bytes, str], tuple[str, str]]


@contextmanager
def new_files() -> Iterator[SaveFile]:
    """The scope of a write that stores uploaded files: yields ``save(data, mime) -> (hash,
    mime)``. The lock is held throughout, so the file cannot be removed (another Text
    letting go of the same file) before the row naming it is written, and checks made
    inside hold until the write. On exit, any file saved here that no row names (the write
    failed or was refused) is removed."""
    saved: list[tuple[str, str]] = []

    def save(data: bytes, mime: str) -> tuple[str, str]:
        file = (text_files.save(data, mime), mime)
        saved.append(file)
        return file

    with session.DB_LOCK:
        try:
            yield save
        finally:
            _release(saved)
