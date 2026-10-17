# anki-defs — What's Next

## Pick something to work on

### Ready now

- **Cost-safety audits 1 and 2: done (2026-10-17).** Client effect brakes, plain-route bounds,
  TTS length cap + character budget, breaker survives restarts, no paid work on the status poll,
  input caps, tests cannot reach the network. See
  [cleanup-audit-2026-10.md](cleanup-audit-2026-10.md).

- **Cleanup wave 2** (outside settings): dead code, deduplicating the two Anki engines, file
  splits. See
  [cleanup-audit-2026-10.md](cleanup-audit-2026-10.md).

- **Graded reader** (generated stories from known vocabulary): design done, waiting on
  Ian's answers to its open questions. See [graded-reader.md](graded-reader.md).

- **Phone smoke test over Tailscale**, plus a cloze card added end-to-end. The phone is not in
  the tailnet yet, so the phone pass waits on that. See
  [architecture-overhaul.md](architecture-overhaul.md) "Overall status".

Other open items are in [next-steps.md](next-steps.md).

### Recently shipped (needs QA)

0. **Settings cleanup (2026-10-15)**:
   - a "Languages I study" list, where each language has its decks, locale and audio
     (provider → model → voices limited to that model);
   - a v2 startup migration in both backends (backed up to `pre-settings-v2-*`);
   - patch-only Save;
   - `Settings.tsx` split into `components/settings/`.

   Needs Ian's real-data try-out. See [settings-cleanup.md](settings-cleanup.md).

1. **Reader mode v1 (tap-to-define)** — Paste text → tappable tokens →
   streaming definition in a side panel / bottom sheet. UI not yet visually
   verified. See [reader-mode.md](reader-mode.md).

### Medium effort

2. **Unmarked sentence mode** — Auto-detect unknown words in a sentence, generate
   cards only for those. Different from sentence translation.
3. **Per-message streaming indicator** — Loading indicator only shows on last
   message during concurrent streaming.
4. **TTS follow-ups** — OpenRouter TTS provider shipped (default ElevenLabs v4 Turbo); wire MMS-TTS for Kurmanji + DRY shared audio-generator
   closure across both backends. See [tts-followups.md](tts-followups.md).

### Low priority / future

5. Gemini grounding with web search ($35/1K — opt-in only)
6. Bangla disambiguation for homonyms

## Component status

| Component                                           | Status     | Notes                                                                                                                                                                                |
| --------------------------------------------------- | ---------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Web app (`client/` + `python-server/`)              | Working    | Bottle + React, OpenRouter-only (text, JSON, vision). TTS via OpenRouter (default ElevenLabs v4 Turbo) with chat speaker button and opt-in embedded MP3 audio on cards.              |
| Anki add-on (`anki-addon/`)                         | Working    | Bottle WSGI in daemon thread, `@main_thread` bridge for collection access. Verified inside real Anki 2026-10-15 (definitions, TTS, hot reload). Phone over Tailscale not yet tested. |
| Photo-to-flashcards                                 | Working    | Camera/upload → crop → extract vocab → generate examples → add to Anki. Vision via OpenRouter (registry default `google/gemini-3.8-flash`), chunked batching.                        |
| Photo cloze                                         | Working    | Two-stage pipeline: vision transcribe → LLM cloze extract. Review/edit UI with per-item add-to-Anki.                                                                                 |
| Shared prompts (`shared/prompts/`)                  | Working    | Parameterized templates + language files in `shared/languages/`. Tight definition rules enforced.                                                                                    |
| Note-type templates (`shared/data/note-types.json`) | Working    | Audio fields with TTS fallback. `{{LOCALE}}` from `ttsLocale`. Bold markdown → HTML conversion.                                                                                      |
| Tests                                               | 314/115/23 | python-server pytest (314) + vitest (115 client) + add-on pytest (23)                                                                                                                |
| CI                                                  | Working    | `.github/workflows/ci.yml`                                                                                                                                                           |
| Docs site (`docs/`)                                 | Updated    | Tailscale docs rewritten with addon support + Chrome HTTP flag                                                                                                                       |

## Detailed plans

| Doc                                                                      | What it covers                                                                                                                                                                                                                                                                                                                                                                                                                                            |
| ------------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [architecture-overhaul.md](architecture-overhaul.md)                     | **Merged to `main` 2026-10-15** (not pushed to origin). All phases (0–4) were built on `overhaul/openrouter-2026-10`. Smoke test partial: desktop and Anki add-on pass; phone over Tailscale and a cloze card end-to-end still open. See its "Overall status" and "Open items". Structural fix for the 2026-10-11 audit: OpenRouter-only transport + metered gateway, model registry, Tailscale-safe auth, cancellation, contract-as-code, prompt engine. |
| [pdf-to-cards.md](pdf-to-cards.md)                                       | Cards from textbook PDFs via pdfjs + LLM scout. Chapter picker, phrase support, y-coord fix.                                                                                                                                                                                                                                                                                                                                                              |
| [photo-cloze.md](photo-cloze.md)                                         | Cloze cards from textbook exercises — implemented (two-stage pipeline + review UI)                                                                                                                                                                                                                                                                                                                                                                        |
| [photo-cloze-integration-handoff.md](photo-cloze-integration-handoff.md) | Photo cloze: integration handoff doc (backend + UI both done)                                                                                                                                                                                                                                                                                                                                                                                             |
| [mcp-agent-cards.md](mcp-agent-cards.md)                                 | MCP agent for flashcard generation — design proposal                                                                                                                                                                                                                                                                                                                                                                                                      |
| [reader-mode.md](reader-mode.md)                                         | Reader mode (tap-to-define): pasted text v1, phrase select v2, OCR v3                                                                                                                                                                                                                                                                                                                                                                                     |
| [reader-translation-mode.md](reader-translation-mode.md)                 | Reader add-on: natural side-by-side English translation per sentence (design only)                                                                                                                                                                                                                                                                                                                                                                        |
| [addon-testing-session.md](addon-testing-session.md)                     | Full log of addon e2e test session                                                                                                                                                                                                                                                                                                                                                                                                                        |
| [settings-cleanup.md](settings-cleanup.md)                               | Settings simplification. **Shipped 2026-10-15, needs QA**                                                                                                                                                                                                                                                                                                                                                                                                 |
| [graded-reader.md](graded-reader.md)                                     | Graded reader: generated stories from known vocabulary (design, open questions)                                                                                                                                                                                                                                                                                                                                                                           |
| [cleanup-audit-2026-10.md](cleanup-audit-2026-10.md)                     | Prioritized cleanups outside settings (audit 2026-10-15)                                                                                                                                                                                                                                                                                                                                                                                                  |
| [next-steps.md](next-steps.md)                                           | Full feature list with details                                                                                                                                                                                                                                                                                                                                                                                                                            |
| [cloze-research-prompt.md](cloze-research-prompt.md)                     | Cloze card research (mostly done)                                                                                                                                                                                                                                                                                                                                                                                                                         |
| [tts-followups.md](tts-followups.md)                                     | Deferred work from the multi-provider TTS landing (DRY + MMS impl + kurdishtts verification)                                                                                                                                                                                                                                                                                                                                                              |

## Completed plans

[addon-hardening.md](addon-hardening.md) ·
[settings-unification.md](settings-unification.md) ·
[audio-in-cards.md](audio-in-cards.md)

## Reference docs

[security-audit.md](security-audit.md) ·
[team-workflow.md](team-workflow.md) ·
[anki-addon.md](anki-addon.md) ·
[quick-translate.md](quick-translate.md)

## For agents

- Read this file first, then the relevant plan doc for your task.
- Update docs in the same commit as code changes.
- Both python-server and anki-addon use Bottle (WSGI). Route handlers should
  be nearly identical — only the Anki adapter import differs.
- Subproject plans: `client/PLANNING/`, `shared/PLANNING/`
