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
3. **`PdfScoutStep` cost-safety gap.** _Client side fixed:_ attempt-key brake, abort on
   unmount, Retry button, signal through `pdfApi.scout`; a full effect audit also gave the
   Reader translation effect the same brake (all other paid-call effects were already safe).
   Server scout route honouring cancel is still open (see item 4).
   - `client/src/components/pdf/PdfScoutStep.tsx:31-52` starts a paid scout call from an
     effect with no attempt-key brake and no AbortController.
   - StrictMode double-fires it in dev.
   - Fix: add an attempt-key ref and pass a signal through `pdfApi.scout`. The server scout
     route should honour cancel. Size S.
4. **Non-streaming AI routes pass no `cancel`:**
   - `chat.py` (relemmatize, distractors)
   - the distractor loop in `anki.py:114`, which also has no `work_plan`
   - template-merge
   - `translate.py`
   - `photo.py` (×2)
   - pdf scout

   Size M.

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
