# Cleanup audit (2026-10-15)

**Status:** proposed. Findings from a read-only audit at d316600. Settings is excluded,
because it is covered by `settings-cleanup.md`. Items marked \* touch files the settings
rewrite also changes, so do them after it merges.

## High

1. **Deduplicate the Anki engines** -- **done (2026-10-17), pending a real-Anki smoke test.**
   The shared logic moved to `services/note_type_sync.py`: `ensure_language_models`,
   `check_pending_migrations`, `check_migrations_for_deck`, `check_template_versions`,
   `update_model_templates` and the `create_card` preamble (`prepare_card`: language, note type,
   fields, best-effort TTS). Each engine implements a six-method `NoteTypeStore` Protocol
   (`model_names`, `field_names`, `read_model`, `create_model`, `add_fields`,
   `write_templates_and_css`) plus its own `_ensured_models` cache, and keeps only I/O. The add-on
   calls the shared functions only from inside its `@main_thread` functions.
   - One behaviour change: `update_model_templates` on an unknown model now raises `ValueError`
     (HTTP 400) in both engines; the AnkiConnect engine used to surface a `RuntimeError` (500).
   - Left alone because they genuinely differ: `create_note`/`addNote` (collection vs
     AnkiConnect, add-on-only `fields_check`), search/get/delete, sync/status, word cache.
   - Still needed: smoke test in real Anki (create a card of each note type; trigger a
     template migration and a missing-field migration).

2. **Dead add-on SSE module** -- **done (2026-10-17)**: `sse.py` and its test deleted.
3. **Client paid-call effects** -- **done (2026-10-17)**.
   - `PdfScoutStep`: attempt-key brake, abort on unmount, explicit Retry button, signal
     through `pdfApi.scout`.
   - A full effect audit on `main` found a second gap: the Reader translation effect had no
     brake and could loop when the cached sentence count disagreed with the passage. It now
     gets one attempt per passage+language; toggling translation off/on retries.
   - Both have a test that fails without the fix. The server scout route needs no `cancel`
     (item 4).
4. **Non-streaming AI routes pass no `cancel`** -- **done (2026-10-17)**; see
   "Item 4 conclusions" below. Size M.

5a. **Add-on: card audio is synthesized on Anki's main thread** -- **done (2026-10-17)**: `create_card` is no longer `@main_thread`; TTS runs on the Bottle thread and only `ensure_language_models`, each `_store_media` write and `create_note` hop to main (no nesting left; the `bridge.py` docstring explains the nesting rule). Test: `anki-addon/tests/test_create_card_threading.py`. Original note: (found 2026-10-17 while
reviewing item 1; pre-existing). `anki_service.create_card` is `@main_thread`, and the
TTS embed in `note_type_sync.prepare_card` runs inside it, so a slow TTS call freezes
Anki's UI, and past the bridge's 30 s timeout the client gets a 500 for a note that was
created (a retry then duplicates it; an mcCloze distractor call is re-paid). Fix: synthesize
audio off the main thread, then hop to main only for `store_media` + `create_note`. Nested
`@main_thread` calls work today only because `taskman.run_on_main` runs the closure
directly when already on the main thread (Qt AutoConnection) — worth a comment in
`bridge.py`.

## Medium

5. **Dead client code** -- **done (2026-10-17)**: `SessionCardsPanel` (+ test; it was rendered nowhere), `usePlatform`, `setLogLevel` and `ONBOARDED_STORAGE_KEY` deleted; the other listed exports were used only inside their own module and are no longer exported. `LanguageDropdown` re-check done (2026-10-17): `LanguageDropdown`, `buildLanguageOptions` and `CUSTOM_LANGUAGE_SENTINEL` are all used (the latter two only inside `LanguageDropdown.tsx`), so no exports to remove.
   Original list:
   - Unused files: `SessionCardsPanel.tsx`, `hooks/usePlatform.ts` (or adopt it, as CLAUDE.md
     prescribes).
   - Unused exports: `priceLabel`, `formatUsd`, `hasServerTts`, `setLogLevel`,
     `normalizeLine`, `drawShape` / `MaskTool`, `ONBOARDED_STORAGE_KEY`,
     `NOTE_NOT_FOUND_MESSAGE`.
   - Re-check `LanguageDropdown` exports after the settings rewrite.
6. **Dead TTS wrapper** -- **done (2026-10-17)**: `tts.audio_filename` and the uncached `tts.synthesize` deleted with their tests. The MMS/kurdishtts stubs stay (Kurmanji is deferred). Original note: `tts.audio_filename` is used only by a test. Google TTS is live (it
   stays); the MMS stub is `AVAILABLE=False`, so decide whether it stays.
7. **Dev pages in the production bundle** -- **done (2026-10-17)**: `RetryUxDemo` deleted; `PromptPreview` was already DEV-gated and now calls `promptApi.preview`.
   - `RetryUxDemo.tsx` (401 lines; throwaway mock): delete it.
   - `PromptPreview.tsx`: gate it behind `import.meta.env.DEV` with a dynamic import, and
     move its raw `fetch` into the API layer.
8. **Raw HTML controls instead of `components/ui`:** CardPreview (13), ExtractStep (7),
   ClozeReviewStep (4) and others. Watch for mobile layout shift. **Partly done (2026-10-17):** new
   `ui/Checkbox`; CardPreview's 6 checkboxes, ExtractStep's checkbox and its 3 select-all chips now
   use `ui/`. Left raw on purpose: text inputs whose look differs from `ui/Input` (CardPreview
   edit/retry inputs, ClozeReviewStep inline blank/translation inputs), the ExtractStep textarea,
   link-style and icon buttons (`clear crop`, `hide preview`, discard X, CardPreview text links),
   and `<label>`s (`ui/Label` changes font-weight/line-height). Matching them needs new Input/Button
   variants and would shift layout or focus styling.
9. **Oversized files** (after Settings):
   - `Reader.tsx` (1376): **done (2026-10-17)** -- ~215-line composer; store, hooks
     (`useReaderTranslation`, `useComprehensibility`, `useReaderLookup`), panel and views in
     `components/reader/`. Cost brakes carried over unchanged.
   - `ai.py` (815): **done (2026-10-17)** -- split into `language_resolver.py` (168),
     `prompt_builder.py` (453) and a 221-line `ai.py` (paid calls only);
     `parse_json_response` moved to `_utils.py`.
   - `anki_connect.py` (777): **done (2026-10-17)** -- word cache + lemma refresh moved to
     `word_cache.py` (240, `WordCache` class, injected fetcher, no AnkiConnect import);
     `anki_connect.py` is now the 360-line HTTP engine and owns the one instance. Routes get it
     via `anki.register(app, anki, word_cache)` (`WordCacheBackend`; `None` = add-on = 501).
   - `CardPreview.tsx` (724): **done (2026-10-17)** -- 127-line composer plus `components/card-preview/` (title row, body, add controls, retry-with-context, and `useCardEdits` / `useSessionStatus` / `useAddCard` hooks).
   - `lib/api.ts` (505): **done (2026-10-17)** -- `lib/api/core.ts` (transport, breaker listener) plus `anki`, `chat`, `tts`, `photo`, `pdf`, `session`, `cost`, `settings` domain files; no barrel, importers use the domain file.
10. **Add-on inline TTS locale\*.** Being fixed in the settings rewrite.
11. **Old Gemini/Claude migration code** -- **done (2026-10-17)**: the provider-removal step, its tests and the restore script are gone; `backup_user_data` and the v2 migration stay in `settings_migration.py`. `_providerMigrationDone` stays in `SERVER_OWNED_FIELDS` so a leftover marker is never sent to the browser. Original note: `settings_migration.py`,
    `scripts/restore-settings-backup.py` and their tests can be deleted once Ian's real
    settings are confirmed migrated. The settings v2 migration may reuse the backup helper,
    so extract that first.

## Low

12. **Hardcoded `"Bangla"` default deck\*.** Being fixed in the settings rewrite.
13. **`ai.get_completion`** -- **done (2026-10-17)**: inlined.
14. **`reset_clients`** -- **partly done (2026-10-17)**: it is a delegation chain (`ai` -> `gateway` / `tts_providers`), not four copies; the `tts` hop is removed. The rest is real work.
15. **`except Exception`** in `anki-addon/dev_reload.py` -- **kept on purpose (2026-10-17)**: reload
    re-imports just-edited code, which can raise anything, and must never reach Anki's error
    dialog (3804401). Marked `noqa` with the reason. (`bridge.py` is legitimate too.)
16. **Test cruft** -- **done (2026-10-17)**: `test_shared_data.py` deleted.
17. **Stale docs** -- **partly done (2026-10-17)**: `client/DOCS/file-map.md` fixed; INDEX test counts refreshed.
18. **Dead-code sweep** -- **done (2026-10-17)**: unused client helpers (`markdownBoldToHtml`,
    `sentenceToCloze`, `failedIds`, `platformApi`, `CardDescription`), unused shared types
    (`DistractorResponse`, `CardDataField`, `ChatStreamRequest`, `SearchNotesRequest`,
    `PlatformInfo`), add-on `search_words`/`reset_ensured_models_cache`, `note_types.reset_cache`,
    the `bangla-anki` config-dir move (`migrate_config_dir`), `client/public/segmenter-test.html`,
    and Android remnants in the docs site and ESLint ignores. Left on purpose: `GET /api/platform`
    (no client caller; curl/MCP may use it), `lemma_index.planned_calls` (cost-estimate helper,
    only tests call it), the settings legacy-rename and v2 migrations (the add-on's stored
    config is unverified), `OLD_CONFIG_DIR` (still permission-swept by `secure_files`).

## Suggested order

1. **Quick wins:** 2, 5, 6, 7, 13, 16, 17 in one commit.
2. **Cost safety:** 3, then 4.
3. **Engine dedupe:** 1.
4. **File splits:** 9, one at a time.

## Item 4 conclusions: non-streaming AI routes (2026-10-17)

**Finding: `cancel` is meaningless on a plain route, so none was added.** Checked with a
threaded `wsgiref` + Bottle server like `main.py`'s: the client closed its socket mid-request
and the handler still ran to completion, and `environ` carries no disconnect signal. The
gateway also checks `cancel` only before a call starts. A single-call route therefore gains
nothing from an event. What bounds these routes is a hard cap on calls per request:

- `parse_json_with_healing` makes at most ONE extra call (no recursion); a second malformed
  reply raises. Test: `test_heal_is_capped_at_one_retry`.
- `ai.generate_distractors`, relemmatize, merge-templates, cloze-transcribe and photo-extract
  do not heal at all (1 call).
- Plain routes do NOT declare a `work_plan` on purpose: plan calls bypass the storm meter, and
  a 2-call route is exactly what the storm meter protects. Plans are for SSE/bulk jobs.
- Rationale comment lives once in `_helpers.sse_stream`'s docstring; one-line pointers sit at
  each plain-route call site so nobody "fixes" it.

| Route                                     | Max calls                                                 | work_plan       | cancel meaningful |
| ----------------------------------------- | --------------------------------------------------------- | --------------- | ----------------- |
| `/api/chat/stream`                        | 1 (+1 heal)                                               | no              | yes (passed)      |
| `/api/chat/distractors`                   | 1                                                         | no              | no                |
| `/api/chat/lemmatize-batch`               | 1 (+1 heal)                                               | no              | no                |
| `/api/chat/relemmatize`                   | 1                                                         | no              | no                |
| `/api/anki/notes` (mcCloze)               | 1                                                         | no              | no                |
| `/api/anki/merge-templates`               | 1                                                         | no              | no                |
| `/api/anki/comprehensibility`             | 1 (+1 heal) per request; index build via lemma_index plan | index build yes | yes (passed)      |
| `/api/translate/passage`                  | 1 (+1 heal)                                               | no              | no                |
| `/api/photo/extract`, `/cloze-transcribe` | 1                                                         | no              | no                |
| `/api/photo/cloze-extract`                | 1 (+1 heal)                                               | no              | no                |
| `/api/photo/generate`                     | `padded(chunks)`                                          | yes             | yes               |
| `/api/pdf/scout`                          | 1 (+1 heal)                                               | no              | no                |
| `/api/pdf/extract`                        | `padded(planned)`                                         | yes             | yes               |

**Real gap fixed:** `pdf._run_passage`'s batched glossary path called
`parse_cards_with_healing` without `plan=ctx.plan`, so its heal retries were storm-metered
and outside the declared plan. Test: `test_pdf_plan.py`.

**Bulk mcCloze/distractors:** no bulk path exists. `ClozeReviewStep.handleAddAll` loops
`createNote` but only for plain `cloze` (no AI). mcCloze is created one card at a time from
`CardPreview` (button disabled while pending). `chatApi.generateDistractors` has no caller,
so `/api/chat/distractors` is currently unused by the client. Each request is 1 call and
passes the breaker. A future bulk mcCloze add must declare a plan and estimate first.

**Exception handling:** `AICircuitTripped` and `AICancelled` subclass `Exception` (not
`RuntimeError`/`ValueError`), and no route has a broad `except`; they reach
`routes/common.py`'s 429 plugin (`test_circuit_trip.py` covers every AI route). The only
`except Exception` is `tts.py:416`, which re-raises `AICircuitTripped` first. All routes reach
the AI only via `services/ai.py` -> `gateway`.

**Fixed (follow-up):** `ModelCapabilityError` now maps to HTTP 400 `{error}` on every route via
`routes/common.py`'s plugin (the vision-only `capability_400` decorator is gone); SSE routes
already surfaced it as an `error` event. Test: `test_circuit_trip.py`. The client-side
`PdfScoutStep` brake (item 3) is separate.

## Cost-safety audit 2 (2026-10-17, at 35c460f)

An independent read-only audit of every paid path. The gateway is a real chokepoint: no path
reaches a provider without it, there is no retry transport, and no paid call runs at startup,
on settings save or from add-on hooks. The gaps are around it. Items marked ✓ were re-checked by
the coordinator in code.

**Status (2026-10-17): fixed and merged**, except G9 (accepted). Each fix has a test that
fails without it. Chosen limits: TTS text 500 chars per clip everywhere
(`tts.MAX_SPEAK_CHARS`); TTS budget 100,000 chars/hour, latched (= $4/h at the most expensive
`pricePerChar`; `ANKI_DEFS_TTS_CHARS_LIMIT` overrides); per-route input caps in
`services/routes/_limits.py` (see `DOCS/api-contract.md` "Input limits"); lemma-index failure
backoff 30 min. Review also found and fixed: multi-paragraph Reader translations never hit
their cache and were misaligned (blank-line segments), the bulk confirm counted notes rather
than paid calls, and breaker seeding could double-count under a race.

Follow-up done: `GET /api/ai/circuit` now returns `ttsChars` (`{seconds, limit, used}`), shown in the
breaker banner's limits line. Also done: the Reader's explicit comprehensibility Retry click sends `retryIndexBuild`, which lifts
only the failure backoff of a small index build (≤5 calls), never the size gate; the automatic run
sends neither
(`Reader.comprehensibility.test.tsx`).

SSE streams now write a `: ping` heartbeat comment every 10 s while the worker is silent, so a
client disconnect cancels the worker promptly instead of at its next event (`test_sse_heartbeat.py`).

| #    | Finding                                                                                                                                                                   | Fix                                                                |
| ---- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------ |
| G1✓  | Card-creation TTS has no text-length cap (`/api/tts/speak` caps at 500; `POST /api/anki/notes` → `synthesize_cached` does not). The breaker counts clips, not characters. | Cap inside `synthesize_cached`; character budget in the TTS meter. |
| G2✓  | Reader brakes are per-mount refs, but `translationMode` / `showComprehensibility` persist, so every reload re-fires a failed paid request with no click.                  | Persist failed-attempt keys; retry only on a click.                |
| G3   | A failed lemma-index build is retried on every word-cache refresh (≤5 calls each).                                                                                        | Per-deck backoff after failure.                                    |
| G4✓  | `GET /api/anki/status` (polled every 10 s) runs `word_cache.refresh()`, which can start a paid index build when `aiDeckLemmatization` is on.                              | No paid work on the status path.                                   |
| G5✓  | `estimateOnly` / confirm was client-side only; the server bound is the work plan.                                                                                         | Server 409 without `confirmedCalls` >= estimate (fixed).           |
| G6   | Bulk Add All / Sync All with audio: up to 2 clips per card, no estimate or confirm.                                                                                       | Confirm above the estimate threshold.                              |
| G7   | Single-call routes accept up to 20 MB input (`MEMFILE_MAX`).                                                                                                              | Per-route input caps → 400.                                        |
| G8   | Breaker state is in memory: a restart or add-on hot reload clears the hourly latch.                                                                                       | Seed the long window from `usage_log` at import.                   |
| G9   | `POST /api/ai/circuit/reset` clears all history for any authorized peer.                                                                                                  | Accepted: banner button only, never automatic.                     |
| G10  | `/?demo=prompts` "Run all" fires 22 parallel paid streams; reachable in production.                                                                                       | Gate demos behind `import.meta.env.DEV`.                           |
| G11✓ | Tests have no global network block and do not clear `OPENROUTER_API_KEY`.                                                                                                 | Autouse fixture: drop key env vars, make `httpx` sends raise.      |
| G12  | Minor: photo-generate keeps calling other chunks after a worker `RuntimeError`; `lemmatize_batch` persists an identity map when healing fails (poisons the index).        | Stop the job on error; persist nothing on failure.                 |

Not verifiable from code: OpenRouter account settings, whether failed requests are billed,
provider-side input limits.
