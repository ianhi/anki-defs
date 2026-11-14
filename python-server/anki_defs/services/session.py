"""SQLite session management — cards, pending, usage, history, word cache.

Matches Express session.ts schema and API exactly. Uses stdlib sqlite3.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
import uuid
from collections.abc import Iterable
from typing import Any

from ..config import CONFIG_DIR, DB_FILE
from . import settings_migration

log = logging.getLogger(__name__)

# Ensure config dir exists
CONFIG_DIR.mkdir(parents=True, exist_ok=True)

_db: sqlite3.Connection | None = None
_db_lock = threading.Lock()


def _get_db() -> sqlite3.Connection:
    global _db
    if _db is None:
        _db = sqlite3.connect(str(DB_FILE), check_same_thread=False)
        _db.row_factory = sqlite3.Row
        _db.execute("PRAGMA journal_mode = WAL")
        _db.execute("PRAGMA foreign_keys = ON")
        _init_tables(_db)
    return _db


def _init_tables(db: sqlite3.Connection) -> None:
    db.executescript("""
        CREATE TABLE IF NOT EXISTS cards (
            id TEXT PRIMARY KEY,
            word TEXT NOT NULL,
            definition TEXT NOT NULL,
            nativeDefinition TEXT NOT NULL DEFAULT '',
            exampleSentence TEXT NOT NULL DEFAULT '',
            sentenceTranslation TEXT NOT NULL DEFAULT '',
            createdAt INTEGER NOT NULL,
            noteId INTEGER NOT NULL,
            deckName TEXT NOT NULL,
            modelName TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS pending (
            id TEXT PRIMARY KEY,
            word TEXT NOT NULL,
            definition TEXT NOT NULL,
            nativeDefinition TEXT NOT NULL DEFAULT '',
            exampleSentence TEXT NOT NULL DEFAULT '',
            sentenceTranslation TEXT NOT NULL DEFAULT '',
            createdAt INTEGER NOT NULL,
            deckName TEXT NOT NULL,
            modelName TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_cards_word ON cards(word);
        CREATE INDEX IF NOT EXISTS idx_cards_definition ON cards(definition);
        CREATE INDEX IF NOT EXISTS idx_cards_sentence_trans ON cards(sentenceTranslation);

        CREATE TABLE IF NOT EXISTS word_cache (
            word TEXT NOT NULL,
            deck TEXT NOT NULL,
            PRIMARY KEY (word, deck)
        );

        CREATE TABLE IF NOT EXISTS language_lemmas (
            language TEXT NOT NULL,
            surface TEXT NOT NULL,
            lemma TEXT NOT NULL,
            PRIMARY KEY (language, surface)
        );

        CREATE TABLE IF NOT EXISTS language_names (
            language TEXT NOT NULL,
            surface TEXT NOT NULL,
            PRIMARY KEY (language, surface)
        );

        CREATE TABLE IF NOT EXISTS usage_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            inputTokens INTEGER NOT NULL,
            outputTokens INTEGER NOT NULL,
            provider TEXT NOT NULL,
            model TEXT NOT NULL DEFAULT '',
            cost REAL NOT NULL DEFAULT 0,
            createdAt INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS texts (
            id TEXT PRIMARY KEY,
            language TEXT NOT NULL,
            title TEXT NOT NULL,
            source TEXT NOT NULL,
            meta TEXT NOT NULL DEFAULT '{}',
            pageCount INTEGER NOT NULL,
            position INTEGER NOT NULL DEFAULT 0,
            createdAt INTEGER NOT NULL,
            updatedAt INTEGER NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_texts_updated ON texts(updatedAt);

        CREATE TABLE IF NOT EXISTS text_pages (
            textId TEXT NOT NULL REFERENCES texts(id) ON DELETE CASCADE,
            idx INTEGER NOT NULL,
            content TEXT,
            PRIMARY KEY (textId, idx)
        );

        CREATE TABLE IF NOT EXISTS app_meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
    """)

    # Migration: add nativeDefinition column to existing tables
    for table in ("cards", "pending"):
        try:
            db.execute(f"ALTER TABLE {table} ADD COLUMN nativeDefinition TEXT NOT NULL DEFAULT ''")
        except sqlite3.OperationalError as e:
            if "duplicate column" not in str(e):
                raise

    # Migration: usage_log gains `priced` (0 = cost unknown, never a real $0),
    # `meter` ('ai' completions vs 'tts' synthesis) and `cachedInputTokens`
    # (the part of inputTokens served from the provider's prompt cache).
    for ddl in (
        "ALTER TABLE usage_log ADD COLUMN priced INTEGER NOT NULL DEFAULT 1",
        "ALTER TABLE usage_log ADD COLUMN meter TEXT NOT NULL DEFAULT 'ai'",
        "ALTER TABLE usage_log ADD COLUMN cachedInputTokens INTEGER NOT NULL DEFAULT 0",
    ):
        try:
            db.execute(ddl)
        except sqlite3.OperationalError as e:
            if "duplicate column" not in str(e):
                raise

    # The breaker reseeds from the last hour of usage at startup (one range scan).
    db.execute("CREATE INDEX IF NOT EXISTS idx_usage_created ON usage_log(createdAt)")

    # Migration: rename banglaDefinition → nativeDefinition
    for table in ("cards", "pending"):
        cols = [row[1] for row in db.execute(f"PRAGMA table_info({table})").fetchall()]
        if "banglaDefinition" in cols and "nativeDefinition" not in cols:
            db.execute(f"ALTER TABLE {table} RENAME COLUMN banglaDefinition TO nativeDefinition")

    # Index on nativeDefinition (created after migration to handle renamed column)
    db.execute("CREATE INDEX IF NOT EXISTS idx_cards_native_def ON cards(nativeDefinition)")

    _migrate_stories_and_pdf_pages(db)


def _rows_to_list(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(r) for r in rows]


# --- Session state ---

def get_state() -> dict[str, Any]:
    db = _get_db()
    cards = db.execute("SELECT * FROM cards ORDER BY createdAt").fetchall()
    pending = db.execute("SELECT * FROM pending ORDER BY createdAt").fetchall()
    return {
        "cards": _rows_to_list(cards),
        "pendingQueue": _rows_to_list(pending),
    }


def add_card(card: dict[str, Any]) -> None:
    db = _get_db()
    db.execute(
        """INSERT OR REPLACE INTO cards
        (id, word, definition, nativeDefinition, exampleSentence, sentenceTranslation,
         createdAt, noteId, deckName, modelName)
        VALUES (:id, :word, :definition, :nativeDefinition, :exampleSentence,
                :sentenceTranslation, :createdAt, :noteId, :deckName, :modelName)""",
        card,
    )
    db.commit()


def remove_card(card_id: str) -> bool:
    db = _get_db()
    cursor = db.execute("DELETE FROM cards WHERE id = ?", (card_id,))
    db.commit()
    return cursor.rowcount > 0


def add_pending(card: dict[str, Any]) -> None:
    db = _get_db()
    db.execute(
        """INSERT OR REPLACE INTO pending
        (id, word, definition, nativeDefinition, exampleSentence, sentenceTranslation,
         createdAt, deckName, modelName)
        VALUES (:id, :word, :definition, :nativeDefinition, :exampleSentence,
                :sentenceTranslation, :createdAt, :deckName, :modelName)""",
        card,
    )
    db.commit()


def remove_pending(card_id: str) -> bool:
    db = _get_db()
    cursor = db.execute("DELETE FROM pending WHERE id = ?", (card_id,))
    db.commit()
    return cursor.rowcount > 0


def promote_pending(pending_id: str, note_id: int) -> dict[str, Any] | None:
    db = _get_db()
    row = db.execute("SELECT * FROM pending WHERE id = ?", (pending_id,)).fetchone()
    if row is None:
        return None
    pending = dict(row)

    db.execute("DELETE FROM pending WHERE id = ?", (pending_id,))
    card = {
        "id": pending["id"],
        "createdAt": pending["createdAt"],
        "word": pending["word"],
        "definition": pending["definition"],
        "nativeDefinition": pending["nativeDefinition"],
        "exampleSentence": pending["exampleSentence"],
        "sentenceTranslation": pending["sentenceTranslation"],
        "deckName": pending["deckName"],
        "modelName": pending["modelName"],
        "noteId": note_id,
    }
    db.execute(
        """INSERT OR REPLACE INTO cards
        (id, word, definition, nativeDefinition, exampleSentence, sentenceTranslation,
         createdAt, noteId, deckName, modelName)
        VALUES (:id, :word, :definition, :nativeDefinition, :exampleSentence,
                :sentenceTranslation, :createdAt, :noteId, :deckName, :modelName)""",
        card,
    )
    db.commit()
    return card


def clear_all() -> None:
    db = _get_db()
    db.execute("DELETE FROM cards")
    db.execute("DELETE FROM pending")
    db.commit()


# --- Usage tracking ---

def now_ms() -> int:
    """Current wall-clock time in epoch milliseconds (matches usage_log)."""
    return int(time.time() * 1000)


def record_usage(usage: dict[str, Any], cost: float | None, *, meter: str = "ai") -> None:
    """Append one usage row. ``cost=None`` means unpriced (stored as 0, priced=0).

    Only ``gateway.py`` should call this: it is what guarantees exactly one
    row per provider call.
    """
    with _db_lock:
        db = _get_db()
        db.execute(
            """INSERT INTO usage_log
                   (inputTokens, cachedInputTokens, outputTokens, provider, model, cost,
                    priced, meter, createdAt)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                usage.get("inputTokens", 0),
                usage.get("cachedInputTokens", 0),
                usage.get("outputTokens", 0),
                usage.get("provider", ""),
                usage.get("model", ""),
                cost if cost is not None else 0.0,
                0 if cost is None else 1,
                meter,
                int(time.time() * 1000),
            ),
        )
        db.commit()


_BREAKER_RESET_KEY = "breakerResetMs"


def mark_breaker_reset() -> None:
    """Persist 'the user reset the breaker now': usage older than this never reseeds it."""
    with _db_lock:
        db = _get_db()
        db.execute(
            "INSERT OR REPLACE INTO app_meta (key, value) VALUES (?, ?)",
            (_BREAKER_RESET_KEY, str(now_ms())),
        )
        db.commit()


def usage_for_breaker(window_s: float) -> list[tuple[str, float, float]]:
    """``(meter, age_seconds, cost)`` of paid calls in the last ``window_s`` seconds.

    Rows from before the last manual breaker reset are excluded. One indexed range scan.
    """
    now = now_ms()
    with _db_lock:
        db = _get_db()
        marker = db.execute(
            "SELECT value FROM app_meta WHERE key = ?", (_BREAKER_RESET_KEY,)
        ).fetchone()
        since = max(now - int(window_s * 1000), int(marker["value"]) if marker else 0)
        rows = db.execute(
            "SELECT meter, createdAt, cost FROM usage_log WHERE createdAt >= ?", (since,)
        ).fetchall()
    return [(r["meter"], max(0.0, (now - r["createdAt"]) / 1000), float(r["cost"])) for r in rows]


def _local_midnight_ms(now: float | None = None) -> int:
    """Epoch ms of 00:00 today in the server's local timezone."""
    lt = time.localtime(time.time() if now is None else now)
    return int(time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1)) * 1000)


def _usage_sum(since_ms: int) -> dict[str, Any]:
    row = _get_db().execute(
        """SELECT COALESCE(SUM(inputTokens), 0) as totalInputTokens,
                  COALESCE(SUM(cachedInputTokens), 0) as totalCachedInputTokens,
                  COALESCE(SUM(outputTokens), 0) as totalOutputTokens,
                  COALESCE(SUM(cost), 0) as totalCost,
                  COUNT(*) as requestCount,
                  COALESCE(SUM(1 - priced), 0) as unpricedCount
           FROM usage_log WHERE createdAt >= ?""",
        (since_ms,),
    ).fetchone()
    return dict(row)


def get_usage_totals() -> dict[str, Any]:
    """Header totals over every meter (``ai`` and ``tts``).

    ``today`` covers the server's local calendar day (since local midnight);
    ``lifetime`` covers everything since the last reset.
    """
    return {"today": _usage_sum(_local_midnight_ms()), "lifetime": _usage_sum(0)}


def get_usage_series(bucket_ms: int, since_ms: int) -> list[dict[str, Any]]:
    """Usage grouped into fixed time buckets, for the dashboard charts.

    Each row is one bucket: its start time (epoch ms) plus the request
    count, token totals, and cost within it. Empty buckets are omitted —
    the client fills gaps so the axis stays continuous.
    """
    db = _get_db()
    rows = db.execute(
        """SELECT (createdAt / ?) * ? AS bucketStart,
                  COUNT(*) AS requestCount,
                  COALESCE(SUM(inputTokens), 0) AS inputTokens,
                  COALESCE(SUM(cachedInputTokens), 0) AS cachedInputTokens,
                  COALESCE(SUM(outputTokens), 0) AS outputTokens,
                  COALESCE(SUM(cost), 0) AS cost,
                  COALESCE(SUM(1 - priced), 0) AS unpricedCount
           FROM usage_log
           WHERE createdAt >= ?
           GROUP BY bucketStart
           ORDER BY bucketStart""",
        (bucket_ms, bucket_ms, since_ms),
    ).fetchall()
    return [dict(r) for r in rows]


def get_usage_breakdown(since_ms: int) -> list[dict[str, Any]]:
    """Per-provider/model usage totals since ``since_ms`` (cost-ranked)."""
    db = _get_db()
    rows = db.execute(
        """SELECT meter, provider, model,
                  COUNT(*) AS requestCount,
                  COALESCE(SUM(inputTokens), 0) AS inputTokens,
                  COALESCE(SUM(cachedInputTokens), 0) AS cachedInputTokens,
                  COALESCE(SUM(outputTokens), 0) AS outputTokens,
                  COALESCE(SUM(cost), 0) AS cost,
                  COALESCE(SUM(1 - priced), 0) AS unpricedCount
           FROM usage_log
           WHERE createdAt >= ?
           GROUP BY meter, provider, model
           ORDER BY cost DESC""",
        (since_ms,),
    ).fetchall()
    return [dict(r) for r in rows]


def clear_usage() -> None:
    db = _get_db()
    db.execute("DELETE FROM usage_log")
    db.commit()


# --- History search ---

def search_history(
    query: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    db = _get_db()
    if query and query.strip():
        pattern = f"%{query.strip()}%"
        where = (
            "WHERE word LIKE ? OR definition LIKE ? "
            "OR nativeDefinition LIKE ? OR sentenceTranslation LIKE ?"
        )
        params = [pattern] * 4
        total_row = db.execute(f"SELECT COUNT(*) as total FROM cards {where}", params).fetchone()
        total = total_row["total"] if total_row else 0
        items = db.execute(
            f"SELECT * FROM cards {where} ORDER BY createdAt DESC LIMIT ? OFFSET ?",
            params + [limit, offset],
        ).fetchall()
    else:
        total_row = db.execute("SELECT COUNT(*) as total FROM cards").fetchone()
        total = total_row["total"] if total_row else 0
        items = db.execute(
            "SELECT * FROM cards ORDER BY createdAt DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()

    return {"items": _rows_to_list(items), "total": total}


# --- Texts (the Reader's one saved thing: pasted, photographed, PDF or story) ---
#
# ``texts`` holds the common columns plus a ``meta`` JSON column for the optional fields of a
# source (``titleTranslation`` and ``story`` for a story, ``pdf`` for a PDF). ``text_pages``
# holds one row per page; ``content`` is NULL until a page has been read.

# A PDF Text's title when nothing better exists (migrated without its file name).
DEFAULT_PDF_TITLE = "PDF"
MIGRATION_BACKUP_NAME = "pre-texts"


def _text_from_row(row: sqlite3.Row) -> dict[str, Any]:
    text: dict[str, Any] = {
        "id": row["id"],
        "language": row["language"],
        "title": row["title"],
        "source": row["source"],
        "pageCount": row["pageCount"],
        "position": row["position"],
        "createdAt": row["createdAt"],
        "updatedAt": row["updatedAt"],
    }
    text.update(json.loads(row["meta"]))
    return text


def add_text(text: dict[str, Any], pages: list[str | None]) -> None:
    """Insert a Text and its pages (``pageCount`` = ``len(pages)``) in one transaction.

    ``text`` carries the common fields plus any of ``titleTranslation`` / ``story`` / ``pdf``.
    """
    meta = {k: text[k] for k in ("titleTranslation", "story", "pdf") if k in text}
    with _db_lock:
        db = _get_db()
        with db:
            db.execute(
                """INSERT INTO texts
                (id, language, title, source, meta, pageCount, position, createdAt, updatedAt)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    text["id"],
                    text["language"],
                    text["title"],
                    text["source"],
                    json.dumps(meta, ensure_ascii=False),
                    len(pages),
                    text.get("position", 0),
                    text["createdAt"],
                    text["updatedAt"],
                ),
            )
            db.executemany(
                "INSERT INTO text_pages (textId, idx, content) VALUES (?, ?, ?)",
                [(text["id"], i, c) for i, c in enumerate(pages)],
            )


_SUMMARY_FIELDS = (
    "id", "language", "title", "source", "pageCount", "position", "createdAt", "updatedAt",
)


def list_texts() -> list[dict[str, Any]]:
    """Library summaries (a Text without pages, plus ``readPages`` and a story's ``level``),
    most recently updated first."""
    db = _get_db()
    rows = db.execute(
        """SELECT t.*, (SELECT COUNT(content) FROM text_pages p WHERE p.textId = t.id) AS readPages
           FROM texts t ORDER BY t.updatedAt DESC, t.rowid DESC"""
    ).fetchall()
    out: list[dict[str, Any]] = []
    for row in rows:
        text = _text_from_row(row)
        summary = {k: text[k] for k in _SUMMARY_FIELDS}
        summary["readPages"] = row["readPages"]
        if "story" in text:
            summary["level"] = text["story"]["level"]
        out.append(summary)
    return out


def get_text(text_id: str) -> dict[str, Any] | None:
    """One Text with its ``pages`` (``[{index, content}]``), or None."""
    db = _get_db()
    row = db.execute("SELECT * FROM texts WHERE id = ?", (text_id,)).fetchone()
    if row is None:
        return None
    text = _text_from_row(row)
    pages = db.execute(
        "SELECT idx, content FROM text_pages WHERE textId = ? ORDER BY idx", (text_id,)
    ).fetchall()
    text["pages"] = [{"index": p["idx"], "content": p["content"]} for p in pages]
    return text


def get_page(text_id: str, index: int) -> tuple[bool, str | None]:
    """``(exists, content)`` of one page."""
    row = (
        _get_db()
        .execute("SELECT content FROM text_pages WHERE textId = ? AND idx = ?", (text_id, index))
        .fetchone()
    )
    return (False, None) if row is None else (True, row["content"])


def null_page_indexes(text_id: str) -> list[int]:
    """Indexes of the pages not read yet."""
    rows = (
        _get_db()
        .execute(
            "SELECT idx FROM text_pages WHERE textId = ? AND content IS NULL ORDER BY idx",
            (text_id,),
        )
        .fetchall()
    )
    return [r["idx"] for r in rows]


def find_pdf_text(file_hash: str, language: str) -> dict[str, Any] | None:
    """The PDF Text of this file in this language, or None."""
    rows = _get_db().execute(
        "SELECT * FROM texts WHERE source = 'pdf' AND language = ? ORDER BY rowid",
        (language,),
    ).fetchall()
    for row in rows:
        text = _text_from_row(row)
        if text.get("pdf", {}).get("fileHash") == file_hash:
            return text
    return None


def pdf_hash_in_use(file_hash: str) -> bool:
    """Whether any PDF Text still names this file."""
    rows = _get_db().execute("SELECT meta FROM texts WHERE source = 'pdf'").fetchall()
    return any(json.loads(r["meta"]).get("pdf", {}).get("fileHash") == file_hash for r in rows)


def adopt_pdf_text(
    text_id: str,
    *,
    title: str,
    pdf: dict[str, Any],
    pages: list[str | None],
) -> None:
    """Attach the file to a PDF Text that was migrated without one.

    Sets the title (when it is still the placeholder), the ``pdf`` fields and the
    page count, and fills pages that are still unread with the embedded ``pages`` text.
    """
    with _db_lock:
        db = _get_db()
        with db:
            row = db.execute("SELECT * FROM texts WHERE id = ?", (text_id,)).fetchone()
            if row is None:
                return
            meta = json.loads(row["meta"])
            meta["pdf"] = pdf
            db.execute(
                """UPDATE texts SET title = ?, meta = ?, pageCount = ?, updatedAt = ?
                   WHERE id = ?""",
                (
                    title if row["title"] == DEFAULT_PDF_TITLE else row["title"],
                    json.dumps(meta, ensure_ascii=False),
                    max(row["pageCount"], len(pages)),
                    now_ms(),
                    text_id,
                ),
            )
            for i, content in enumerate(pages):
                db.execute(
                    "INSERT OR IGNORE INTO text_pages (textId, idx, content) VALUES (?, ?, NULL)",
                    (text_id, i),
                )
                if content is not None:
                    db.execute(
                        "UPDATE text_pages SET content = ? "
                        "WHERE textId = ? AND idx = ? AND content IS NULL",
                        (content, text_id, i),
                    )


def update_text(
    text_id: str, *, title: str | None = None, position: int | None = None
) -> dict[str, Any] | None:
    """Change the title and/or the page shown; bumps ``updatedAt``. Position is clamped to
    the page range. Returns the Text with pages, or None when missing."""
    with _db_lock:
        db = _get_db()
        row = db.execute("SELECT pageCount FROM texts WHERE id = ?", (text_id,)).fetchone()
        if row is None:
            return None
        if title is not None:
            db.execute("UPDATE texts SET title = ? WHERE id = ?", (title, text_id))
        if position is not None:
            clamped = max(0, min(position, row["pageCount"] - 1))
            db.execute("UPDATE texts SET position = ? WHERE id = ?", (clamped, text_id))
        db.execute("UPDATE texts SET updatedAt = ? WHERE id = ?", (now_ms(), text_id))
        db.commit()
    return get_text(text_id)


def set_page_content(text_id: str, index: int, content: str) -> bool:
    """Save a page's content (a page read, or a pasted text edited); bumps ``updatedAt``."""
    with _db_lock:
        db = _get_db()
        cursor = db.execute(
            "UPDATE text_pages SET content = ? WHERE textId = ? AND idx = ?",
            (content, text_id, index),
        )
        if cursor.rowcount:
            db.execute("UPDATE texts SET updatedAt = ? WHERE id = ?", (now_ms(), text_id))
        db.commit()
        return cursor.rowcount > 0


def delete_text(text_id: str) -> dict[str, Any] | None:
    """Delete a Text and its pages; returns the deleted Text (None when missing)."""
    with _db_lock:
        db = _get_db()
        row = db.execute("SELECT * FROM texts WHERE id = ?", (text_id,)).fetchone()
        if row is None:
            return None
        db.execute("DELETE FROM texts WHERE id = ?", (text_id,))
        db.commit()
    return _text_from_row(row)


def _migrate_stories_and_pdf_pages(db: sqlite3.Connection) -> None:
    """Convert the old ``stories`` / ``pdf_pages`` tables into Texts, then drop them.

    Runs on every open and does nothing once the old tables are gone. A copy of the DB is
    taken first (``<config dir>/backups/pre-texts-<timestamp>/session.db``); if that fails
    nothing is changed and the migration retries on the next start. Each story becomes a
    story Text (same id, its deck replaced by the deck's language code); the saved pages of one
    PDF hash become one PDF Text titled "PDF" with no file, which opening the same file later adopts
    (:func:`adopt_pdf_text`).
    """
    tables = {
        r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    }
    old = tables & {"stories", "pdf_pages"}
    if not old:
        return
    try:
        dest = settings_migration.new_backup_dir(
            CONFIG_DIR / settings_migration.BACKUP_DIRNAME, MIGRATION_BACKUP_NAME
        )
        settings_migration.copy_db(db, dest / settings_migration.DB_BACKUP_NAME)
    except (OSError, sqlite3.Error):
        log.error(
            "Texts migration skipped: could not back up the session DB "
            "(nothing was changed; will retry next start)",
            exc_info=True,
        )
        return
    log.info("Backed up the session DB to %s before migrating stories and PDF pages", dest)

    with db:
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
        meta: dict[str, Any] = {"story": story}
        if row["titleTranslation"]:
            meta["titleTranslation"] = row["titleTranslation"]
        language = _language_code(language_resolver, row["deck"])
        _insert_converted(
            db,
            (row["id"], language, row["title"], "story", meta),
            ["\n\n".join(json.loads(row["paragraphs"]))],
            row["createdAt"],
            row["createdAt"],
        )


def _language_code(resolver: Any, deck: str) -> str:
    return str(resolver.get_language_for_deck(deck).get("code", ""))


def _convert_pdf_pages(db: sqlite3.Connection) -> None:
    by_hash: dict[str, list[sqlite3.Row]] = {}
    for row in db.execute("SELECT * FROM pdf_pages ORDER BY createdAt").fetchall():
        by_hash.setdefault(row["pdfHash"], []).append(row)
    for file_hash, rows in by_hash.items():
        pages: list[str | None] = [None] * max(r["page"] for r in rows)
        for r in rows:  # oldest first, so the latest transcription of a page wins
            pages[r["page"] - 1] = r["text"]
        language = max(rows, key=lambda r: r["createdAt"])["language"]
        pdf = {"fileName": "", "fileHash": file_hash, "textLayer": False, "hasFile": False}
        _insert_converted(
            db,
            (uuid.uuid4().hex, language, DEFAULT_PDF_TITLE, "pdf", {"pdf": pdf}),
            pages,
            min(r["createdAt"] for r in rows),
            max(r["createdAt"] for r in rows),
        )


def _insert_converted(
    db: sqlite3.Connection,
    head: tuple[str, str, str, str, dict[str, Any]],
    pages: list[str | None],
    created_at: int,
    updated_at: int,
) -> None:
    """Insert one migrated Text; ``head`` is ``(id, language, title, source, meta)``."""
    text_id, language, title, source, meta = head
    db.execute(
        """INSERT OR IGNORE INTO texts
        (id, language, title, source, meta, pageCount, position, createdAt, updatedAt)
        VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?)""",
        (
            text_id, language, title, source, json.dumps(meta, ensure_ascii=False), len(pages),
            created_at, updated_at,
        ),
    )
    db.executemany(
        "INSERT OR IGNORE INTO text_pages (textId, idx, content) VALUES (?, ?, ?)",
        [(text_id, i, c) for i, c in enumerate(pages)],
    )

# --- Word cache persistence ---

def load_word_cache() -> dict[str, set[str]]:
    db = _get_db()
    rows = db.execute("SELECT word, deck FROM word_cache").fetchall()
    cache: dict[str, set[str]] = {}
    for row in rows:
        deck = row["deck"]
        if deck not in cache:
            cache[deck] = set()
        cache[deck].add(row["word"])
    return cache


def add_word_to_db_cache(word: str, deck: str) -> None:
    db = _get_db()
    db.execute("INSERT OR IGNORE INTO word_cache (word, deck) VALUES (?, ?)", (word, deck))
    db.commit()


def replace_deck_cache(deck: str, words: set[str]) -> None:
    db = _get_db()
    db.execute("DELETE FROM word_cache WHERE deck = ?", (deck,))
    db.executemany(
        "INSERT OR IGNORE INTO word_cache (word, deck) VALUES (?, ?)",
        [(w, deck) for w in words],
    )
    db.commit()


# --- Lemma cache persistence ---
# Maps a surface form to its dictionary lemma, per language (not per deck): what a surface
# lemmatizes to does not depend on the deck it is read in. Every paid lemmatize call writes
# here and every lemmatize path reads here first (see lemma_index).

def load_lemma_cache() -> dict[str, dict[str, str]]:
    """Load the persisted surface→lemma map, grouped by language code."""
    db = _get_db()
    rows = db.execute("SELECT language, surface, lemma FROM language_lemmas").fetchall()
    cache: dict[str, dict[str, str]] = {}
    for row in rows:
        cache.setdefault(row["language"], {})[row["surface"]] = row["lemma"]
    return cache


def add_lemmas_to_db_cache(language: str, mapping: dict[str, str]) -> None:
    """Insert or replace surface→lemma pairs for a language."""
    if not mapping:
        return
    db = _get_db()
    db.executemany(
        "INSERT OR REPLACE INTO language_lemmas (language, surface, lemma) VALUES (?, ?, ?)",
        [(language, s, lem) for s, lem in mapping.items()],
    )
    db.commit()


def load_names() -> dict[str, set[str]]:
    """Surfaces that are not words to learn (names, ignored words), grouped by language code."""
    db = _get_db()
    names: dict[str, set[str]] = {}
    for row in db.execute("SELECT language, surface FROM language_names").fetchall():
        names.setdefault(row["language"], set()).add(row["surface"])
    return names


def add_names(language: str, surfaces: Iterable[str]) -> None:
    """Mark ``surfaces`` as names for a language (already-marked ones are kept)."""
    rows = [(language, s) for s in surfaces]
    if not rows:
        return
    db = _get_db()
    db.executemany("INSERT OR IGNORE INTO language_names (language, surface) VALUES (?, ?)", rows)
    db.commit()


def remove_name(language: str, surface: str) -> None:
    """Unmark one surface for a language."""
    db = _get_db()
    db.execute("DELETE FROM language_names WHERE language = ? AND surface = ?", (language, surface))
    db.commit()


def take_legacy_deck_lemmas() -> list[tuple[str, str, str]]:
    """``(deck, surface, lemma)`` rows of the old per-deck ``lemma_cache`` table, if it exists.

    One-shot: ``lemma_index`` converts them to per-language rows, then calls
    :func:`drop_legacy_deck_lemmas`.
    """
    db = _get_db()
    exists = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'lemma_cache'"
    ).fetchone()
    if not exists:
        return []
    rows = db.execute("SELECT deck, surface, lemma FROM lemma_cache").fetchall()
    return [(r["deck"], r["surface"], r["lemma"]) for r in rows]


def drop_legacy_deck_lemmas() -> None:
    db = _get_db()
    db.execute("DROP TABLE IF EXISTS lemma_cache")
    db.commit()


def close() -> None:
    """Close the database connection."""
    global _db
    if _db is not None:
        _db.close()
        _db = None
