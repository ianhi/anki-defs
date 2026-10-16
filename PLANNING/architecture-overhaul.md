# Architecture Overhaul — Cost, Correctness, Security (October 2026)

Result of the 2026-10-11 full audit. This plan fixes findings **structurally,
in layers**, not one patch at a time. Every finding maps to a Pillar below.

## Resolved decisions (from Ian)

1. **OpenRouter is the only AI transport.** The Gemini _direct_ API goes away
   entirely (provider, key, UI, config fields, `.env` plumbing). Note: models
   like `google/gemini-3.8-flash` and `google/gemma-4-31b-it` still exist —
   they just come through OpenRouter.
2. **Vision goes through OpenRouter too.** No separate vision provider. Photo /
   cloze-transcribe paths must work with e.g. `google/gemini-3.8-flash`
   (recommended default for OCR quality) or `google/gemma-4-31b-it` (cheapest).
   Exact default picked at implementation; validation via the registry (P2).
3. **Tailscale-first networking.** Both servers are reached from desktop and
   phone over Tailscale. The plan does NOT bind everything to localhost (that
   would break the real workflow). The fix is Origin-authoritative auth, not
   interface restrictions.

## Pillars → what each one kills

| Pillar                              | Kills these audit finding classes                                                                                                                                                                    |
| ----------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| P1 Gateway + single transport       | unrecorded usage, breaker bypass (TTS), `$0`-cost-on-unknown-model, pricing-table drift, thoughts-token undercount, usage overwrite-vs-add, per-route recording roulette                             |
| P2 Model registry w/ capabilities   | photo hardwired to Gemini, `claude.py` hardcoded id, three-places model defaults, dropdown/pricing double entry                                                                                      |
| P3 Tailscale-safe network + secrets | add-on CORS `*` + localhost-exempt auth (`app.py`) CSRF, DNS-rebinding reads, `apiToken` exposed to browser, 664 `meta.json`, stale `bangla-anki` copy, first-run token log, `?key=`-in-log edge     |
| P4 Cancellation & lifecycle         | aborted SSE keeps billing batches, settings-save closes live httpx client, CardPreview deletes card on transient failure, word-cache TTL stamped on failure, session poll clobbers optimistic writes |
| P5 Contract-as-code                 | api-routes.json drift (6 missing routes), downstream providers built from stale contract, SSE event unions incomplete (`circuit_open`, `skipped`), lossy stream error bodies                         |
| P6 Prompt engine                    | raw `{{placeholders}}` to model (photo-extract), hardcoded Bengali few-shot everywhere, no not-found signal, ambiguous distractor language, custom-language data gaps                                |
| P7 Budgets not walls                | breaker false-trips on legit bulk work (photo/lemma fanout), 200/hr latch vs normal deep sessions, "restart server" advice vs existing reset endpoint                                                |

---

## P1 — Metered Gateway, one transport

**Status (2026-10-11, on `overhaul/openrouter-2026-10`; merged to `main` 2026-10-15):** backend done —
gateway, `UsageAccumulator`, per-call cancellation, TTS metering (own `tts`
breaker: 60/10s, 600/5min, 2000/hr latched — provisional, Ian to confirm),
kurdishtts paid probe removed (availability = key configured; no free endpoint
is documented), AST bypass guard, OpenRouter-only transport incl. vision and
`response_format: json_object`, `gemini.py`/`claude.py` deleted, settings
removed (`aiProvider`, `geminiApiKey`, `claudeApiKey`, `geminiModel`) with a
backup-first migration and `scripts/restore-settings-backup.py`; Google TTS
has its own `ttsGoogleApiKey`; client Settings/Onboarding are
OpenRouter-only with registry-driven text and vision pickers; unpriced calls
show "—" and totals read "$x + N unpriced". The migration leaves old keyring
entries in place so a code revert keeps the user's keys. **Phase 1 is complete
(tag `phase1-gateway`); merged to `main` 2026-10-15, smoke test partial.**
Not built: there is no Usage dashboard in the client that renders
`/api/usage/series`, so TTS rows are not shown separately yet. Known follow-ups: there are no
streaming completions today, so an in-flight call is never interrupted (only
the next one is prevented). **Needs a real key:** whether
each endpoint honours `json_object`, real vision responses, whether Gemini
thinking tokens eat the 16384 vision budget, real `usage.cost`.

- **OpenRouter-only transport.** `providers/openrouter.py` absorbs the roles of
  `gemini.py` + `claude.py` (+ vision via OpenAI-style image parts — supported
  by OpenRouter for gemini-_ and gemma-4-_ models). `gemini.py` and `claude.py`
  are deleted; `aiProvider`/`geminiApiKey`/`claudeApiKey`/`geminiModel`/
  `openRouterApiKey`-spread settings entries removed (add-on + client + shared
  defaults + Settings UI + OnboardingModal).
  _Servant pattern kept_ so a future `ollama` transport (already discussed for
  local runs) slots in behind the same gateway without contract changes.
- **Cost is never silently $0.** `priced: false` renders as "—" in Usage with a
  one-line "add pricing for <id>" hint, instead of fake zero. Static pricing
  table only used as fallback when OpenRouter omits cost.
- **TTS goes through the gateway** with its own meter type. kurdishtts
  `check_available()` stops doing the 1-char paid probe (`kurdishtts.py:143`);
  availability is cached probed via a free endpoint, and falls back to
  user-initiated checks.
- **`UsageAccumulator`** (server `_utils`, mirrors client token store) is the only
  place usage math happens → healing retries normalize once, pdf-scout
  overwrite-vs-add bug becomes impossible.

- **Enforced, not just documented.** Today `ai.py` has ~20 separate
  `record_and_check()` call sites next to direct `providers.*` calls; the
  gateway collapses them to one. A test walks the package AST and fails if any
  module other than `gateway.py` calls into `providers/*` or `tts_providers/*`
  network functions. Root `CLAUDE.md` "Cost Safety" is rewritten to name the
  gateway as the mandatory path (coordinator, same merge).

Tests: gateway honors breaker before network (mock transport); cancelled spec
makes zero calls; usage recorded exactly once for primary+heal; `priced:false`
path; TTS meter inclusion; the AST bypass guard above.

## P2 — Model registry with capabilities

**Status (2026-10-11):** backend done — `shared/data/models.json` (10 models,
default text `deepseek/deepseek-v3.2`, default vision
`google/gemini-3.8-flash`; on 2026-10-15 the text default became
`google/gemini-3.8-flash` at Ian's request and `gemini-3-flash-preview` was
replaced by `gemini-3.5-flash-lite`). Since 2026-10-15 a model may carry a
`reasoning` object that the gateway sends on every call: Gemini 3.8 Flash uses
`{"effort": "low"}` after a test showed default thinking cost 2.5–14× more per
definition (540 and 4,092 output tokens vs 79) with no better definitions, `services/models.py`, capability guard → 400,
separate `openRouterVisionModel` setting. `maxCompletionTokens` was folded
into `maxOutputTokens`. Unlisted text/JSON model ids still run and show as
unpriced unless OpenRouter reports a cost.

`shared/data/models.json` (replaces `model-pricing.json` + three scattered
defaults): per model `{id, capabilities: [text,json,vision], maxOutputTokens,
maxCompletionTokens, pricing}`.

- Client dropdowns render from it (Settings + Onboarding + PromptPreview).
- Server validates: route needing vision is called with a text-only model →
  **400 with precise message** (429 stays reserved for breaker trips) ("chosen model has no vision path — pick one
  marked vision-capable") instead of today's silent breakage.
- Registry strips Chinese-only / Bengali-unusable entries; retains the curated
  7 + gemma/gemini-vision candidates.
- Single knob for the future: adding `local/…` models for Ollama later.

Tests: registry parses; dropdown read from it; capability guard blocks wrong
model with clear error; pricing fallback works.

## P3 — Tailscale-safe network + sealed secrets

**Status (2026-10-12, on the overhaul branch; merged to `main` 2026-10-15):** done — shared guard, Vite
`xfwd` with the forwarded address believed only from a loopback socket peer
and taken from the RIGHT-most entry (the left-most is client-controlled; this
plan originally said left-most, which was wrong), `/api/auth/token` + Settings
section + CLI (loopback only), last-4 token logging, owner-only secret files
at startup (`meta.json` best-effort: skipped when owned by another user;
stale `~/.config/bangla-anki` is warned about, never deleted), shared log
redaction incl. tracebacks, build-time CSP injected by Vite (no CSP in dev),
`ANKI_DEFS_BIND`, add-on build vendors Bottle and refuses `meta.json` /
`user_files/`. Pre-existing hole closed on the way: Bottle's
`request.remote_addr` trusted `X-Forwarded-For`, so a remote client could
claim loopback. **Not verified:** CSP and token UI in a real browser (pdf.js
worker under CSP in particular), add-on changes in real Anki. Existing add-on
installs get a new token on first start (token store unified).

**Neither server binds away Tailscale; we fix _who can act_, not where it
listens.**

- **One shared request guard used by BOTH servers** (new module in the shared
  services layer; replaces the duplicated IP checks in
  `python-server/anki_defs/middleware/auth.py` and `anki-addon/server/app.py`).
  Checks run in this order on every `/api/*` request:
  1. **Host allowlist** — `Host` hostname must be `localhost`, `127.0.0.1`,
     `[::1]`, the machine hostname (e.g. `pop-os`), a `*.ts.net` name that
     resolves only to loopback/Tailscale addresses (a bare suffix match would
     admit public Tailscale Funnel sites), a Tailscale
     CGNAT IP (100.64.0.0/10), or an entry in the `ANKI_DEFS_ALLOWED_HOSTS`
     env list. Else 403. _This_ is what stops DNS rebinding: a rebound page is
     same-origin to itself, so its GETs carry no `Origin` at all and arrive
     from 127.0.0.1 — an Origin check alone never sees them.
  2. **Origin check** — if `Origin` is present its hostname must pass the same
     allowlist (any port: covers `http://pop-os:5173` via the Vite proxy,
     `http://pop-os:3001`, `http://pop-os:28735`). Else 403. Never derive the
     allowed origin from the request's own `Host` header.
  3. **`Sec-Fetch-Site: cross-site`** → 403 (covers browsers on requests that
     omit `Origin`).
  4. **Bearer token** for peers that are neither loopback nor Tailscale, as
     today.
  - CORS: `Access-Control-Allow-Origin` echoes an allowlisted Origin only; the
    add-on's `*` goes away, and python-server's hardcoded `ALLOWED_ORIGINS`
    (localhost-only, so it never matched the phone) is replaced by the same
    check.
- **Vite dev proxy is an auth bypass today**: Vite listens on all interfaces
  and proxies `/api` to `localhost:3001`, so every LAN client arrives at the
  API as loopback (= trusted). Fix: `xfwd: true` on the proxy; the guard uses
  the left-most `X-Forwarded-For` as the peer address _only when the socket
  peer is loopback_.
- **Settings payload boundary:** server never returns `apiToken` (browser
  doesn't need it; `api.ts` never sends it). `get_masked()` masking list
  extended; `shared/types.ts` Settings updated.
- **First-run token logging** `main.py:199` → last-4 only, never the full
  token in logs.
- **Token management in the Settings UI** (Ian, 2026-10-11): view / set /
  rotate the API token from the UI. It stays out of the general settings
  payload (Phase 0); this is a dedicated endpoint that answers loopback peers
  only, so a remote browser can never read or replace it.
- **Secret store sweep on startup:** enforce 0600 on settings.json + session.db;
  delete-or-warn stale `~/.config/bangla-anki`; fix `anki-addon/meta.json` perms;
  `scripts/build-addon.sh` asserts meta.json isn't packaged.
- **CSP meta** on `client/index.html` (`default-src 'self'` + localhost dev).
- **Logging:** `exc_info` sites route through the redaction filter; add-on gets
  the same `_RedactSecretsFilter`.
- **Binds:** both servers keep `0.0.0.0` (resolved decision 3 — the phone
  reaches both directly). `ANKI_DEFS_BIND` is added as an opt-in override
  only. The request guard is what protects them.

Tests: guard unit tests (host allowed/foreign, origin absent/allowed/foreign,
`Sec-Fetch-Site`, forwarded peer from loopback vs. spoofed from remote),
rebinding replay (foreign Host, no Origin, loopback peer → 403), CSRF replay
(theft scenario from audit as regression test), settings-response redaction,
perms sweep, build-addon guard.

## P4 — Cancellation & lifecycle correctness

**Status (2026-10-12):** client half done — CardPreview removes a card only
on a definitive 404 `Note not found`; session refresh merges unconfirmed
local ops, failed writes show "Not saved · Retry". Gateway cancellation done
in Phase 1. Backend half done too: word-cache TTL stamped only on success,
OpenRouter client retired (not closed) while requests are in flight, add-on
returns 404 `Note not found` for a deleted note. Not covered: `clearCards` is not tracked as an op; the in-chat card badge
does not show a failed session write (only the session panel does).

- **Cancel between billable units** — _moved to Phase 1, enforced in the
  gateway_: `gateway.call(spec, cancel=event)` checks `cancel.is_set()` before
  the breaker and before the network, so no SSE worker (`pdf.py:_run_*`,
  `photo.py:_process_chunk`, lemma fanouts) can forget it. Only the single
  in-flight call is lost on abort. What stays in Phase 4 is the rest of this
  list.
- **Provider clients**: config read per call (already true); clients swapped
  atomically; old client closed only after quiesce (bounded `aclose grace`) —
  settings saves no longer break in-flight streams.
- **Word-cache TTL**: stamped only on successful refresh; failure marks deck
  `degraded` with immediate retry allowed next request.
- **CardPreview verification policy**: removal only on definitive 404 from
  AnkiConnect; network/any other error → `verification: "unknown"` banner
  (no delete, no undo needed).
- **Session cards reconcile**: poll result carries `lastSyncedAt`; optimistic
  writes carry a sync marker; failed persists shown with a retry affordance
  instead of becoming panic-invisible.

Tests: cancel-mid-batch (fixture that yields after N calls); client-swap race;
404-vs-timeout mapping; session reconcile.

## P5 — Contract as code

**Status (2026-10-12):** done — `scripts/export-api-contract.py` (6 routes
were missing from the hand-kept list), `shared/events.ts` `ServerEvent` union
with exhaustive handlers, breaker trips uniform (`circuit_open` from
`sse_stream`, 429 `{error, notice}` from `routes/common.py`),
`AICircuitTripped` no longer a `RuntimeError` (about ten `except RuntimeError`
sites were swallowing it), notice copy points at the reset action,
`StreamStartError` implemented as `ApiError{status, body}`.

- `scripts/export-api-contract.py` builds the app via the existing
  `register(app, anki)` functions with a stub backend and walks `app.routes`
  (no decorator/source parsing) → writes
  `shared/api-routes.json`; CI fails on drift. Surviving implementations
  (add-on) can copy from the same source.
- `shared/events.ts`: ONE `ServerEvent` discriminated union; per-route subsets
  declared; exhaustive `switch` with `never` fallthrough — `circuit_open` and
  `skipped` become first-class everywhere.
- **Every stream route** returns `circuit_open` (notice payload) instead of
  stringly `error` for breaker trips; non-stream routes map `AICircuitTripped`
  → 429 + notice. `to_notice()` copy updated: points at the reset endpoint,
  not "restart the server".
- `streamSSE` throws `StreamStartError{status, body}` so 4xx/5xx detail stops
  being flattened to "Failed to start stream".

Tests: contract export idempotence in CI; events union exhaustiveness;
circuit-trip-surfaced-per-route test (the exact audit gap).

## P6 — Prompt engine guarantees

**Status (2026-10-12):** done — locale-owned `definitionExamples` /
`disambiguationExample`, `meaningFound` signal → `not_found` stream event,
explicit distractor language (worded "same language as the target word": the
distractor route carries no deck/language), custom-language defaults for
`phraseRules` / `clozeExtractionRules`. **Unverified:** the newly written
es-MX, ta-IN and kmr examples (need a native-speaker check; kmr
disambiguation left empty), and whether the wording works on a real model.

- **Placeholder validator test** (closes the class): render every prompt ×
  every language file (plus the custom-language default) → assert no `{{`
  survives. Today this test would fail on photo-extract immediately.
- **Locale-owned few-shots**: Bengali good/bad example inside
  `bn-IN.json` (`lemmaExamples` pattern already exists); `single-word.json`
  reads `{{definitionExamples}}`. Same for Tamil/Spanish/Kurmanji files.
- **`meaningFound: bool`** added to single-word / english-to-target schemas +
  client handling ("doesn't have a natural equivalent — no card generated").
- **`distractors.json`**: explicit "distractors are words in {{targetLanguage}},
  same part of speech."
- **`_default_language`** (custom languages) gains `phraseRules` +
  `clozeExtractionRules` entries so PDF prompts stop silently losing rules.

Tests: validator; render fixtures per language; schema round-trip on client.

## P7 — Budgets not walls (breaker as policy)

**Status (2026-10-12):** done — work plans (`ai_circuit.work_plan`, handle
passed to `gateway.call`; own allowance 300 calls / 30 min via
`ANKI_DEFS_AI_PLAN_LIMIT` / `ANKI_DEFS_AI_PLAN_SECONDS`; admitted whole or
refused up front as `PlanRefused` through the normal notice path), bulk
workers capped at 3, estimate-and-confirm on photo generate, PDF extract and
the Reader's deck index build, hourly latch 400, limits exposed on
`GET /api/ai/circuit`. TTS limits kept (60/10s, 600/5min, 2000/h). Limits:
PDF plans are per section, not per chapter; photo extract calls are not under
a plan, so ~60 images inside one hour still approaches the latch.

- **Declared work plans**: bulk routes (PDF extract, photo gallery generate,
  lemma indexing) declare `plannedCalls` up front; breaker admits a plan if it
  fits, else rejects up-front with a clear message. Declared plans get their
  own window (e.g. 300 calls / 30 min, tunable) — separate from the paced
  windows that stop storms.
- **Adaptive pacing** replaces 8-way concurrent bursts in bulk fanouts: chunks
  run at a rate that stays inside the paced window by default (slightly
  slower, no false trips).
- **Latch tuning**: hourly latch default raised to a well-scoped 400/hr
  (env-tunable as today, surfaced on the Usage page); trips of the latch are
  the events the UI banner explains.
- **`to_notice()`** updated to advise the reset endpoint.

Tests: bulk photo gallery of 60 images completes without trip; incident replay
still blocks; plan-too-large rejected politely.

---

## Phasing

**Phase 0 — hotfix trio (small, surgical, before anything else; ~0.5 day)**

**Status: done 2026-10-11 on `overhaul/openrouter-2026-10`; merged to `main`
2026-10-15. Phone smoke test still open.** Guard lives in
`python-server/anki_defs/services/request_guard.py`; preflight runs the Host
and Origin checks only.

- Shared request guard (P3 steps 1–4) wired into both servers + drop the
  add-on's `ACAO: *` (closes the critical CSRF/read hole). Built once in the
  shared layer rather than patched into the add-on and redone in Phase 2.
- `ai.py:588` route photo-extract through `_render_prompt` (one line, closes
  critical prompt bug).
- Settings response: stop returning `apiToken` (few lines).

**Phase 1 — OpenRouter consolidation (P1 + P2; the migration itself)**

**Status: done 2026-10-11 on `overhaul/openrouter-2026-10`; merged to `main` 2026-10-15.**

Gateway, single transport, registry, models.json, settings/UI cleanup,
Gemini/claude-direct removal, pricing normalization, gateway-level
cancellation (from P4), `to_notice()` copy fix. Migration is testable:
fixture session runs Reader+photo paths against mocked OpenRouter, then live
against your real key once. Defaults: `aiProvider` field becomes redundant
→ new `transport: "openrouter"` (or removed entirely if only one transport
ships initially — choose at implementation, prefer removal).

**Phase 2 — Security posture (P3 remainder)** — Vite `xfwd`, CSP, secret
sweep, token log hygiene, log redaction. Can land any time after Phase 0.

**Phase 3 — Contract-as-code (P5) + Prompt engine (P6)** — mostly test-time
work after P1 stabilizes shapes.

**Phase 4 — Cancellation & lifecycles (P4)** + **P7 budgets** — final polish,
informed by real usage distributions from the new usage metrics.

## Test & acceptance matrix

Per pillar tests listed inside each section; CI additions:

- contract-export stability check
- SSE event exhaustive-switch typecheck
- prompt placeholder validator
- CSRF regression (Origin policy)
- incident-replay still-green
- new: bulk-replay (60-item photo run), music-of-cost test (priced:false path)

## Model assignments for implementation subagents

Ian's constraint (2026-10-11): **Sonnet and Haiku subagents only**, to
preserve usage. No Opus or other-vendor review passes; the coordinator session
reviews each diff before merging and runs the phase's regression tests itself.

| Work                                                                                                                | Model  |
| ------------------------------------------------------------------------------------------------------------------- | ------ |
| Design-bearing diffs: request guard, gateway, provider consolidation, contract export, cancellation/lifecycle       | Sonnet |
| Independent review of security-critical diffs (fresh agent, diff + audit finding only)                              | Sonnet |
| Well-specified mechanical work: prompt JSON moves, registry seeding, placeholder validator, doc sync, test fixtures | Haiku  |

Every agent prompt: verify the audit finding still reproduces before fixing
it (report and stop if stale), stated directory scope, docs in the same
commit, checks green before commit, no live AI calls in tests.

## Git & rollback plan

The point: every phase is independently revertible, and the worst case is
always one command from green.

1. **Safety tag before starting**: `pre-overhaul-2026-10` (created, at
   `13b53dd`).
   Worst-case restore is `git reset --hard pre-overhaul-2026-10`, and running
   the old build side-by-side stays possible via a worktree.
2. **Branch discipline**: all phases, including Phase 0, land on
   `overhaul/openrouter-2026-10`, integrated in its own worktree
   (`.claude/worktrees/overhaul`). The main checkout stays on `main` untouched:
   the dev add-on install symlinks into it, so it is the code Anki is actually
   running. Agent worktrees start from `main`, so every agent first merges the
   overhaul branch. A phase reaches `main` only after gate 6.
3. **One commit per coherent unit with a green-test gate.** Prefix per phase
   (`fix(security): …`, `feat(gateway): …`, `feat(providers): …`). No commits
   that fail CI. A bad unit is `git revert <sha>`, never a rewrite.
4. **Merge commits per phase** (no squash) so a phase can be reverted as a
   unit (`git revert -m 1 <merge>`), while still preserving the inside-commits
   for forensic work. Tag after each merge: `phase0-hotfix`, `phase1-gateway`,
   `phase2-security`, `phase3-contract`, `phase4-lifecycle`.
5. **Data migration safety**: before Phase 1 touches settings schema, a
   backup script copies `~/.config/anki-defs/{settings.json, session.db}` to a
   timestamped dir; new code reads the old schema (unknown keys ignored) and
   only _writes_ the new shape behind an explicit migration. Rollback script
   provided to write the old shape back if reverting.
6. **Phase gates before merging to main**: pytest+vitest green, the phase's
   specific audit-finding regression test green, and a real Tailscale smoke
   test (phone + desktop) — not just CI.
7. **Remote/off-machine backup**: push `overhaul/openrouter-2026-10` to origin
   each day (currently local-only, 39 commits ahead). Ask before pushing —
   confirm the remote and no force-push ever. Status 2026-10-15: the overhaul
   is merged to `main` but not pushed to origin; pushing needs Ian's go-ahead.

Escape hatch summary: `git checkout pre-overhaul-2026-10` at any moment gives
the known-good build; per-phase tags give intermediate restore points; the
settings backup + rollback script means data isn't hostage to a code revert.

## Non-goals

Not in this overhaul: TLS termination, keyring ecosystem repair (belt:
0600 perms + plaintext consent UX stays), SSO/auth rotation, moving off
Bottle/WSGI, Ollama transport, multi-user anything.

## Overall status (2026-10-15)

All phases (0–4) were implemented on `overhaul/openrouter-2026-10` (2026-10-11
to 2026-10-12; tags `phase0-hotfix`, `phase1-gateway`, `phase4-complete`). The
overhaul and its same-day follow-ups were **merged into `main` on 2026-10-15**.
Not yet pushed to origin.

Smoke test, partly done:

- Done: the desktop web app (localhost:5173) and the Anki add-on inside real
  Anki, both working: definitions, TTS, hot reload.
- Not yet done: the phone over Tailscale (the phone is not in the tailnet yet),
  and adding a cloze card end-to-end.

Shipped on 2026-10-15 with the merge: the OpenRouter TTS provider (default
`elevenlabs/eleven-v4-turbo`), the chat speaker button, TTS settings on the AI
tab, header usage (today and lifetime), per-model `reasoning`, the default text
model `google/gemini-3.8-flash`, spelling chips, and add-on dev hot reload.

## Open items

- **Phone smoke test over Tailscale** (phone not in the tailnet yet), and a
  cloze card added end-to-end.
- ~~TTS cost reconciliation~~ done 2026-10-15: the per-character list price matched OpenRouter's billed cost exactly on 2026-10-15 (Eleven v4 406 chars = $0.0162, v4 Turbo 373 chars = $0.00746, v3, Grok), so the app's TTS cost is accurate even though OpenRouter reports none per request.
- **Spelling chips never triggered in four real tests.** The model confidently
  auto-corrected `প্ররিখা` to `পরিখা`. Next step: a native-speaker confusable
  example in `shared/languages/bn-IN.json`.
- **Voice pool:** only "sarah" has been heard in Bengali. A voice blind test is
  pending.
- **Push `main` to origin:** needs Ian's go-ahead.
- Reader comprehensibility answers 501 in the add-on until the word cache /
  lemma index is ported behind `AnkiBackend`.
- No client Usage dashboard renders `/api/usage/series` (TTS rows unseen).
  Header usage shows today and lifetime, but that is not the dashboard.
- Whole-job plan across PDF sections; plans for photo extract calls.
- `clearCards` is not a tracked session op; the in-chat card badge does not
  show a failed session write.
- Native-speaker check of the new es-MX / ta-IN / kmr prompt examples.
- Photo OCR default: `google/gemini-3.8-flash` is set in
  `shared/data/models.json`. The side-by-side on 10+ real pages (from P2) is not
  recorded as done.
- `transport:` vs `aiProvider:` naming in settings: decide when touching the
  Settings UI. (Only OpenRouter ships; the naming is still open.)

- `docs/…/architecture.mdx` lines 32/44/72 describe an Android backend using
  the Gemini API; there is no Android directory in this repo. Ian to decide.
- Test suite was pruned 2026-10-11 (python-server 250 → 248 after adding
  Phase 1 tests; guard 73 → 48 cases; `test_ai` 39 → 14, `test_tts` 30 → 17,
  `test_routes` 29 → 17). Rule going forward: one test per audit finding or
  user-visible behaviour, never the same case at two layers.

- Pick the recommended vision-capable default for photo OCR (values in P2);
  finalize at implementation with a quick side-by-side on 10+ real pages.
- `transport:` vs `aiProvider:` naming in settings once single-transport is
  real; decide when touching Settings UI.

### Closed after the overhaul (2026-10-13, branch `worktree-overhaul-followups`; merged to `main` 2026-10-15)

- The add-on could not import its routes (`routes/anki.py` imported
  `anki_connect`, which the add-on never ships), and the SPA catch-all shadowed
  the API routes. Both are fixed and verified inside real Anki (2026-10-15).

- `docs/…/tailscale.mdx` documents token management and `ANKI_DEFS_BIND`.
- `anki-addon/README.md`: install steps use the two scripts; stale
  stdlib-only / Node.js / QTimer / inlined-prompts lines corrected.
- Add-on test setup resyncs `_services/` on every run (removes modules gone
  upstream, repairs dangling links).
- **Cloze cards had no blanks, and multiple-choice cards had no wrong
  options** (regression from `21ea42f`, present on `main`: the client stopped
  building cloze fields, the server expected the client to). The shared field
  builder now makes the blanks for chat, multiple-choice and photo cloze, and
  `POST /api/anki/notes` generates the three distractors for `mcCloze` (one
  metered call per card) with a prompt that names the deck's language.
  `/api/chat/distractors` takes an optional `deck` and uses the same helper;
  nothing in the client calls it (`chatApi.generateDistractors` is unused) —
  Ian to decide whether to delete the route. **Unverified in real Anki.**

## Open decision: Gemini direct as a second transport (raised 2026-10-13)

Ian asked whether Google's project spend caps
(<https://blog.google/innovation-and-ai/technology/developers-tools/more-control-over-gemini-api-costs/>,
2026-03-16) make the Gemini direct API usable again. This would reverse
resolved decision 1, so nothing is built yet.

What the post offers: a monthly dollar cap per project, set in AI Studio
(Spend tab), with a ~10 minute enforcement delay ("users are responsible for
overages incurred during that period"), plus a system-set monthly maximum per
billing account that depends on the usage tier. The post does not state what a
request gets back once the cap is reached.

Assessment:

- It is an outside backstop, which the direct API lacked at the time of the
  incident. It is weaker than OpenRouter's prepaid credits (monthly, ten
  minutes late), so the in-app breaker and work plans stay the first guard.
- It fits the design: a `gemini` transport would sit behind
  `services/gateway.py` like the planned `ollama` one, with a `transport`
  field per model in `shared/data/models.json`. Routes do not change.
- It brings back what P1 removed: a second key in settings and onboarding,
  cost computed from a static price table (Gemini returns token counts, not
  dollars, so thinking tokens and price changes must be tracked by hand), and
  a second response parser.

Recommendation: do it only as an optional second transport, after the
overhaul is smoke-tested (it is on `main` since 2026-10-15; the phone pass is
still open), with OpenRouter still the default and
the AI Studio cap set before the key is entered. Needs Ian's yes.
