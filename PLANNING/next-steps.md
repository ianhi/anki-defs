# Next Steps

## High Priority

### Handoff 2026-10-26 (evening) — start here

Shipped this session (`064766e`..`7caedcf`, on `main`, **not pushed**; pushing needs Ian's
go-ahead), all from Ian's phone use:

- Reader on phones: Hold mode (hold anywhere 400ms reveals all English), Side mode as a
  finger-following pager with sentence rows aligned, pinch to resize text, swipe the lookup
  sheet down to an island, one-time "tap a word" hint, reliable word taps.
- Every screen is a URL (`lib/router.ts`): phone/browser Back = in-app Back (up one level);
  one top-left Back bar (`ScreenBar`). Phone header hides on scroll down.
- Settings: fixed-height modal, less repeated text, refetch when a tab comes back (a phone tab
  showed stale settings), "No OpenRouter key" banner + startup log warning.
- Secrets: add-on `_vendor/` built for Anki's Python (keyring works in Anki now); a save no
  longer drops a stored secret the keyring lacks; startup moves store secrets into the keyring.
- Live model prices from OpenRouter (`GET /api/models/prices`).
- Dev loop: `npm run dev:addon` (client rebuild on save, `anki-addon/web` links to
  `client/dist`) + `scripts/addon-reload.sh` (Python hot reload). No reinstall needed.

Waiting on Ian:

- **Re-enter the OpenRouter key** (Settings → AI & Audio). It was lost on 2026-10-26 (see
  item 3); until then every AI feature fails and the banner shows.
- **Google TTS key**: one sits in the add-on backup
  `user_files/backups/pre-settings-v2-20261015-224728/settings.json`; Ian decides whether to
  put it into the keyring (never print it).
- **Phone try-out** of everything above; it was only unit-tested and checked by build.

Open, in order:

0. **Trim long example sentences for cards** (Ian, 2026-10-26, high priority): the card's
   lookup returns a shortened target-language sentence when the source sentence is long, plus
   a manual trim in `CardPreview`. Up to $0.20 of AI calls allowed for experiments; the UI
   must show clearly when a sentence was shortened and keep the full original visible
   (Ian: maybe two cards, swipe between them on a phone). **Built 2026-10-26**: server
   shortening, the Original/Shortened boxes and "Shorten again"; needs Ian's phone try-out. See
   [card-sentence-trim.md](card-sentence-trim.md).
   0a. **Prompt caching** (2026-10-26): nothing ever cached before. Gemini 3.8 Flash caches only
   above 4,096 prompt tokens, and through OpenRouter only with an explicit `cache_control`
   breakpoint (now on every system prompt; `cachedInputTokens` is recorded per call and shown
   in the header popover). Measured on a 5.5k-token lookup prompt over 10 minutes: a cache
   write and a hit each cost $0.0010-0.0012 (uncached: $0.0047); the cache lives 5 minutes and
   the next call rewrites it at the same price. Today's 1.7k-token lookup ($0.00185) is below
   the minimum. **Next:** grow the lookup prompt past 4,096 tokens with useful content (worked
   Bangla examples, the confusable spellings the "did you mean" chips need, shortening
   examples): ~40% cheaper per lookup, cold or warm. Ian judges the quality on real sentences
   (Ian, 2026-10-26: keep Gemini 3.8 Flash for quality, make it cheaper).
   0b. **Reading statistics** (Ian, 2026-10-26, for fun): words looked up, words read (active
   reading or "Mark as read", not just scrolling), time read, over time. See
   [reading-stats.md](reading-stats.md).
1. **Card flow steps as routes**: the photo/PDF card flows' inner steps (extract → review) still
   have their own in-flow "Back" buttons and are not URLs, so the phone Back leaves the whole
   flow. Make the steps routes or rename those buttons (e.g. "← Edit transcription").
2. **Verify in real Anki** (needs Ian): restart Anki, then in the Reader tap আর
   (`Bangla::beginners bangla::Vocab`) and ঝোলা (`Bangla::Immersion::shera-satyjit`) with deck
   `Bangla::Immersion`: both must show "already in Anki". Also run a >150-word passage through
   "Highlight unknown".
3. **Keyring secrets — key lost 2026-10-26, fixed.** Once the keyring loaded in Anki (the
   `_vendor/` Python-version fix), the next settings save (a model change) went through
   `_stored_without_secrets`, which dropped every secret kept in the store whether or not the
   keyring had it: the add-on lost its OpenRouter key, API token and Google TTS key (no backup
   held the OpenRouter key; Ian re-enters it). Now a store secret is dropped only once the
   keyring reads back the same value, and startup moves store secrets into the keyring
   (`SettingsService.move_store_secrets_to_keyring`). A different keyring value wins on read
   and the store copy is kept. Still open: `~/.config/anki-defs/settings.json` holds the
   KurdishTTS key and an older API token (moved or kept by the next python-server start). A
   `.ankiaddon` built on Linux only carries Linux wheels for one Python version.
4. **Add-on frontend reload: done 2026-10-26.** `anki-addon/web` is a link to `client/dist`
   (`install-dev.sh`); `npm run dev:addon` rebuilds on save, so a page refresh in Anki or on
   the phone shows client changes with no reinstall. Python: `scripts/addon-reload.sh`.
   `build-addon.sh` still replaces it with a copy (rerun `install-dev.sh` after packaging).
5. **Add-on `_services/` per-file symlinks** are themselves a manual-sync point: a new shared
   module needs `install-dev.sh` (or a test run, whose conftest re-links) before the installed
   add-on can import it. Consider one directory symlink, which needs `settings.py` to stop being
   swapped per platform (e.g. the store registered at startup).
6. **Books**, then **link/PDF import** — decided, see the plan §2–3.

### Recording `durationMs` accepts non-ASCII digits (low)

`routes/texts.py` checks a recording's `durationMs` with `str.isdigit()`, which accepts digits
such as `²` that `int()` then rejects (a 500 instead of a 400). Kotlin accepts ASCII digits only.
Fix in Python (`isdecimal()` or ASCII check) with a scenario step, both backends (found by R2,
2026-12-04).

### Finish the architecture overhaul smoke test

- The overhaul (phases 0–4) is merged to `main` as of 2026-10-15, not yet pushed
  to origin. Pushing `main` needs Ian's go-ahead.
- Done: desktop web app (localhost:5173) and the Anki add-on inside real Anki
  (definitions, TTS, hot reload).
- Phone over Tailscale works (Ian uses it daily, 2026-10-26). Still open: adding a cloze card
  end-to-end.
- Other open items are listed under "Open items" in
  [architecture-overhaul.md](architecture-overhaul.md).

### Live model prices — done 2026-10-26

Picker labels and cost estimates use OpenRouter's current list prices
(`GET /api/models/prices`; the server refetches `/api/v1/models` when its copy is an hour old,
the client asks at startup and hourly; no background job). Recorded costs were already exact
(`usage.cost`). TTS stays on list prices in `shared/data/tts-models.json`: OpenRouter's model
list doesn't include the TTS models.

### Cost-tracking gap for ad-hoc tests

- TTS cost reconciled 2026-10-15: the per-character list price matched OpenRouter's billed cost exactly on 2026-10-15 (Eleven v4 406 chars = $0.0162, v4 Turbo 373 chars = $0.00746, v3, Grok), so the app's TTS cost is accurate even though OpenRouter reports none per request.
- Test scripts that call OpenRouter directly bypass the gateway and never reach Usage
  (about $0.03 of TTS samples on 2026-10-15). Route future model/voice tests through
  `services/gateway.py`.
- The OpenRouter account also billed an unrelated model (`Jev 1.14`, typesafe) that
  anki-defs never calls: something else shares the account.

### Test and polish Anki add-on

- Both backends run the same app, Anki engine and settings service (2026-10-25). Verified inside real Anki on 2026-10-15 (before that unification):
  definitions, TTS, hot reload.
- Not recorded as verified yet: search, deletion, settings/keyring, and a
  cloze card end-to-end (run `install-dev.sh` as ian, restart Anki, test).
- Rebuild frontend into addon after all recent UI changes

### Ambiguous-misspelling "did you mean"

- Shipped: prompts (`single-word`, `focused-words`) return `spellingCandidates` instead of guessing;
  `not_found` carries `spellingSuggestion`; chat shows tappable chips. Unit-tested with mocked AI
  only.
- Open: the chips have never triggered in four real tests. The model confidently auto-corrected
  `প্ররিখা` to `পরিখা`. Next step: add a native-speaker confusable example to
  `shared/languages/bn-IN.json`. Still TODO: es-MX / ta-IN / kmr real-model checks, and the same
  treatment for `sentence-translate` mode.

### Voice pool blind test (TTS)

- Only the voice "sarah" has been heard in Bengali. A voice blind test is pending.

### Reader mode (tap-to-define)

- V1 shipped (pasted text) — see [reader-mode.md](reader-mode.md).
  `client/src/components/Reader.tsx` + `client/src/lib/tokenize.ts`,
  desktop sidebar / mobile bottom sheet, always-mounted definition panel,
  abort-on-new-tap, added-word dotted underline from `useSessionCards`,
  retry-with-context via `CardPreview`. No backend changes. Needs human
  visual QA.
- Remaining: v2 phrase selection (long-press/drag-select), v3 OCR /
  image ingestion feeds the reader.

### Language-agnostic prompts — Phase 2 DONE, Phase 3 remaining

- Phase 2 DONE: All prompt templates parameterized with `{{targetLanguage}}`, `{{languageRules}}`, etc.
  Bangla-specific content extracted to `shared/languages/bn.json`. Prompts load language
  at startup from `targetLanguage` setting (default `"bn"`).
- Remaining: add language files for other languages, update client to show language picker,
  rename `banglaDefinition` field in data layer (session DB, card_extraction, types).

## Medium Priority

### Unmarked sentence mode (auto-detect unknown words)

- Paste a sentence → auto-detect which words are NOT in Anki
- Tokenize, lemmatize, batch-check Anki, filter to unknown
- Different from sentence translation — this generates cards for unknown words

### Per-message streaming indicator

- DONE: the chat store tracks `streamingIds` (per assistant message) with one AbortController
  per message; MessageList shows the indicator for every message in the set. Finishing or
  aborting one stream no longer touches another's indicator.

## Lower Priority

### Card-building quirks found by the conformance fixtures (2026-11-30)

Both are pinned as current behavior in `shared/conformance/`; fixing one means changing the
fixture and both backends together.

- `note_types.cloze_text`: in `**a*b** **c**` (a single `*` inside model-bolded text), the
  `[^*]+` regex blanks the space between the spans (`**a*b{{c1:: }}c**`).
- `card_extraction.inject_textbook_definitions`: a card with an empty `word` takes the first
  textbook definition (`""` is a substring of every word).

### Breaker status gaps found by the D3d timelines (2026-11-30)

- `ai_circuit.status()` reports `open`/`latched` for the AI meter only. A latched TTS character
  budget or a tripped TTS window shows `open: false`, so the breaker banner never shows it; the
  user only sees 429s from TTS calls.
- `seed()` puts restored hourly calls into `plan_calls`, so after a restart the status's
  `plan.used` can exceed `plan.limit` (e.g. 400/300). Cosmetic, but it misleads the Usage view.
- The TTS character limit is `int(4.0 / 4e-5)` = 99,999 (float truncation), not 100,000.

### Guard and redaction quirks found by the D3e fixtures (2026-12-01)

Pinned as current behavior in `shared/conformance/{log_redaction,request_guard,settings_base}/`.

- `log_redaction.redact` misses a bare `Bearer <token>` outside an `Authorization:` header and
  an `?apikey=` query parameter; after `?key=` it also swallows a following `)`.
- `request_guard.is_tailscale_ip` ignores the IPv6 Tailscale range (`fd7a:115c:a1e0::/48`). It
  fails closed: such a peer is asked for the token.
- `settings_base.clamp_story_pct(1e400)` raises `OverflowError` (JSON can't send infinity, so
  only a hand-edited settings file reaches it).

### Reader/TTS quirks found by the D3f fixtures (2026-12-01)

Pinned in `shared/conformance/{_helpers,graded_story,tts}/`.

- `_helpers.strip_article` (photo routes) reads only the first 20 `skipParticles` entries, so
  later Spanish particles (`desde`, …) are never stripped; a compound particle (Kurmanji
  `ji bo`) loses only its first word.
- `graded_story.split_paragraph` cuts an overlong sentence only at an ASCII space, never at
  NBSP or other Unicode spaces.
- `tts.spoken_text` has the same stray-`*` bold-matching quirk as `note_types.cloze_text`:
  `**a*b** and **good**` speaks as `**a*b and good**`.

### Quirks found by the Kotlin Phase 1 ports (2026-12-01)

Fixed in both backends this session: an unknown bare language code is unknown
(`known_language`); a `null` in a settings update means unchanged; a non-string field in a
model reply reads as absent (cards). Still open, low priority (each fix changes Python, a
fixture and Kotlin together):

- History search: `%` and `_` in the query act as `LIKE` wildcards (needs `ESCAPE`).
- `models.json`: a duplicate model id silently keeps the last one; it should be an error.
  Python skips a malformed language file with a log line; Kotlin fails at startup.
- `DEFAULT_LANGUAGE_CODE = "bn-IN"` is a literal in Python, the client and Kotlin: move it to
  `shared/data`. Gateway constants (default max tokens 4096/16384, price max age 1 h, price retry
  5 min, HTTP timeouts 60/120/15 s) are literals in both backends: same.
- A provider reply that was billed but failed to parse records no usage row (both backends).
  An unpriced row would be more honest; decide with Ian.
- Python's gateway checks the API key and a vision call's image after the breaker (a refused
  call spends a breaker slot); Kotlin checks them first. Move Python's checks before the breaker.
- `has_new_secrets` serves only the keyring-consent 409 (desktop); fine to keep.
- `normalize_languages` accepts malformed entries (numeric codes, non-object `tts`); Kotlin
  reads them leniently at the edge to match. Rejecting them on save would be simpler.
- `json.loads` accepts `NaN`/`Infinity`; Kotlin's parser rejects them (a heal call in Kotlin
  where Python parses). Not covered by a fixture.
- Routes (M11–M13): a request body field of the wrong type is a 400 in Kotlin where Python
  coerces or 500s; SSE frames are compact JSON (Python: `", "` separators, ASCII-escaped); the
  Kotlin heartbeat fires every 10 s, Python's only after 10 s of silence. Harmless to the client.
- The JSON heal call ignores a request's `model` override and uses the configured model, in both
  backends; an override with JSON support could heal on a model without it. Likely accidental.
- `relemmatize` parses the reply with plain `json.loads`: a fenced reply falls back to
  `{lemma: word}`. Stripping fences (`parse_json_response`) would be better, in both backends.
- `_ttsEffective` is `{}` on Android until TTS is ported (the client falls back to browser speech).

### Duplicate check finds inflected forms (done 2026-12-05)

`AnkiEngine.search_word` (both backends) also matches a cached lemma or an inflectional-suffix
stem of the word (`বইগুলো` is a duplicate of `বই`); derived words stay separate. It reads the
whole-deck word cache, so it works once the status poll has filled it. Kotlin ported `Matcher`
and the cached-lemma read for it; `classify`, `new_words` and the lemmatize paths remain.

### Headword field per note type (custom note types)

- The existing-word search (duplicate check, known words) only reads the fields `Word`, `Front`
  and the root-deck name (`headwords.headword_fields`). A custom note type whose headword field
  has another name is invisible to it.
- Idea: a settings picker, per note type, for the headword field. `GET /api/anki/models` and
  `/api/anki/models/:name/fields` (kept for this, no caller yet) would feed it. Both backends
  (see CLAUDE.md "Two backends, one spec").

### Desktop ↔ phone data sync (long-term want, not a need)

- The Android app keeps its own Texts, history and usage (`PLANNING/android-app.md`, question 10).
- Ian would like them synced eventually. Low priority: never let it shape or delay the Android
  work.

### Gemini grounding with web search

- `google_search` tool for grounded responses
- $35/1K grounded requests — opt-in only

### Bangla disambiguation support

- `eng-disambig` and `bangla-disambig` fields for homonyms

## Recently Completed

- **Header spend total covers every paid call (2026-12-05, client)**: one mechanism in
  `client/src/lib/api/core.ts` replaces the per-caller `notifyUsageChanged()` calls — `streamSSE`
  fires the usage-changed event when a stream ends for any reason (done, error, abort; a failed
  stream may still have spent), and `paidRequest` wraps every paid non-stream call (distractors,
  relemmatize, shorten, translate passage, PDF scout, photo extract/cloze, title suggestion,
  template merge, note creation, TTS speak), settling even on failure. Estimate-only and
  planned-calls requests stay free and unmarked. Found on the emulator: comprehensibility checks,
  photo/PDF calls, Reader word lookups, relemmatize, translate and template merge left the
  header's total stale and too low until some other call refreshed it. `useChat`'s optimistic
  `addUsage` stays (the refetch replaces totals wholesale, so nothing double counts).

- **Concurrency (2026-11-30)**: one SQLite connection per thread; Text files saved under the store
  lock with the rows that name them; check-then-write under the lock; read jobs never pay twice for
  a page nor land on a retaken photo; translations tagged with the revision translated (409 when
  stale); settings reads/writes under one lock with an atomic file write; client caches ignore late
  replies; each request reads one snapshot of the prompt and language files (`shared_files`), so a
  dev reload never reaches a request already running. Cleanup: ESLint `no-undef` off for TS (tsc checks names; no hand-kept globals list);
  session routes rely on the shared error plugin; dead `reader_deck`, `planned_calls`,
  `pdfFileHash`, `ReadPagesEstimate` removed.

- Architecture overhaul merged to `main` (2026-10-15): OpenRouter-only transport, model registry,
  Tailscale-safe request guard, cancellation, contract-as-code, prompt engine, work plans
- OpenRouter TTS provider (2026-10-15): default `elevenlabs/eleven-v4-turbo`, chosen by a blind
  test with a native Bengali speaker; per-note voice pool; `ttsDefaultProvider` (default
  `openrouter`) with server-resolved `_ttsEffective`; TTS settings on the AI tab with per-voice preview
- Chat speaker button plays server audio via `POST /api/tts/speak`, reusing the disk cache at card creation
- Header usage shows today plus lifetime, covering AI and TTS
- Per-model `reasoning` in `shared/data/models.json`; Gemini 3.8 Flash runs at low effort, cutting
  a single-word definition from $0.003–0.016 to about $0.0011
- Default text model `google/gemini-3.8-flash`
- "Did you mean" spelling chips for ambiguous misspellings (`spellingCandidates`)
- Add-on dev hot reload (`scripts/addon-reload.sh`); add-on logs go to `anki-addon/user_files/anki_defs.log`

- Embedded TTS audio in cards (Google Cloud TTS, opt-in `ttsEnabled` setting,
  shared between python-server and addon, MP3 for universal Anki client support)
- Cloze card support (types, settings, UI checkboxes, distractor backend)
- TTS with voice picker (browser SpeechSynthesis, bn-IN)
- Theming (light/dark/system toggle, soft dark palette)
- Layout shift fixes (pre-read state, useLayoutEffect, fixed header)
- Onboarding flow (3-step wizard)
- Error messages in assistant bubbles
- Settings modal with tabs
- Structured logging (Python + frontend)
- Settings unification (shared settings_base.py)
- Duplicate card fix (allowDuplicate: true)
- Tap example sentence to populate input
- Input draft persistence
- Sentence translation mode (replaced sentence-blocked with sentence-translate)
- Removed dead ErrorModal code (component + hook were never wired up)
- Language-agnostic prompts: composable language files + parameterized templates
- Per-deck language picker with subdeck inheritance and custom language support
- Bottle migration: replaced FastAPI (python-server) and hand-rolled HTTP (addon) with Bottle WSGI
- Addon threading: `@main_thread` decorator for safe collection access from Bottle threads
- Config dir renamed `bangla-anki` → `anki-defs` with auto-migration on startup
- Onboarding flag moved from localStorage to server-side `onboardingComplete` setting
