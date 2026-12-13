# anki-defs — What's Next

## Pick something to work on

### Ready now

- **START HERE for Android (handoff 2026-12-12):** "Start here" in
  [android-app.md](android-app.md); the select-text popup, Share → Defs and this session's Reader fixes run on
  Ian's Pixel ([android-popup-lookup.md](android-popup-lookup.md)). Next: voice menu, app icon,
  pages vs. continuous text, then plan the deck agent with Ian.

- **Older handoff (2026-10-26 evening, desktop and add-on):** "Handoff" at the top of
  [next-steps.md](next-steps.md): what shipped, what waits on Ian (re-enter the OpenRouter key,
  phone try-out), and the ordered open items.

- **Reader Texts v2: built (2026-11-29), needs Ian's phone try-out.** One central Text: several
  photos in a row (kept), pages added / moved / deleted, looked-up and added word marks per Text,
  audio clips linked to pages (record, upload). Left: the paid "speak" job.
  [reader-texts-v2.md](reader-texts-v2.md).

- **Android app, re-planned (2026-11-30):** native Kotlin backend (Ktor on 127.0.0.1) serving the
  same API to the unchanged client in a WebView, AnkiDroid through its ContentProvider; Chaquopy
  dropped, Android-first. Two backends kept in sync mechanically (shared conformance fixtures,
  route scenarios, route parity, port map). **Phases 0′, D, 1 and 2 done**; the signed release
  runs on Ian's Pixel (2026-12-12). Next: free on-device speech, a voice menu, an app icon. "Start
  here" in
  [android-app.md](android-app.md).

- **Next up: trim long example sentences for cards** (Ian, 2026-10-26). A long sentence from
  a text gets a shorter target-language version for the card, from the same lookup call, plus
  a manual trim. Idea and pointers: [card-sentence-trim.md](card-sentence-trim.md).

- **Idea: reading statistics** (Ian, 2026-10-26): words looked up, words read, time read,
  over time. [reading-stats.md](reading-stats.md).

- **Cost-safety audits 1 and 2: done (2026-10-17).** Client effect brakes, plain-route bounds,
  TTS length cap + character budget, breaker survives restarts, no paid work on the status poll,
  input caps, tests cannot reach the network, server-enforced bulk confirm (G5). See
  [cleanup-audit-2026-10.md](cleanup-audit-2026-10.md).

- **Cleanup wave 2: done (2026-10-17).** Dead code and the old provider migration removed; the
  two Anki engines share `note_type_sync.py`; `ai.py`, `anki_connect.py` (→ `word_cache.py`),
  `Reader.tsx` (→ `components/reader/`), `CardPreview.tsx` (→ `components/card-preview/`) and
  `lib/api.ts` (→ `lib/api/`) split; add-on card audio off Anki's main thread; per-message
  streaming indicator; capability errors are 400 everywhere; SSE heartbeat. See
  [cleanup-audit-2026-10.md](cleanup-audit-2026-10.md).

- **Needs Ian (real Anki + phone):** run `scripts/install-dev.sh` as ian, then in Anki: add a
  vocab, cloze and mcCloze card with audio on; delete a field from an anki-defs note type and
  add a card (field comes back, templates untouched); run the template update (schema prompt
  only then); with TTS slowed, Anki's UI stays responsive. On the phone: look for layout shift
  in CardPreview states and the photo ExtractStep chips; two concurrent chat lookups each show
  their own dots.

- **Graded reader Phase 1: built (2026-10-17), needs a real try-out.** Story panel in the Reader
  (length, comprehension target, topic, must-use words), the Text library, per-paragraph audio,
  both backends (add-on comprehensibility now works too). Needs: a few real stories in bn and
  es (does the 90% target hold?), the add-on `known_words` SQL path in real Anki. Open idea:
  a `style` input and "planned vs unplanned new words". See [graded-reader.md](graded-reader.md).

- **Phone smoke test over Tailscale**, plus a cloze card added end-to-end. The phone is not in
  the tailnet yet, so the phone pass waits on that. See
  [architecture-overhaul.md](architecture-overhaul.md) "Overall status".

Other open items are in [next-steps.md](next-steps.md).

### Recently shipped (needs QA)

- **One implementation for both servers (2026-10-25)**: `AnkiEngine` over thin transports
  (fixes "already in Anki" missing words from sibling decks/subdecks and `<root deck>`-named
  fields in the add-on), one Bottle app, one `SettingsService`. Phone header shows today's
  spend. Comprehensibility handles long passages (chunked, ≤750 new words per check). Needs:
  `scripts/install-dev.sh`, restart Anki, tap আর / ঝোলা in the Reader.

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
3. ~~Per-message streaming indicator~~ — done: per-message `streamingIds` in the chat store.
4. **TTS follow-ups** — Kurmanji / MMS-TTS **deferred indefinitely** (Ian, 2026-10-17: focus on the languages already supported). The shared audio-generator DRY item is covered by `note_type_sync.prepare_card`. See [tts-followups.md](tts-followups.md).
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
| Tests                                               | 360/132/25 | python-server pytest (360) + vitest (132 client) + add-on pytest (25)                                                                                                                |
| CI                                                  | Working    | `.github/workflows/ci.yml`                                                                                                                                                           |
| Docs site (`docs/`)                                 | Updated    | Tailscale docs rewritten with addon support + Chrome HTTP flag                                                                                                                       |

## Detailed plans

| Doc                                                                      | What it covers                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            |
| ------------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [architecture-overhaul.md](architecture-overhaul.md)                     | **Merged to `main` 2026-10-15** (not pushed to origin). All phases (0–4) were built on `overhaul/openrouter-2026-10`. Smoke test partial: desktop and Anki add-on pass; phone over Tailscale and a cloze card end-to-end still open. See its "Overall status" and "Open items". Structural fix for the 2026-10-11 audit: OpenRouter-only transport + metered gateway, model registry, Tailscale-safe auth, cancellation, contract-as-code, prompt engine.                                                                                                                                                 |
| [pdf-to-cards.md](pdf-to-cards.md)                                       | Cards from textbook PDFs via pdfjs + LLM scout. Chapter picker, phrase support, y-coord fix.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| [photo-cloze.md](photo-cloze.md)                                         | Cloze cards from textbook exercises — implemented (two-stage pipeline + review UI)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| [android-popup-lookup.md](android-popup-lookup.md)                       | Android: select text in any app, choose "Defs", look it up in a floating window and add the card (built 2026-12-12, emulator-checked; not yet on the Pixel)                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| [photo-cloze-integration-handoff.md](photo-cloze-integration-handoff.md) | Photo cloze: integration handoff doc (backend + UI both done)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| [mcp-agent-cards.md](mcp-agent-cards.md)                                 | MCP agent for flashcard generation — design proposal                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| [reader-mode.md](reader-mode.md)                                         | Reader mode (tap-to-define): pasted text v1, phrase select v2, OCR v3                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| [reader-translation-mode.md](reader-translation-mode.md)                 | Reader add-on: natural side-by-side English translation per sentence (design only)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| [addon-testing-session.md](addon-testing-session.md)                     | Full log of addon e2e test session                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| [settings-cleanup.md](settings-cleanup.md)                               | Settings simplification. **Shipped 2026-10-15, needs QA**                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| [card-decks.md](card-decks.md)                                           | A Chat deck and a Reader deck per language; Reader cards tagged `reader` + `text::<slug>`; known words from every deck of the language (Ian, 2026-11-14). **Built (2026-11-14), needs QA on a phone and real Anki**                                                                                                                                                                                                                                                                                                                                                                                       |
| [app-modes.md](app-modes.md)                                             | Two modes, Chat and Reader: photo and PDF become Reader sources, then Read it or Make cards (Ian, 2026-11-14; replaces Chat/Reader/Bulk). **Phases 1-4 and "One data type: Text" built (2026-11-14, needs QA on a phone)**; remaining: cards from a scanned PDF, persisting card results, where cards go (deck + tags)                                                                                                                                                                                                                                                                                    |
| [reader-sources-and-books.md](reader-sources-and-books.md)               | Usage notes 2026-10-25: phone "Hold" translation mode + swipe (next), books (text-only pages), Reader input from a link or PDF. **Decided, not built**                                                                                                                                                                                                                                                                                                                                                                                                                                                    |
| [android-app.md](android-app.md)                                         | Android app: native Kotlin backend (Ktor) + WebView + AnkiDroid ContentProvider; anti-drift fixtures shared with Python. **Phase 0′, D, Phase 1 done (M16 passed 2026-12-05; on the Pixel 2026-12-12), route parity reached and frozen (2026-12-05)**; every Phase 2 area is ported; paid emulator checks passed, background work (area 9) and the release build (area 11) done (2026-12-05); the signed release runs on Ian's Pixel (2026-12-12); free on-device speech done (2026-12-12); the select-text popup built (2026-12-12, emulator); next: its Pixel install, then the voice menu and app icon |
| [graded-reader.md](graded-reader.md)                                     | Graded reader: generated stories from known vocabulary. **Known/new decided by code: merged (`276365e`, 2026-10-17)**; next: Ian's 3-vs-3 story comparison (old sample vs full list)                                                                                                                                                                                                                                                                                                                                                                                                                      |
| [cleanup-audit-2026-10.md](cleanup-audit-2026-10.md)                     | Prioritized cleanups outside settings (audit 2026-10-15)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| [next-steps.md](next-steps.md)                                           | Full feature list with details                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            |
| [cloze-research-prompt.md](cloze-research-prompt.md)                     | Cloze card research (mostly done)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| [tts-followups.md](tts-followups.md)                                     | Deferred work from the multi-provider TTS landing (DRY + MMS impl + kurdishtts verification)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |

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
- Both servers run ONE implementation: `web_app.build_app` (the app), `anki_engine.AnkiEngine`
  (Anki logic) and `settings_core.SettingsService` (settings). Platform code is I/O only
  (`AnkiTransport`, `SettingsStore`); `test_thin_adapters.py` enforces it.
- Subproject plans: `client/PLANNING/`, `shared/PLANNING/`
