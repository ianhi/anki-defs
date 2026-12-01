"""Anki routes — deck/model/note CRUD operations."""

from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Iterator
from typing import Any, cast
from urllib.parse import unquote

import httpx
from bottle import request, response

from .. import ai, known_check, language_resolver, lemma_index
from ..anki_engine import NoteNotDeletable, NoteNotFound
from ..headwords import normalize_word
from ..note_types import CardType, all_card_types, cloze_text
from ..settings import get_settings
from ._helpers import format_http_error, sse_event, sse_stream
from ._limits import MAX_COMPREHENSIBILITY_FORMS, MAX_TEMPLATE_CHARS, too_large
from ._protocol import AnkiBackend, WordCacheBackend

log = logging.getLogger(__name__)


def register(app: Any, anki: AnkiBackend, word_cache: WordCacheBackend | None = None) -> None:
    @app.get("/api/anki/decks")
    def get_decks() -> dict:
        try:
            return {"decks": anki.get_decks()}
        except (RuntimeError, ValueError) as e:
            log.error("Error fetching decks: %s", e)
            response.status = 500
            return {"error": str(e)}

    @app.get("/api/anki/models")
    def get_models() -> dict:
        try:
            return {"models": anki.get_models()}
        except (RuntimeError, ValueError) as e:
            log.error("Error fetching models: %s", e)
            response.status = 500
            return {"error": str(e)}

    @app.get("/api/anki/models/<name>/fields")
    def get_model_fields(name: str) -> dict:
        name = unquote(name)
        try:
            return {"fields": anki.get_model_fields(name)}
        except ValueError as e:
            response.status = 400
            return {"error": str(e)}
        except RuntimeError as e:
            log.error("Error fetching model fields: %s", e)
            response.status = 500
            return {"error": str(e)}

    @app.post("/api/anki/search")
    def search_notes() -> dict:
        body = request.json or {}
        query = body.get("query", "")
        if not query:
            response.status = 400
            return {"error": "Query is required"}
        try:
            return {"notes": anki.search_notes(query)}
        except (RuntimeError, ValueError) as e:
            log.error("Error searching notes: %s", e)
            response.status = 500
            return {"error": str(e)}

    @app.post("/api/anki/notes")
    def create_note() -> dict:
        body = request.json or {}
        deck = body.get("deck", "")
        card_type = body.get("cardType", "vocab")
        word = body.get("word", "")

        if not deck:
            response.status = 400
            return {"error": "deck is required"}
        if card_type not in all_card_types():
            response.status = 400
            return {"error": f"Invalid cardType: {card_type}"}
        ct = cast(CardType, card_type)
        if not word and ct == "vocab":
            response.status = 400
            return {"error": "word is required for vocab cards"}
        definition = body.get("definition", "")
        example = body.get("example", "")
        if ct == "mcCloze" and not (word and definition and example):
            response.status = 400
            return {"error": "word, definition and example are required for mcCloze cards"}

        try:
            if not body.get("approveMigration"):
                pending = anki.check_migrations_for_deck(deck, [ct])
                if pending:
                    response.status = 409
                    return {"migrationRequired": True, "migrations": pending}

            if ct != "vocab":
                # Refuse a sentence with nothing to blank out before paying
                # for distractors (ValueError -> 400 below).
                cloze_text(word, example)

            # A multiple-choice card needs its wrong options before the note
            # exists: one metered AI call per card, made here (not in the
            # backend, whose collection access runs on Anki's main thread).
            distractors: list[dict[str, str]] | None = None
            if ct == "mcCloze":
                try:
                    distractors = ai.generate_distractors(
                        word, example, definition, language_resolver.get_language_for_deck(deck)
                    )
                except httpx.HTTPError as e:
                    log.error("Error generating distractors: %s", e)
                    response.status = 502
                    return {"error": format_http_error(e)}
                except ValueError as e:
                    log.error("Error generating distractors: %s", e)
                    response.status = 502
                    return {"error": f"Could not generate distractors: {e}"}

            note_id, model_name = anki.create_card(
                deck=deck,
                card_type=ct,
                word=word,
                definition=definition,
                native_definition=body.get("nativeDefinition", ""),
                example=example,
                translation=body.get("translation", ""),
                vocab_templates=body.get("vocabTemplates"),
                tags=body.get("tags"),
                distractors=distractors,
            )
            return {"noteId": note_id, "modelName": model_name}
        except ValueError as e:
            response.status = 400
            return {"error": str(e)}
        except RuntimeError as e:
            log.error("Error creating note: %s", e)
            response.status = 500
            return {"error": str(e)}

    @app.get("/api/anki/notes/<note_id:int>")
    def get_note(note_id: int) -> dict:
        try:
            note = anki.get_note(note_id)
            if note is None:
                response.status = 404
                return {"error": "Note not found"}
            return {"note": note}
        except (RuntimeError, ValueError) as e:
            log.error("Error fetching note: %s", e)
            response.status = 500
            return {"error": str(e)}

    @app.delete("/api/anki/notes/<note_id:int>")
    def delete_note(note_id: int) -> dict:
        try:
            anki.delete_note(note_id)
            return {"success": True}
        except NoteNotFound:
            response.status = 404
            return {"error": "Note not found"}
        except NoteNotDeletable as e:
            response.status = 403
            return {"error": str(e)}
        except (RuntimeError, ValueError) as e:
            log.error("Error deleting note: %s", e)
            response.status = 500
            return {"error": str(e)}

    @app.post("/api/anki/sync")
    def sync_anki() -> dict:
        try:
            anki.sync()
            return {"success": True}
        except (RuntimeError, ValueError) as e:
            log.error("Error syncing Anki: %s", e)
            response.status = 500
            return {"error": str(e)}

    @app.get("/api/anki/status")
    def get_status() -> dict:
        return anki.get_status()

    @app.get("/api/anki/languages")
    def get_languages() -> dict:
        return {"languages": language_resolver.get_available_languages()}

    @app.get("/api/anki/health-check")
    def health_check() -> dict:
        settings = get_settings()
        prefix = settings.get("noteTypePrefix", "anki-defs")
        try:
            issues = anki.check_template_versions(prefix)
            return {"issues": issues}
        except (RuntimeError, ValueError) as e:
            log.error("Health check error: %s", e)
            response.status = 500
            return {"error": str(e)}

    @app.post("/api/anki/update-templates")
    def update_templates() -> dict:
        body = request.json or {}
        model_name = body.get("modelName", "")
        if not model_name:
            response.status = 400
            return {"error": "modelName is required"}

        # Optional: user-edited template overrides
        # {templateName: {front: str, back: str}}
        template_overrides = body.get("templates")
        css_override = body.get("css")

        settings = get_settings()
        prefix = settings.get("noteTypePrefix", "anki-defs")
        try:
            result = anki.update_model_templates(
                model_name,
                prefix,
                template_overrides,
                css_override,
            )
            return result
        except ValueError as e:
            response.status = 400
            return {"error": str(e)}
        except RuntimeError as e:
            log.error("Error updating templates: %s", e)
            response.status = 500
            return {"error": str(e)}

    @app.post("/api/anki/merge-templates")
    def merge_templates() -> dict:
        """Use AI to merge user-customized templates with the latest version."""
        body = request.json or {}
        current = body.get("current", "")
        proposed = body.get("proposed", "")
        if not current or not proposed:
            response.status = 400
            return {"error": "current and proposed are required"}
        for name, value in (("current", current), ("proposed", proposed)):
            if not isinstance(value, str) or len(value) > MAX_TEMPLATE_CHARS:
                response.status = 400
                size = len(value) if isinstance(value, str) else 0
                return too_large(name, size, MAX_TEMPLATE_CHARS)

        try:
            prompt = (
                "Merge these two Anki card templates. Template A is the "
                "user's current version with their customizations (e.g. "
                "specific TTS voices, extra fields). Template B is the "
                "latest official version with new features.\n\n"
                "Produce a single merged template that:\n"
                "1. Preserves ALL user customizations from Template A\n"
                "2. Incorporates ALL new features from Template B\n"
                "3. Keeps the version comment from Template B\n\n"
                "Return ONLY the merged template text, nothing else."
            )
            user_msg = (
                f"Template A (user's current):\n```\n{current}\n```\n\n"
                f"Template B (latest official):\n```\n{proposed}\n```"
            )
            result = ai.get_text_completion(prompt, user_msg, purpose="template-merge")
            merged = result.get("text", "").strip()
            # Strip markdown code fences if the model wraps the output
            if merged.startswith("```") and merged.endswith("```"):
                merged = merged[3:]
                if merged.startswith("html\n"):
                    merged = merged[5:]
                merged = merged[:-3].strip()
            return {"merged": merged}
        except (RuntimeError, ValueError, OSError) as e:
            log.error("Error merging templates: %s", e)
            response.status = 500
            return {"error": str(e)}

    @app.post("/api/anki/comprehensibility")
    def comprehensibility() -> Iterator[str]:
        """SSE-streamed comprehensibility check.

        Emits two progress events so the client can update incrementally:

          - ``cache_check``  fires within ~100ms with cache pre-filter
            results (knownCount-so-far + how many need AI lemmatization).
          - ``ai_lemmatize`` fires when the AI batch returns, with the
            final lemma map + unknown-surface list. Latency of this
            event is the actual AI call duration.
          - ``done`` carries the final result and ends the stream.
          - ``error`` is emitted (and the stream ends) on failure.
        """
        body = request.json or {}
        forms_raw = body.get("forms")
        rq_deck: str | None = body.get("deck")
        # The user approved the AI-call count a deck index build reported earlier.
        confirm_index = body.get("confirmIndexBuild") is True
        # The user's explicit Retry: skips only the failure backoff, never the size gate.
        retry_index = body.get("retryIndexBuild") is True

        forms: list[dict[str, str]] = []
        for entry in forms_raw if isinstance(forms_raw, list) else []:
            if not isinstance(entry, dict):
                continue
            surface = entry.get("surface")
            if not isinstance(surface, str) or not surface:
                continue
            sentence = entry.get("sentence", "")
            if not isinstance(sentence, str):
                sentence = ""
            forms.append({"surface": surface, "sentence": sentence})

        # Optional ``[{word, gloss}]`` (a story's glosses): attached to the new words in the reply.
        glosses: list[dict[str, str]] = []
        glosses_raw = body.get("glosses")
        for entry in glosses_raw if isinstance(glosses_raw, list) else []:
            if (
                isinstance(entry, dict)
                and isinstance(entry.get("word"), str)
                and isinstance(entry.get("gloss"), str)
            ):
                glosses.append({"word": entry["word"], "gloss": entry["gloss"]})
        glosses = glosses[:MAX_COMPREHENSIBILITY_FORMS]

        if not forms:
            response.status = 400
            msg = "forms (non-empty list) is required"
            return iter([sse_event({"type": "error", "data": msg})])
        if len(forms) > MAX_COMPREHENSIBILITY_FORMS:
            response.status = 400
            msg = f"too many forms (got {len(forms)}, max {MAX_COMPREHENSIBILITY_FORMS})"
            return iter([sse_event({"type": "error", "data": msg})])

        if word_cache is None:
            response.status = 501
            return iter(
                [
                    sse_event(
                        {
                            "type": "error",
                            "data": "Comprehensibility is not available in the Anki add-on yet.",
                        }
                    )
                ]
            )

        cache_backend = word_cache  # narrowed for the worker closure
        settings = get_settings()
        target_deck = rq_deck or language_resolver.chat_deck(settings)

        def worker(q: queue.Queue[str | None], cancel: threading.Event) -> None:
            try:
                if cancel.is_set():
                    return
                cache_backend.refresh_for(
                    target_deck,
                    force=confirm_index or retry_index,
                    cancel=cancel,
                    confirm_index=confirm_index,
                    retry_index=retry_index,
                )
                degraded = cache_backend.is_index_degraded(target_deck)
                index_calls = cache_backend.pending_index_calls(target_deck)

                # Known = studied (plus suffix rules and the lemma cache), decided by code.
                language = language_resolver.get_language_for_deck(target_deck)
                code = lemma_index.language_code(language)
                matcher = known_check.matcher_for(
                    cache_backend.studied_words(target_deck, force=confirm_index or retry_index),
                    language,
                )
                # A surface that is a deck word but not studied is new as it stands: it
                # needs no lemmatize call (the whole deck was free to read before too).
                deck_words = {normalize_word(w) for w in cache_backend.cached_words(target_deck)}

                def lemma_for(surface: str) -> str | None:
                    cached = lemma_index.cached_lemma(code, surface)
                    if cached is None and normalize_word(surface) in deck_words:
                        return surface
                    return cached

                by_surface = {entry["surface"]: entry for entry in forms}

                def name_for(surface: str) -> bool:
                    return lemma_index.is_name(code, surface)

                result = known_check.classify(by_surface, matcher, lemma_for, name_for)
                forms_needing_ai = [by_surface[s] for s in result.pending]

                if cancel.is_set():
                    return

                total = len(forms)
                q.put(
                    sse_event(
                        {
                            "type": "cache_check",
                            "data": {
                                "total": total,
                                "cacheKnown": total - len(forms_needing_ai),
                                "needingAi": len(forms_needing_ai),
                                "lemmaIndexDegraded": degraded,
                                # Set only when a deck index build is waiting for the
                                # user to confirm its AI-call count.
                                **({"indexBuildCalls": index_calls} if index_calls else {}),
                            },
                        }
                    )
                )

                known, unknown = dict(result.known), dict(result.unknown)
                names = list(result.names)
                usage: dict[str, Any] | None = None
                if forms_needing_ai and not cancel.is_set():
                    # Reads the language's lemma cache first (already done above, so these
                    # all miss) and persists what the one paid call returns.
                    ai_lemmas, usage = lemma_index.lemmatize(forms_needing_ai, language, cancel)
                    if cancel.is_set():
                        return
                    resolved = known_check.classify(
                        result.pending, matcher, ai_lemmas.get, name_for
                    )
                    known.update(resolved.known)
                    unknown.update(resolved.unknown)
                    names = [*names, *resolved.names]

                unknown_surfaces = [s for s in by_surface if s in unknown]
                lemmas = {**known, **unknown}
                q.put(
                    sse_event(
                        {
                            "type": "done",
                            "data": {
                                "total": total - len(names),
                                "knownCount": total - len(names) - len(unknown_surfaces),
                                "unknownSurfaces": unknown_surfaces,
                                "nameSurfaces": [s for s in by_surface if s in names],
                                "newWords": known_check.new_words(
                                    unknown_surfaces, lemmas, glosses
                                ),
                                "lemmas": lemmas,
                                "usage": usage,
                            },
                        }
                    )
                )
            except httpx.HTTPError as e:
                log.error("comprehensibility HTTP error: %s", e)
                q.put(sse_event({"type": "error", "data": format_http_error(e)}))
            except (RuntimeError, ValueError, OSError) as e:
                log.error("comprehensibility failed: %s", e, exc_info=True)
                q.put(sse_event({"type": "error", "data": str(e)}))

        return sse_stream(response, worker)
