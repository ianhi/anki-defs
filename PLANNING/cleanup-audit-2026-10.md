# Cleanup audit (2026-10-15)

**Status:** proposed. Findings from a read-only audit at d316600. Settings is excluded,
because it is covered by `settings-cleanup.md`. Items marked \* touch files the settings
rewrite also changes, so do them after it merges.

## High

1. **Deduplicate the Anki engines\*.** These are near line-for-line copies between
   `anki_connect.py` and `anki_service.py`:
   - `check_template_versions`
   - `ensure_language_models`
   - `check_pending_migrations` / `check_migrations_for_deck`
   - the `create_card` preamble
   - (probably) `update_model_templates`

   Fix: a shared `services/note_type_sync.py` with a small I/O adapter per engine. Size M–L.

2. **Dead add-on SSE module.** `anki-addon/server/sse.py` is used only by its own test.
   Delete both. Size S.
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

## Medium

5. **Dead client code:**
   - Unused files: `SessionCardsPanel.tsx`, `hooks/usePlatform.ts` (or adopt it, as CLAUDE.md
     prescribes).
   - Unused exports: `priceLabel`, `formatUsd`, `hasServerTts`, `setLogLevel`,
     `normalizeLine`, `drawShape` / `MaskTool`, `ONBOARDED_STORAGE_KEY`,
     `NOTE_NOT_FOUND_MESSAGE`.
   - Re-check `LanguageDropdown` exports after the settings rewrite.
6. **Dead TTS wrapper.** `tts.audio_filename` is used only by a test. Google TTS is live (it
   stays); the MMS stub is `AVAILABLE=False`, so decide whether it stays.
7. **Dev pages in the production bundle.**
   - `RetryUxDemo.tsx` (401 lines; throwaway mock): delete it.
   - `PromptPreview.tsx`: gate it behind `import.meta.env.DEV` with a dynamic import, and
     move its raw `fetch` into the API layer.
8. **Raw HTML controls instead of `components/ui`:** CardPreview (13), ExtractStep (7),
   ClozeReviewStep (4) and others. Watch for mobile layout shift.
9. **Oversized files** (after Settings):
   - `Reader.tsx` (1276): extract `useReaderLookup`, `useComprehensibility`, `ReaderPanel`.
   - `ai.py` (815): split into languages / prompt render / dispatch.
   - `anki_connect.py` (777): move the word cache + lemma refresh into its own module.
   - `CardPreview.tsx` (724).
   - `lib/api.ts` (505): split by domain.
10. **Add-on inline TTS locale\*.** Being fixed in the settings rewrite.
11. **Old Gemini/Claude migration code\*.** `settings_migration.py`,
    `scripts/restore-settings-backup.py` and their tests can be deleted once Ian's real
    settings are confirmed migrated. The settings v2 migration may reuse the backup helper,
    so extract that first.

## Low

12. **Hardcoded `"Bangla"` default deck\*.** Being fixed in the settings rewrite.
13. **`ai.get_completion`** has a single caller: inline it.
14. **`reset_clients`** is duplicated in four modules: collapse it.
15. **`except Exception`** in `anki-addon/dev_reload.py:156`: tighten it. (`bridge.py` is
    legitimate.)
16. **Test cruft.** `anki-addon/tests/test_shared_data.py` only restates data.
17. **Stale docs.** `client/DOCS/file-map.md` (SessionCardsPanel, usePlatform); INDEX test
    counts.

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

**Left alone:** `ModelCapabilityError` on non-vision plain routes (e.g. a model without JSON
support) is uncaught and becomes a generic 500; only vision routes use `capability_400`. Not a
cost issue; worth a follow-up. The client-side `PdfScoutStep` brake (item 3) is separate.
