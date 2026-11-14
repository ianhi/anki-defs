"""SQLite session management — cards, pending, usage, history, word cache.

Matches Express session.ts schema and API exactly. Uses stdlib sqlite3.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from typing import Any

from ..config import CONFIG_DIR, DB_FILE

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

        CREATE TABLE IF NOT EXISTS usage_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            inputTokens INTEGER NOT NULL,
            outputTokens INTEGER NOT NULL,
            provider TEXT NOT NULL,
            model TEXT NOT NULL DEFAULT '',
            cost REAL NOT NULL DEFAULT 0,
            createdAt INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS stories (
            id TEXT PRIMARY KEY,
            deck TEXT NOT NULL,
            title TEXT NOT NULL,
            titleTranslation TEXT NOT NULL DEFAULT '',
            paragraphs TEXT NOT NULL,
            newWords TEXT NOT NULL,
            lengthWords INTEGER NOT NULL,
            targetKnownPct INTEGER NOT NULL,
            topic TEXT NOT NULL DEFAULT '',
            level TEXT NOT NULL DEFAULT 'A2',
            targetWords TEXT NOT NULL DEFAULT '[]',
            createdAt INTEGER NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_stories_created ON stories(createdAt);

        CREATE TABLE IF NOT EXISTS pdf_pages (
            pdfHash TEXT NOT NULL,
            page INTEGER NOT NULL,
            language TEXT NOT NULL,
            text TEXT NOT NULL,
            createdAt INTEGER NOT NULL,
            PRIMARY KEY (pdfHash, page, language)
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

    # Migration: stories gain `level` (stories saved before levels existed were written for
    # A2) and `targetWords` (JSON list of the request's must-use words).
    for ddl in (
        "ALTER TABLE stories ADD COLUMN level TEXT NOT NULL DEFAULT 'A2'",
        "ALTER TABLE stories ADD COLUMN targetWords TEXT NOT NULL DEFAULT '[]'",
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


# --- Story library (graded reader) ---

def add_story(story: dict[str, Any]) -> None:
    """Save a generated story (``paragraphs`` / ``newWords`` are stored as JSON)."""
    db = _get_db()
    db.execute(
        """INSERT OR REPLACE INTO stories
        (id, deck, title, titleTranslation, paragraphs, newWords, lengthWords,
         targetKnownPct, topic, level, targetWords, createdAt)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            story["id"],
            story["deck"],
            story["title"],
            story["titleTranslation"],
            json.dumps(story["paragraphs"], ensure_ascii=False),
            json.dumps(story["newWords"], ensure_ascii=False),
            story["lengthWords"],
            story["targetKnownPct"],
            story.get("topic") or "",
            story["level"],
            json.dumps(story.get("targetWords") or [], ensure_ascii=False),
            story["createdAt"],
        ),
    )
    db.commit()


def _story_from_row(row: sqlite3.Row) -> dict[str, Any]:
    story: dict[str, Any] = {
        "id": row["id"],
        "deck": row["deck"],
        "title": row["title"],
        "titleTranslation": row["titleTranslation"],
        "paragraphs": json.loads(row["paragraphs"]),
        "newWords": json.loads(row["newWords"]),
        "lengthWords": row["lengthWords"],
        "targetKnownPct": row["targetKnownPct"],
        "level": row["level"],
        "createdAt": row["createdAt"],
    }
    target_words = json.loads(row["targetWords"])
    if target_words:
        story["targetWords"] = target_words
    if row["topic"]:
        story["topic"] = row["topic"]
    return story


def list_stories() -> list[dict[str, Any]]:
    """Library summaries, newest first."""
    db = _get_db()
    rows = db.execute(
        "SELECT id, deck, title, lengthWords, level, createdAt FROM stories "
        "ORDER BY createdAt DESC, rowid DESC"
    ).fetchall()
    return _rows_to_list(rows)


def get_story(story_id: str) -> dict[str, Any] | None:
    db = _get_db()
    row = db.execute("SELECT * FROM stories WHERE id = ?", (story_id,)).fetchone()
    return _story_from_row(row) if row else None


def delete_story(story_id: str) -> bool:
    db = _get_db()
    cursor = db.execute("DELETE FROM stories WHERE id = ?", (story_id,))
    db.commit()
    return cursor.rowcount > 0


# --- Transcribed PDF pages (scanned PDFs read page by page) ---


def get_pdf_page(pdf_hash: str, page: int, language: str) -> str | None:
    db = _get_db()
    row = db.execute(
        "SELECT text FROM pdf_pages WHERE pdfHash = ? AND page = ? AND language = ?",
        (pdf_hash, page, language),
    ).fetchone()
    return row["text"] if row else None


def save_pdf_page(pdf_hash: str, page: int, language: str, text: str) -> None:
    with _db_lock:
        db = _get_db()
        db.execute(
            "INSERT OR REPLACE INTO pdf_pages (pdfHash, page, language, text, createdAt) "
            "VALUES (?, ?, ?, ?, ?)",
            (pdf_hash, page, language, text, int(time.time() * 1000)),
        )
        db.commit()


def list_pdf_pages(pdf_hash: str, language: str) -> list[dict[str, Any]]:
    """Saved pages of one PDF in one language, by page number."""
    db = _get_db()
    rows = db.execute(
        "SELECT page, text FROM pdf_pages WHERE pdfHash = ? AND language = ? ORDER BY page",
        (pdf_hash, language),
    ).fetchall()
    return _rows_to_list(rows)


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
