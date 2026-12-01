"""The shared DDL (shared/schema/*.sql) and the Python migrations that bring old databases to it."""

from __future__ import annotations

import sqlite3

from anki_defs.services import session
from tests.conformance import schema_dump


def _open_legacy(script: str) -> sqlite3.Connection:
    legacy = sqlite3.connect(":memory:")
    legacy.row_factory = sqlite3.Row
    legacy.executescript(script)
    session._init_tables(legacy)
    return legacy


def test_fresh_database_matches_the_shared_fixture():
    assert schema_dump.fresh_dump() == schema_dump.read_fixture()


def test_opening_twice_changes_nothing():
    db = sqlite3.connect(":memory:")
    session._init_tables(db)
    first = schema_dump.dump(db)
    session._init_tables(db)
    assert schema_dump.dump(db) == first


def test_database_from_before_the_added_columns_migrates_to_the_fresh_shape():
    legacy = _open_legacy(
        """
        CREATE TABLE cards (id TEXT PRIMARY KEY, word TEXT NOT NULL, definition TEXT NOT NULL,
            banglaDefinition TEXT NOT NULL DEFAULT '', exampleSentence TEXT NOT NULL DEFAULT '',
            sentenceTranslation TEXT NOT NULL DEFAULT '', createdAt INTEGER NOT NULL,
            noteId INTEGER NOT NULL, deckName TEXT NOT NULL, modelName TEXT NOT NULL);
        CREATE TABLE pending (id TEXT PRIMARY KEY, word TEXT NOT NULL, definition TEXT NOT NULL,
            exampleSentence TEXT NOT NULL DEFAULT '', sentenceTranslation TEXT NOT NULL DEFAULT '',
            createdAt INTEGER NOT NULL, deckName TEXT NOT NULL, modelName TEXT NOT NULL);
        CREATE TABLE usage_log (id INTEGER PRIMARY KEY AUTOINCREMENT,
            inputTokens INTEGER NOT NULL, outputTokens INTEGER NOT NULL,
            provider TEXT NOT NULL, model TEXT NOT NULL DEFAULT '',
            cost REAL NOT NULL DEFAULT 0, createdAt INTEGER NOT NULL);
        CREATE TABLE texts (id TEXT PRIMARY KEY, language TEXT NOT NULL, title TEXT NOT NULL,
            titleAuto INTEGER NOT NULL DEFAULT 0, kind TEXT NOT NULL,
            meta TEXT NOT NULL DEFAULT '{}', lastPageId TEXT, createdAt INTEGER NOT NULL,
            updatedAt INTEGER NOT NULL);
        CREATE TABLE text_pages (id TEXT PRIMARY KEY,
            textId TEXT NOT NULL REFERENCES texts(id) ON DELETE CASCADE, ord REAL NOT NULL,
            content TEXT, origin TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1,
            imageHash TEXT, imageMime TEXT, createdAt INTEGER NOT NULL);
        """
    )
    assert schema_dump.dump(legacy) == schema_dump.read_fixture()


def test_v1_texts_migrate_to_the_fresh_shape():
    legacy = _open_legacy(
        """
        CREATE TABLE texts (id TEXT PRIMARY KEY, language TEXT NOT NULL, title TEXT NOT NULL,
            source TEXT NOT NULL, meta TEXT NOT NULL DEFAULT '{}', pageCount INTEGER NOT NULL,
            position INTEGER NOT NULL DEFAULT 0, createdAt INTEGER NOT NULL,
            updatedAt INTEGER NOT NULL);
        CREATE INDEX idx_texts_updated ON texts(updatedAt);
        CREATE TABLE text_pages (textId TEXT NOT NULL REFERENCES texts(id) ON DELETE CASCADE,
            idx INTEGER NOT NULL, content TEXT, PRIMARY KEY (textId, idx));
        INSERT INTO texts VALUES ('t', 'bn-IN', 'title', 'photo', '{}', 1, 0, 1, 2);
        INSERT INTO text_pages VALUES ('t', 0, 'body');
        """
    )
    assert schema_dump.dump(legacy) == schema_dump.read_fixture()
