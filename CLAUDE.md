# anki-defs -- Vocabulary Flashcard Tool

Multi-platform app for creating Anki flashcards from AI-generated vocabulary definitions.
One React frontend, multiple backends (web/desktop, Anki add-on).

## Architecture

The React frontend is THE frontend for all platforms. Each platform provides its own backend
that serves the frontend and implements the same HTTP API.

```
client/              -- React frontend (shared by all backends)
shared/              -- TypeScript types + prompt templates (API contract: shared/types.ts)
python-server/       -- Backend #1: Python Bottle + AnkiConnect (desktop/web)
anki-addon/          -- Backend #2: Python inside Anki Desktop (shares services with python-server)
android/             -- Backend #3 (in progress): native Kotlin app + WebView (PLANNING/android-app.md)
docs/                -- Astro Starlight documentation site (GitHub Pages)
scripts/             -- Build/install scripts (build-addon.sh, install-dev.sh)
```

## Build Commands

```bash
# Web (Python server + React client)
npm install && npm run dev       # Dev server (python-server + client)
npm run check                    # Typecheck + lint + format + vitest (TypeScript)
npm run check:py                 # Ruff + pyright + pytest + conformance (Python)
npm run check:android            # Kotlin :core tests: conformance, route parity, enforcement

# Python server standalone
cd python-server
uv sync --group dev
uv run ruff check . && uv run pyright && uv run pytest tests/ -v

# Anki add-on
cd anki-addon
uv sync --group dev              # Dev tools (ruff, pyright, pytest)
uv run ruff check . && uv run pytest tests/ -v
scripts/build-addon.sh           # Package as .ankiaddon
scripts/install-dev.sh           # Symlink into Anki addons dir (once)
npm run dev:addon                # Rebuild the client on save; refresh the page in Anki/phone
scripts/addon-reload.sh          # Hot-reload the add-on's Python inside a running Anki

# Docs site
cd docs && npm install && npm run dev  # Local dev server
```

## Code Quality

- **TypeScript**: All web code must pass strict mode, ESLint, and Prettier (`npm run check`).
- **Python**: All server code must pass ruff, pyright, and pytest (`npm run check:py`).
- **No bare exceptions**: Always catch specific exception types, never `except:` or
  `except Exception:`. Use `ValueError`, `OSError`, `json.JSONDecodeError`,
  `sqlite3.Error`, `keyring.errors.KeyringError`, `httpx.HTTPError`, etc.
- **American English** in UI text, prompts, comments, docs and commits (color, behavior,
  canceled).
- **Comments describe the code, not the change**: no "now", "moved to", "no longer" in code
  comments; that history goes in the commit message.
- **Absolute imports for cross-package boundaries**: Code in `_services/` (shared layer)
  uses `from anki_defs.config import ...` (absolute). Code within `services/`, `server/`
  uses relative imports (they're within the same package).
- **Secrets in keyring**: API keys and tokens are stored via the `keyring` library, never
  in JSON files. `settings_base.SECRET_FIELDS` defines which fields are secrets.
- **Shared fundamentals, thin adapters**: anything both backends do has ONE implementation in
  `python-server/anki_defs/services/`; platform code supplies only I/O behind a small protocol
  (`AnkiTransport`, `NoteTypeStore`, `SettingsStore`). Never keep two copies in sync by hand.
  The one sanctioned exception is the Android Kotlin backend (see "Two backends, one spec").

## Team Coordination

When working as a team with multiple agents, see `PLANNING/team-workflow.md` for the
coordinator's playbook (worktree discipline, merge strategy, agent prompt template).

**For agents (team members)**: You own the directories stated in your task prompt. Update
the relevant PLANNING/ and DOCS/ files in the same commit as code changes. Do not modify
files outside your stated scope.

## Network & Security

- Both servers (python-server and the Anki add-on; Bottle, threaded WSGI) bind to `0.0.0.0`
  for Tailscale access. Every `/api/*` request passes the shared guard
  (`services/request_guard.py`): Host allowlist, Origin allowlist, no cross-site
  `Sec-Fetch-Site`, then a bearer token for peers that are neither loopback nor Tailscale.
  A `*.ts.net` name counts only if it resolves to loopback/Tailscale addresses (Funnel sites
  share that suffix). Extra hostnames go in `ANKI_DEFS_ALLOWED_HOSTS`.
- Never add a second copy of this logic to a server — adapt the shared guard.
- Never use Bottle's `request.remote_addr` for a trust decision — it believes a
  client-supplied `X-Forwarded-For`. Use the socket peer (`REMOTE_ADDR`) through
  `request_guard.effective_peer`, which honors the header only from a loopback proxy (Vite dev).
- The API token is managed at `/api/auth/token` (Settings → Preferences, or
  `python -m anki_defs token [--rotate]`); it answers loopback peers only.
- `ANKI_DEFS_BIND` overrides the bind host. Secret files are forced to owner-only at startup
  (`services/secure_files.py`); logs pass through `services/log_redaction.py`.
- CORS echoes an allowlisted Origin only; never `*`.
- The settings API never returns or accepts `apiToken` (`SERVER_OWNED_FIELDS`).
- Vite dev server also binds to all interfaces (`host: true`) with `allowedHosts` check.
- The app never deletes notes: no route, engine or transport can (tests enforce it). New notes
  carry the `auto-generated` tag so the user can find them.
- On Android, loopback is untrusted (every app on the phone can reach `127.0.0.1`): every
  `/api/*` request needs the token (cookie set by the WebView host, or bearer).
- See `PLANNING/security-audit.md` for the full audit and findings.

## Secrets & Pre-Commit Hooks

**CRITICAL**: Never commit API keys, tokens, or user data files. Pre-commit hooks
(prek) are installed to catch this automatically -- do NOT bypass them with `--no-verify`.

- `prek.toml` configures hooks: `detect-private-key`, `check-api-keys`, `block-sensitive-files`
- Blocked files: `meta.json`, `session.db*`, `.env*`, `credentials.json`, `settings.json`
- API keys are stored in the **system keyring** (GNOME Keyring, KWallet, macOS Keychain),
  NEVER in plain text files or the repo. Non-secret settings live in
  `~/.config/anki-defs/settings.json` (standalone) or Anki's addon config (addon).
- When staging files, use `git add <specific files>` -- never `git add -A` or `git add .`
- If a pre-commit hook blocks your commit, **fix the issue** -- do not skip the hook.
- The Anki addon's `meta.json` and `user_files/` are gitignored. If git tries to stage
  them, something is wrong with the `.gitignore`.

## Cross-Cutting Rules

- API contract changes must be coordinated across ALL backends.
- Prompt templates live in `shared/prompts/*.json` -- not duplicated per-backend.
- **UI follows `client/DOCS/interaction-guidelines.md`**: no unexpected behavior; Chat is home,
  Back goes up one level, only a tap starts a paid call, and leaving never silently drops paid work.
- Platform-specific UI branches inside one component, not separate
  per-platform components.
- This is an application, not a library. No backwards-compatibility shims.
- **No duplication**: Always reuse shared constants, components, and utilities. Model lists
  and pricing live in the registry `shared/data/models.json`; types belong in `shared/`. UI components should be reused, not recreated.
  If you need the same data or logic in two places, put it in `shared/` or extract a component.
- **Extract before copying**: When using an existing file as a pattern for new code, check if
  it contains private helpers that should be shared. Extract them into a shared module _first_,
  then import from both the old and new code. Never copy-paste private functions between files.

## Two backends, one spec

The Kotlin backend (`android/core`) is a sanctioned second implementation of
`python-server/anki_defs/services/` (Ian, 2026-11-30; plan: `PLANNING/android-app.md`). A change to
shared backend behavior (a rule, prompt rendering, a route's request/response, a limit, the
schema) lands in **one commit** that updates the spec and both backends:

- the spec: `shared/conformance/` fixtures and/or route scenarios, `shared/data/`,
  `shared/schema/`;
- `python-server` (and therefore the add-on);
- `android/core`.

`npm run check:py` and `npm run check:android` must both pass. Constants both backends use live
in `shared/data/`, never as literals in two languages. A new Python services module needs a
`shared/conformance/port-map.json` entry in the same commit. `android/route-status.json` pending
lists only shrink, and are frozen at parity. Never edit a fixture's `expected` to make one side
pass without making the other side agree. Kotlin follows the same cost-safety rules: only
`Gateway.kt` reaches a provider, nothing auto-retries, and no catch swallows `AiCircuitTripped`.

The fixtures, scenarios, port map, route-status file and `check:android` are being built (Phase D
of the plan). Until a mechanism exists, the rule it would enforce still applies by hand: update
both backends in the same commit once the Kotlin side has the code in question.

## Tests: where they earn their keep

Tests are for what a person can't see by using the app. Spend effort there, not on UI.

- **Write a test for**: anything that can spend money (a paid call only on a tap, once; no
  automatic retry; the breaker; bulk confirm), anything that can lose or leak data (settings
  merges, secrets, deletion guards, the leave guard), and pure logic with many cases
  (tokenizing, script detection, routing rules). One test per rule, failing on the bug it
  guards.
- **Don't write tests for** layout, styling, animation, gestures as such, which element or
  class renders, or component structure. A UI change is checked by using it: Ian tries it on
  the phone, or render it at phone width. If a gesture could start a paid call (a hold or a
  swipe ending in a word tap), test only that.
- **Before writing one, ask**: what bug would this catch that using the app wouldn't? If the
  answer is "none", skip it. Delete tests that only restate the markup.

## Cost Safety (paid AI calls)

Every paid AI request costs real money. A single runaway loop once produced thousands of
unintended Gemini calls in one session. Treat any code that can trigger AI calls as
cost-sensitive and guard it on **three** levels:

- **The metered gateway is mandatory and non-bypassable.** Every paid call (AI completion or
  TTS synthesis) MUST go through `services/gateway.py` — `gateway.call` (normally via the
  `services/ai.py` dispatch wrappers) or `gateway.synthesize_speech`. The gateway checks the
  caller's cancel event, then `ai_circuit.record_and_check()`, then calls the provider, then
  costs and records usage exactly once. Never import `services/providers/*` or call a TTS
  provider's `synthesize` anywhere else; `tests/test_services/test_gateway_enforcement.py`
  fails the build if you do. Routes never call `session.record_usage` themselves. The breaker
  surfaces an actionable notice (`ai_circuit.AICircuitTripped.to_notice()`); do not swallow
  it as a generic error.
- **A breaker trip is reported in exactly two places.** `sse_stream` turns it into a
  `circuit_open` event; `routes/common.py`'s plugin turns it into HTTP 429 `{error, notice}`.
  `AICircuitTripped` deliberately does not subclass `RuntimeError`: route code must not catch
  it, and any broad catch around an AI or TTS call must re-raise it. On the client, trips go to
  the breaker banner through the API layer's listener (`setCircuitTripListener` in
  `lib/api/core.ts`) — never a retry.
- **SSE workers pass their `cancel` event into every AI call** so an aborted stream stops
  spending. An unknown price is `priced: false` / cost `None`, never a silent `$0`.
- **No client effect may auto-retry an AI request on failure.** A `useEffect` that starts a
  request must (a) depend only on stable values — never on a hook's returned object literal,
  which changes identity every render — and (b) have a brake (an attempt-key ref or success
  guard) so an error or abort cannot re-fire it. The `useStreamingFetch` hook returns a stable
  memoized object for this reason. This is the exact bug that caused the storm.
- **Estimate before fanning out.** Any operation that may make more than ~5 AI calls (e.g. a
  first-time deck lemma-index build) must estimate the count _without_ calling AI and ask the
  user to confirm before proceeding (`estimateOnly` on photo/PDF routes, `indexBuildCalls` +
  `confirmIndexBuild` for the lemma index; the server skips unconfirmed builds).
- **Bulk work declares a plan.** A bulk operation calls `ai_circuit.work_plan(calls, label)` and
  passes the handle to every `gateway.call`; it is admitted whole or refused before any paid
  call (allowance 300 calls / 30 min). Calls without the handle are storm-metered as usual. The plan is a
  ceiling: a call carrying a plan whose declared calls are all used is refused (`PlanExhausted`,
  nothing charged, breaker not opened), so `padded` is a job's whole allowance for JSON repairs.
  Everything counts toward the hourly latch (400/h).

**Before committing code that can make AI calls, ask:** Can this loop? What stops it on error?
Does it pass through the breaker? Would the Usage dashboard (`/api/usage/series`) show a spike
I didn't intend? If you can't answer all four, it isn't safe to merge.

## Shared Internals (reuse these, don't reinvent)

**Python server** (`python-server/anki_defs/`):

- `services/gateway.py` — the only path to a paid provider (see Cost Safety).
- `services/anki_engine.py` — `AnkiEngine`, the ONE implementation of `AnkiBackend`. Both
  servers run it over a thin `AnkiTransport` (`anki_connect._Transport` over AnkiConnect,
  `anki_service._Transport` over `mw.col`, each method `@main_thread`). Transports only read and
  write; every decision (duplicate-check query, known words, delete guard, card building, word
  cache) is in the engine. `tests/test_services/test_thin_adapters.py` fails if a transport
  grows a public function, an extra method or Anki search syntax. Never add logic to a transport.
- `services/web_app.py` — `build_app(engine, word_cache, platform, web_dir)`: the ONE Bottle app
  (request guard + CORS hooks, JSON errors, every route module, SPA last) and
  `make_threaded_server`. `main.py` and the add-on's `server/app.py` only call it;
  `test_thin_adapters.py` fails if a server builds a `Bottle` or adds hooks/routes.
- `services/settings_core.py` — `SettingsService`, the ONE settings implementation (merge
  order defaults < stored < secrets < env, keyring secrets with consented fallback, languages
  normalization, startup migrations). Every store read and write, and each save as a whole, runs
  under its lock; the standalone file is written atomically. `services/settings.py` (JSON file) and the add-on's
  `settings_service.py` (Anki add-on config) only define a `_…Store` with `read`/`write`/`defaults`.
- `services/routes/_protocol.py` — `AnkiBackend`. Routes reach Anki ONLY through the `anki`
  parameter of `register(app, anki)`; never import `anki_connect` in `services/routes/` — the
  add-on does not ship it and fails to import (guarded by
  `anki-addon/tests/test_app_builds.py`). The anki routes also take a `word_cache:
WordCacheBackend` (`engine.word_cache`). `AnkiBackend.known_words(deck)` lists studied
  headwords (`-is:new`), free.
- `services/_utils.py` — `UsageAccumulator` sums usage across several calls (never overwrite
  one call's usage with another's); `price_tokens()`.
- `routes/common.py` — health/platform routes and the breaker-trip → 429 plugin; both
  backends call `common.register`.
- `scripts/export-api-contract.py` — generates `shared/api-routes.json` from the registered
  routes. Run it when routes change; `npm run check:py` fails on drift.
- `routes/_helpers.py` — `sse_event()`, `format_http_error()`. Use in any route that does SSE
  streaming. `read_photos()` is THE photo upload reader (sniffed JPEG/PNG/WebP, one size cap, 400 before
  AI or storage); `read_upload()` the same for any other file (PDF, audio). Refuse a request by
  raising `http_errors.ClientError(status, message)` from any layer: `common.py`'s plugin turns it
  (and an uncaught `sqlite3.Error`) into JSON for every route.
- `services/ai.py` — the paid AI calls (thin wrappers over `gateway.call`). Nothing else.
- `services/prompt_builder.py` — prompt rendering and per-feature builders. Add new prompts here
  (and their file to `shared_files._PROMPT_FILES`).
- `services/shared_files.py` — the prompt templates and language files as ONE snapshot: every
  request is pinned to one (`common.py`'s plugin), and work handed to another thread takes it along
  (`shared_files.bind`; `sse_stream` does this). Read them only through `shared_files.current()`.
  With `ANKI_DEFS_DEV`, a request that starts after a file changed gets a fresh snapshot.
- `services/language_resolver.py` — deck or code → language definition (settings-aware;
  `languages.py` stays settings-free).
- `services/note_type_sync.py` — note-type create/migrate/template-check logic shared by both
  Anki engines through a small `NoteTypeStore` adapter.
- `services/headwords.py` — the one headword-field heuristic (`headword_fields`) and deck-scope /
  known-query / duplicate-check (`word_search_query`, whole root deck) builders, plus `tokenize`/`sentence_forms`/`known_vocabulary` (words known from studied
  sentences: in 2+ notes, free). Never re-copy it into an engine. Sentence forms are known but
  never fed to the paid deck lemma index (headwords only).
- `services/known_check.py` — the one definition of "known": studied set + language
  `knownSuffixes`/`derivedSuffixes` + the lemma cache (`Matcher`, `classify`, `new_words`). The story route and the
  comprehensibility route both use it, and the duplicate check (`AnkiEngine.search_word`) uses its `Matcher`
  with inflectional suffixes only; never re-implement known/new elsewhere.
- `services/lemma_index.py` — the persisted surface→lemma cache **per language**
  (`language_lemmas`). Every paid lemmatize goes through `lemma_index.lemmatize` (cache first);
  never call `ai.lemmatize_batch` directly from a route.
- `services/graded_story.py` + `routes/story.py` — graded reader: the full sorted studied list for the
  prompt (`prompt_words`), code-decided new words, output validation,
  paragraph splitting (each fits one TTS clip), CEFR level; known words come from the top-level
  deck. 1 paid call (+ ≤1 heal) per tap; the story is saved as a Text.
- `services/session.py` — `connection()` is the calling thread's own SQLite connection (the
  server answers each request on its own thread; a shared connection let one request's commit
  end another's transaction). Never cache a connection across threads; hold `DB_LOCK` for a
  multi-statement write.
- `services/texts_store.py` + `services/routes/texts.py` + `text_files.py` — the Reader's ONE saved
  thing, a Text (kind `notes` / `pdf` / `story`, rules in `shared/data/text-kinds.json`; it names a
  language, never a deck): pages with stable ids (photos kept), per-Text word marks, recordings that name
  their pages. `GET` returns the whole Text; every change returns only what it changed (the client patches
  its one cached copy, `reader/openText.ts` `textCache`). Everything is free except `POST .../read`, the
  one paid route: one vision call per unread photo page (`estimateOnly`, `require_confirmation`,
  `work_plan`, cancel passed in, ≤50 pages per job; a page another job is reading is skipped; a
  read lands only on the photo that was read). Files are content-addressed in `<data dir>/files/`
  and removed when unreferenced: a route that stores uploads saves them inside
  `with texts_store.new_files() as save:` together with the rows that name them (and any check
  those rows depend on), so no file goes missing and no check goes stale.
- `services/word_cache.py` — per-deck word cache (`WordCache`, one instance per engine): the
  whole-deck set for duplicate detection (`cached_words`) and, separately, the studied set
  (`studied_words`, what the Reader treats as known). Only `refresh_for` (the comprehensibility
  route) may start the paid deck lemma-index build; the status poll's `refresh()` is free.
- `services/providers/openrouter.py` — the only AI transport (text, JSON, vision):
  `build_payload()`, `parse_response()`.
- `services/models.py` — loads the model registry `shared/data/models.json` (capabilities,
  limits, pricing, default text/vision model) and holds the capability guard. A vision route
  with a non-vision model is a `400`; `429` is reserved for breaker trips.
- `services/card_extraction.py` — `validate_card_responses()`, `build_card_previews()`.
  Reuse for any flow that produces card previews from AI JSON.

**Client** (`client/src/`):

- `shared/events.ts` — the one `ServerEvent` union and per-route subsets. Stream handlers are
  exhaustive switches ending in `assertNever`; add new server events here first.
- `lib/api/core.ts` — the transport: `fetchJson`, `streamSSE`, `throwHttpError`, `ApiError{status, body}`
  (server message verbatim). Every request goes through it so 429 breaker trips reach the banner.
  Domain clients live in `lib/api/{anki,chat,tts,photo,pdf,session,cost,settings,story,reader}.ts`;
  multipart uploads use `postForm`.
- `lib/api/core.ts` — `streamSSE()` handles SSE fetch+parse for any endpoint. Wrap it, don't
  rewrite the buffer/line-splitting logic.
- `lib/utils.ts` — `generateId()`, `cn()`, `markdownBoldToHtml()`, `sentenceToCloze()`.
- `components/ui/` — Button, Input, Card, Badge, Label, Select. Use these, not raw HTML.
- `components/CardPreview.tsx` — Self-contained card display+add-to-Anki. Accepts `preview`
  prop; works for any source of `CardPreview` data.

## Starting Work

**Clean tree first**: Before starting any new task, check `git status`. If there are
uncommitted changes, commit them first (use a subagent to save context). Never start
work on a dirty tree — uncommitted changes cause confusion and merge conflicts.

**Read first**: Before starting work, read `PLANNING/INDEX.md` for current status and
priorities. Read the relevant plan doc for your task.

**Prove code is live before reasoning about it**: Before you describe a code path as a
behavior, a bug, a trap, a "known violation" or a question for Ian, find what drives it: the
`dispatchEvent` for a listener, the caller of a function, the route a client calls, the reader
of a storage key or setting. Grep the whole repo, not one directory. If nothing drives it, it
is dead code: delete it (no shims, see Cross-Cutting Rules) instead of planning around it. The
same goes for an "all clear" verdict: say which commit you checked.

## Documentation Workflow

**Hard rule**: Every commit that changes code MUST also update the relevant PLANNING/ or
DOCS/ file. If no doc update is needed, state why in the commit message. Stale docs are
worse than no docs — they actively mislead.

**What to update and when** -- in the same commit as code changes:

- `PLANNING/INDEX.md` -- Update component status table when features ship or break.
- `PLANNING/next-steps.md` -- Mark items done, add new items as discovered.
- `DOCS/api-contract.md` -- Update when adding/changing/removing API endpoints, changing
  request/response shapes, or modifying settings fields.
- `client/DOCS/file-map.md` -- Update when adding/removing/renaming components, hooks,
  or lib files. Note new patterns (e.g. new stores, new utility modules).
- `shared/DOCS/types-reference.md` -- Update when changing shared types.

**Plan lifecycle**:

- When you **finish implementing** a plan: update its status and move to Completed in INDEX.md.
- When you **discover new requirements**: create a new `.md` and add it to INDEX.md.
- When a plan becomes **partially done**: update the doc to show what's done vs remaining.

**Enforcement**: Before making a commit, ask yourself: "Would someone reading the docs
be surprised by this change?" If yes, the docs need updating.

Each subproject has its own `PLANNING/` and `DOCS/` directories. Root-level ones cover
cross-cutting concerns.
