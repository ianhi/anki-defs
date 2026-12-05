# Conformance fixtures

`shared/conformance/` is the spec for backend behavior that both backends implement: Python
(`python-server`, and so the Anki add-on) and Kotlin (`android/core`). Both test suites run every
fixture; a fixture is never edited to make one side pass unless the other side agrees (root
`CLAUDE.md`, "Two backends, one spec").

## Layout

```
shared/conformance/
  <area>/<function>.json     pure-function fixtures, one file per function (this document)
  routes/                    HTTP route scenarios ("Route scenarios" below)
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
- The `function` id names the **behavior** by its Python reference point; it is not a Kotlin API.
  The Kotlin registry entry adapts the case to whatever the idiomatic Kotlin API is (a method,
  an extension, a typed parser), and turns typed results back into JSON. A fixture never names a
  private Python helper (`_name`): a behavior worth pinning is public.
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

## Text rules

Both backends follow these rules for text; neither inherits them from its language's standard
library. The Unicode data they need is the table `android/core/src/main/resources/defs/unicode-text.json`,
written by `scripts/unicode-text-table.py` and checked in `check:py` (`--check` fails when it is
stale). Kotlin reads it in `core/text/TextRules.kt` and `HtmlEntities.kt`.

- **Whitespace**: U+0009 to U+000D, U+001C to U+001F, U+0020, U+0085, U+00A0, U+1680,
  U+2000 to U+200A, U+2028, U+2029, U+202F, U+205F, U+3000. Zero-width space (U+200B) and U+180E are
  not whitespace. Regexes spell the set out (`core/text/RegexClasses.kt`).
- **Case folding**: Unicode full case folding, per code point, with no final-sigma context
  (`ß` folds to `ss`, `ſ` to `s`, `İ` to `i` + U+0307). Not lowercasing.
- **Trimming**: removes whitespace (above) from both ends, by code point.
- **Word count**: the number of runs of non-whitespace.
- **Line breaks** for splitting lines: `\n`, `\r`, `\r\n`, U+000B, U+000C, U+001C to U+001E, U+0085,
  U+2028, U+2029. A terminator ends a line, so a final one adds no empty line and `""` has none.
- **Length** is the number of code points, not UTF-16 units; limits and slices count code points.
- **Ordering** is by code point, so a supplementary character sorts after U+E000 to U+FFFF.
- **Marks and viramas**: general category `M*` and canonical combining class 9, from the table.
- **HTML entities**: every HTML5 named and numeric character reference, including the legacy
  names without `;` and the standard's repairs of invalid numeric references (`html.unescape`).
- **JSON in prompts**: compact text uses `", "` and `": "`, indented text uses two spaces,
  non-ASCII stays as is (see `core/prompts/SpacedJson.kt`).

## Porting hazards

These rules are spelled out because a language's defaults differ; each hazard that applies to a
function gets at least one case, so a naive port fails:

- case: `ß` folds to `ss` and there is no final-sigma rule; Kotlin `lowercase()` does neither.
- Unicode versions: the JVM and Android carry their own Unicode data (`category`, `combining`,
  NFC), hence the table; composition exclusions (Bangla U+09DC normalizes to U+09A1 U+09BC).
- Length counts code points; Kotlin `length` counts UTF-16 units. Ordering is by code point;
  Kotlin's `compareTo` is by UTF-16 unit.
- Regex `\w`/`\s`/`\d`/`\b` differ between the JVM and Android's ICU engine, which also rejects
  `UNICODE_CHARACTER_CLASS`; lookbehind.
- Rounding is half to even; float formatting.
- Trimming removes every Unicode space (`\u00a0`, `\u3000`, `\u0085`), not only ASCII.
- Kotlin implements the text rules in `core/text/TextRules.kt` from the generated table.
- All HTML5 entities are unescaped; JSON separators and `ensure_ascii` inside prompts matter
  (prompt fixtures compare exact strings).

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

## Route scenarios

`routes/<name>.json` are HTTP-level cases: they run the whole app (routes, engine, gateway, breaker,
usage recording, prompt building) with only I/O faked, so they catch drift in glue code that pure
fixtures cannot. Python runs them against the Bottle app (`python-server/tests/test_route_scenarios.py`,
fakes in `tests/scenario_fakes.py`); Kotlin runs the same files through Ktor's `testApplication`
(task M10). The harness enumerates every file in `routes/`; **an unknown key anywhere is an error**
(it catches typos such as `expectBody`), and `name` must equal the file name without `.json`.

```json
{
  "name": "chat-stream-one-word",
  "description": "…",
  "comment": "optional",
  "settings": { "languages": [{ "code": "bn-IN", "chatDeck": "Bangla::Chat" }] },
  "anki": {
    "decks": ["Bangla::Chat"],
    "models": [{ "name": "Basic", "fields": ["Front", "Back"],
                 "templates": [{ "name": "Card 1", "front": "…", "back": "…" }] }],
    "notes": [{ "noteId": 500, "deck": "Bangla::Chat", "model": "Basic",
                "tags": [], "fields": { "Front": "…" }, "studied": false }]
  },
  "breaker": { "trip": "short" },
  "ai": [{ "text": "…", "usage": { "inputTokens": 1, "outputTokens": 1, "model": "…", "cost": 0.0004 } },
         { "error": "http_500" }],
  "steps": [{ "name": "…", "request": {…}, "expect": {…} }],
  "expectAiRequests": [{ "purpose": "…", "capability": "json", "system": "…", "user": "…" }],
  "expectUsage": [{ "meter": "ai", "provider": "…", "model": "…", "inputTokens": 1,
                    "cachedInputTokens": 0, "outputTokens": 1, "cost": 0.0004, "priced": true }]
}
```

Required: `name`, `description`, `steps` (non-empty). Everything else is optional. A scenario's
data directory starts empty, so a Text, its files and its recordings exist only through its steps.

### Setup

- **`settings`**: saved through the backend's own settings service before the first step (secrets
  go to its secret store), so merge order, masking and defaults are the real ones. Server-owned
  fields such as `apiToken` may be seeded here.
- **`anki`**: the fake collection under the real engine. `decks`; `models` (`name`, `fields`
  in order, `templates` with `name`/`front`/`back`, optional `css`, `isCloze`); `notes` (`noteId`,
  `deck`, `model`, `fields` as name → value, optional `tags`, and `studied` which is whether the
  note has left the new queue, default `false`). A note added through the app gets the id
  `max(1000, highest seeded id) + 1`, then counting up, so ids are known without captures. Adding
  to an unknown deck or note type fails as an unreachable collection does. The fake's search
  understands only what the engine's query builders emit: quoted `deck:NAME` and `deck:NAME::*`
  terms (any match), quoted `Field:value` terms (any match, whole field, case-insensitive),
  `-is:new` (the `studied` flag) and `rated:N` (ignored). A query with anything else is a test
  bug and fails loudly.
- **`ai`**: the scripted provider replies, consumed in order. A reply is `{text, usage}` (`usage`
  is the provider's raw usage: `inputTokens`, `cachedInputTokens`, `outputTokens`, `provider`,
  `model`, optional authoritative `cost`) or `{error: "http_500"}` (the provider answers HTTP 500).
  A request beyond the script fails the scenario. The fake replaces **only** the gateway's
  one provider call; the capability guard, breaker, costing and usage recording stay real. Give
  `cost` in scripted usage when a scenario is not about pricing, so it does not depend on the
  price registry.
- **`tts`**: the scripted speech provider's replies, consumed in order: `{audioBase64}` or
  `{error: "http_500"}`. As for `ai`, only the provider's one paid call is replaced; the dispatcher,
  its clip cache, the gateway, the breaker and the usage recording are real, and a synthesis beyond
  the script fails the scenario.
- **`breaker`**: `{"trip": "short"}` opens the `ai` breaker before the first step by recording
  calls through the real breaker (`record_and_check`, no provider involved) until the named
  window trips; the window's limit comes from `shared/data/limits.json`; `"meter": "tts"` opens the `tts` meter's breaker instead (its `tts_short` window). Only `short` is
  supported (the longer windows cannot trip without the shorter one tripping first at a real
  clock). Every scenario starts with a closed breaker, an empty usage log and an empty data
  directory, whatever ran before.

### Steps

A step is `{name, request, expect}`; steps run in order against the same app and state.

- **`request`**: `method` (`GET`, `POST`, `PUT`, `PATCH`, `DELETE`), `path`, and optionally `json`
  (the body) or `multipart` (`fields`: name → string; `files`: `{field, filename, contentBase64}`,
  several files may share a field). A `multipart` request is always sent as `multipart/form-data`,
  even with no files. The peer is loopback.
- **`capture`** (optional): `{"name": "dotted.path"}` reads a string or number out of this step's
  JSON response (`text.pages.0.id`; a list item by index). From then on `{{name}}` inside any string
  of a later step's `request` (path, JSON, multipart fields) and of any later `expect` is replaced by
  the captured text; this step's own `expect` may use it too. It is how a scenario names an id the
  server made. A capture that finds nothing, or a `{{name}}` nothing captured, fails the step.
- **`expect`**: `status` (compared like any JSON value), and exactly one of:
  - `body`: the parsed JSON body, compared exactly (key set and values);
  - `bodySubset`: the listed keys must be present and match, other keys are ignored. Applies
    recursively to nested objects (a list still needs the same length);
  - `events`: an SSE response (below);
  - `bodyBase64` with `contentType`: a non-JSON answer (a stored file). The media type (parameters
    left out) is compared as a string and the bytes exactly.

  `bodyAbsent` (optional, with `body` or `bodySubset`) lists top-level keys that must not be in
  the body.

### Matchers

Matchers replace a value anywhere inside `body`, `bodySubset`, `events` and `expectUsage`:

- `{"$any": "string"}`: any string. `{"$any": "number"}`: an integer or a float, never a boolean.
  `{"$any": "id"}`: a non-negative integer or a non-empty string.
- `{"$ignore": true}`: any value of any type. The key must still be present in the actual
  object (an object compared as a subset lists only the keys it cares about).

Any other object with a `$` key is a format error. Everything else is a literal: objects compare
by key set (key order is irrelevant), lists by position and length, scalars as for fixtures
(`1` equals `1.0` within 1e-12, `true` is not `1`, strings exactly).

### SSE responses

`events` is the **complete** list of events, in order. The response must have content type
`text/event-stream`. The body is split into frames at blank lines; a frame's `data:` lines are
its JSON payload (`{"type", "data"}`); **comment lines (`: ping` heartbeats) and frames without
`data:` are dropped**, so a backend may send any number of heartbeats. Every event the stream
sends is listed, including the final `done` where the route sends one: a stream that stops with a
`circuit_open` (a tripped breaker) has no `done`, and a missing or extra event fails.

### Expected provider requests and usage

- **`expectAiRequests`**: every provider call of the whole scenario, in order, as `{purpose,
capability, system, user}`. **Absent means none**: a scenario that does not list its AI requests
  asserts there were zero, so a route that starts spending fails every scenario that did not
  expect it. `system` and `user` are exact strings, or `{"$fixture": "<file>#<case name>",
"$path": "<dotted key>"}`: the string found in that `shared/conformance/<file>` case's
  `expected` (by `$path` when `expected` is an object, for example `word` in
  `prompt_builder/get_system_prompts.json`, or `system` in the `build_*` fixtures). A reference to
  a missing case fails the file format check, so prompts are never copied into scenarios.
  Images of vision calls are not compared yet.
- **`expectTtsRequests`**: every synthesis of the whole scenario, in order, as `{provider, text,
locale, voice}` (`voice` is null when the model's default is meant). Absent means none, so a
  clip served from the cache or refused before the call is asserted by leaving it out.
- **`expectUsage`**: the rows recorded in the usage log (`usage_log`), oldest first. Absent means
  none. A row has exactly `meter`, `provider`, `model`, `inputTokens`, `cachedInputTokens`,
  `outputTokens`, `cost`, `priced` (`priced` is a boolean, an unknown price is `cost` 0 with
  `priced` false). The purpose of a call is not stored with its row; it is checked in
  `expectAiRequests`.

### Writing a scenario

Write it through the Python harness first: run `uv run pytest tests/test_route_scenarios.py`
and read each difference before accepting a value, because the scenario becomes the spec for
Kotlin. Scenarios cover a rule's glue (which route calls what, what the stream and status look
like, what is recorded); a pure rule belongs in a function fixture.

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
  `android/core/src/test/resources/conformance-pending.json` and skipped (reported); functions that
  never apply on the phone are listed under `excluded`, each with its reason, and skipped too. A
  function in neither the registry nor those lists fails, one in both fails, an entry without a
  fixture fails, and `"frozen": true` (set at parity, 2026-12-05) makes any pending entry fail. The
  pending list only shrinks.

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
