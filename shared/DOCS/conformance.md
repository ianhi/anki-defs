# Conformance fixtures

`shared/conformance/` is the spec for backend behavior that both backends implement: Python
(`python-server`, and so the Anki add-on) and Kotlin (`android/core`). Both test suites run every
fixture; a fixture is never edited to make one side pass unless the other side agrees (root
`CLAUDE.md`, "Two backends, one spec").

## Layout

```
shared/conformance/
  <area>/<function>.json     pure-function fixtures, one file per function (this document)
  routes/                    HTTP route scenarios (format added with task D6)
  schema/fresh-db.json       the fresh-database dump ("Schema dump" below)
  port-map.json              Python module → Kotlin file(s), fixtures, status (see below)
```

`<area>` is the Python module (`headwords`, `known_check`, …). Top-level files and the `routes/`
and `schema/` directories are not function fixtures.

## A fixture file

```json
{
  "function": "headwords.normalize_word",
  "description": "The comparison form of a word: NFC, case-folded, trimmed",
  "cases": [
    { "name": "sharp s folds to ss", "input": { "text": "STRASSE" }, "expected": "strasse" },
    {
      "name": "oversized input",
      "input": { "text": "…" },
      "error": { "kind": "client_error", "status": 413 }
    }
  ]
}
```

- The file has exactly `function`, `description` and a non-empty `cases`.
- A case has a unique, non-empty `name`, an `input`, **exactly one** of `expected` / `error`, and
  an optional `comment`. Any other key is refused (it catches typos such as `expect`).
- `function` is `"<module>.<function>"`. Each backend's registry maps it to a callable that takes
  the case's `input` (any JSON) and returns JSON. An unknown function fails both suites, and so
  does a registry entry without a fixture file.
- **Comparison** is on parsed JSON, never on text: numbers compare within 1e-12 (so `1` equals
  `1.0`), `true` is not `1`, object key order does not matter, list order does.
- **Results that are not plain JSON**: tuples become lists, sets become lists **sorted by code
  point**, dataclasses become objects.

### Errors

An expected failure is a neutral `kind` (+ fields), mapped from each language's exception by the
registry. A crash that no mapping covers fails the case; it is never an expected outcome.

| `kind`             | Python                        | Fields           |
| ------------------ | ----------------------------- | ---------------- |
| `client_error`     | `http_errors.ClientError`     | `status`         |
| `value_error`      | `ValueError`                  | —                |
| `circuit_tripped`  | `ai_circuit.AICircuitTripped` | (added with D3d) |
| `plan_refused`     | `work_plan` refusal           | (added with D3d) |
| `capability_error` | `models.ModelCapabilityError` | (added with D3d) |

Kinds are added to the table and both registries in the commit that first uses them.

### Stateful rules (timelines)

Rules with state (the breaker, `UsageAccumulator`, the word-cache TTL) use a case whose `input` is
a timeline, `{"steps": [{"at": 0.0, "op": "call", "meter": "ai"}, …]}`, and whose `expected` is
the list of per-step outcomes. Python passes `now=`; Kotlin injects a clock. The exact step
vocabulary is defined with the first timeline fixtures (task D3d).

## Porting hazards

Each hazard that applies to a function gets at least one case, so a naive port fails:

- case: Python `casefold()` folds `ß` to `ss` and has no final-sigma rule; Kotlin `lowercase()`
  does neither. `lower()` vs `lowercase(Locale.ROOT)`.
- Unicode versions: `unicodedata` vs ICU (`category`, `combining`, NFC); composition exclusions
  (Bangla U+09DC normalizes to U+09A1 U+09BC).
- `len()` counts code points; Kotlin `length` counts UTF-16 units. `sorted()` orders by code
  point; Kotlin by UTF-16 unit.
- Regex `\w`/`\s` (`UNICODE_CHARACTER_CLASS` in Java), lookbehind.
- `round()` is banker's rounding; float formatting.
- `str.strip()` trims every Unicode space (`\u00a0`, `\u3000`, `\u0085`).
- Kotlin gets `casefold`, `isspace` and `strip` from `core/text/PyStr.kt`, a table generated from
  python-server's Python (`scripts/python-unicode-table.py`, checked in `check:py`).
- `html.unescape` covers all HTML5 entities; `json.dumps` separators and `ensure_ascii` inside
  prompts (prompt fixtures compare exact strings).

## Workflow

```bash
uv run --project python-server python scripts/conformance.py --check   # in npm run check:py
uv run --project python-server python scripts/conformance.py --write   # fill expected/error
```

- **New Python function**: add the fixture file with inputs, run `--write`, read every filled
  value (it is now the spec), add the function to the Kotlin pending list.
- **Behavior change**: change the code, run `--write`, review the diff, update Kotlin in the same
  commit.
- **Android first**: write `expected` by hand; `--check` then shows where Python must change.

`--write` changes only `expected`/`error` and formats the changed files with Prettier.

## Port map

`port-map.json` lists every module under `python-server/anki_defs/services/` with its Kotlin
file(s) (`$core/…`, `$app/…`), the fixture files that specify it and a status: `ported` (all
files exist), `partial` (some), `pending` (none yet) or `excluded` (with a `reason`). A new
Python module fails pytest until it has an entry; a Kotlin file that appears for a `pending`
module fails `:core:test` until the status says `partial` or `ported`. Every fixture file
belongs to exactly one module.

## Runners

- Python: `python-server/tests/conformance/` (`runner.py` loads, runs and compares;
  `registry.py` maps functions and errors; a new area adds `parts/<area>.py` exporting
  `FUNCTIONS`, discovered automatically; `support.py` holds input helpers such as `language()`),
  run by `tests/test_conformance.py` and `scripts/conformance.py`.
- Kotlin: `android/core/src/test/kotlin/com/ianhuntisaak/defs/core/conformance/` (`Fixtures.kt`
  loads and validates with the same rules, `JsonCompare.kt`, `Registry.kt`, `ConformanceTest.kt`:
  one JUnit test per case). Functions without a port yet are listed in
  `android/core/src/test/resources/conformance-pending.json` and skipped (reported). A function in
  neither the registry nor the pending list fails, one in both fails, a pending entry without a
  fixture fails, and `"frozen": true` makes any pending entry fail. The list only shrinks.

## Schema dump

The SQLite schema lives once, in `shared/schema/session.sql` and `shared/schema/texts.sql`
(`CREATE ... IF NOT EXISTS`, so running them on an open database is harmless). Both backends run
those files on open. Python-only migrations (renames, column adds on older databases, the v1 and
stories/PDF conversions) stay in `texts_store.py` and `session.py`.

`shared/conformance/schema/fresh-db.json` is the dump of a fresh database, generated from Python
by `scripts/conformance.py --write` and verified by `--check` (part of `npm run check:py`):

```json
{
  "tables": [
    {
      "name": "cards",
      "autoincrement": false,
      "columns": [{ "name": "id", "type": "TEXT", "notnull": 0, "default": null, "pk": 1 }],
      "foreignKeys": [{ "from": "textId", "table": "texts", "to": "id", "onDelete": "CASCADE" }],
      "indexes": [{ "name": "idx_cards_word", "sql": "CREATE INDEX idx_cards_word ON cards(word)" }]
    }
  ]
}
```

- Tables sorted by name (without `sqlite_*`); columns sorted by name, each a `PRAGMA table_info`
  row (`notnull`, `pk` as SQLite reports them, `default` the raw default expression or `null`).
  Sorting lets a migrated database, whose added columns sit last, dump like a fresh one.
- `foreignKeys` from `PRAGMA foreign_key_list`, sorted by `from`; `indexes` are the explicit ones
  in `sqlite_master` (SQL whitespace-collapsed to single spaces), sorted by name.
- `autoincrement` is true when the table's SQL declares `AUTOINCREMENT`.

Kotlin dumps its fresh database in this shape and must match. The Python test
`tests/test_services/test_schema.py` also dumps legacy databases after migration and requires the
same result.
