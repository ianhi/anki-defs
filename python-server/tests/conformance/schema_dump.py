"""The schema dump both backends must produce for a fresh database.

``shared/conformance/schema/fresh-db.json`` is this dump of a database that ran the shared DDL
(``shared/schema/*.sql``). Kotlin dumps its fresh database in the same shape and must match
(``shared/DOCS/conformance.md``, "Schema dump").
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from .runner import FIXTURES_DIR

DUMP_PATH = FIXTURES_DIR / "schema" / "fresh-db.json"


def _normalize(sql: str) -> str:
    return " ".join(sql.split())


def dump(db: sqlite3.Connection) -> dict[str, Any]:
    """Tables sorted by name, each with its columns (sorted by name), foreign keys and indexes.

    Columns are sorted so a migrated database, whose added columns sit at the end of the table,
    dumps like a fresh one. Code reads rows by column name, never by position.

    Index SQL comes from ``sqlite_master``, whitespace-normalized; the indexes SQLite makes for
    primary keys have no SQL and are covered by the columns' ``pk``. A table's own SQL is not
    dumped: a migrated database has the same shape but different text.
    """
    tables: list[dict[str, Any]] = []
    rows = db.execute(
        "SELECT name, sql FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
        "ORDER BY name"
    ).fetchall()
    for name, table_sql in rows:
        columns = sorted(
            (
                {"name": r[1], "type": r[2], "notnull": r[3], "default": r[4], "pk": r[5]}
                for r in db.execute(f'PRAGMA table_info("{name}")').fetchall()
            ),
            key=lambda c: c["name"],
        )
        foreign_keys = sorted(
            (
                {"from": r[3], "table": r[2], "to": r[4], "onDelete": r[6]}
                for r in db.execute(f'PRAGMA foreign_key_list("{name}")').fetchall()
            ),
            key=lambda fk: (fk["from"], fk["table"], str(fk["to"])),
        )
        indexes = [
            {"name": r[0], "sql": _normalize(r[1])}
            for r in db.execute(
                "SELECT name, sql FROM sqlite_master WHERE type = 'index' AND tbl_name = ? "
                "AND sql IS NOT NULL ORDER BY name",
                (name,),
            ).fetchall()
        ]
        tables.append(
            {
                "name": name,
                "autoincrement": "AUTOINCREMENT" in table_sql.upper(),
                "columns": columns,
                "foreignKeys": foreign_keys,
                "indexes": indexes,
            }
        )
    return {"tables": tables}


def fresh_dump() -> dict[str, Any]:
    """The dump of a database created by Python's own open path (DDL files plus migrations)."""
    from anki_defs.services import session

    db = sqlite3.connect(":memory:")
    try:
        session._init_tables(db)
        return dump(db)
    finally:
        db.close()


def render(dumped: dict[str, Any]) -> str:
    return json.dumps(dumped, indent=2, ensure_ascii=False) + "\n"


def read_fixture(path: Path = DUMP_PATH) -> dict[str, Any]:
    result: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return result
