"""Anki routes — deck/model/note CRUD operations."""

from __future__ import annotations

import logging
from typing import Any, cast
from urllib.parse import unquote

import httpx
from bottle import request, response

from .. import ai, anki_connect
from ..note_types import CardType, all_card_types
from ..settings import get_settings
from ._helpers import format_http_error
from ._protocol import AnkiBackend
from .chat import MAX_LEMMA_BATCH, _lemmatize_batch_impl

log = logging.getLogger(__name__)

MAX_COMPREHENSIBILITY_FORMS = MAX_LEMMA_BATCH


def register(app: Any, anki: AnkiBackend) -> None:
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

        try:
            if not body.get("approveMigration"):
                pending = anki.check_migrations_for_deck(deck, [ct])
                if pending:
                    response.status = 409
                    return {"migrationRequired": True, "migrations": pending}

            note_id, model_name = anki.create_card(
                deck=deck,
                card_type=ct,
                word=word,
                definition=body.get("definition", ""),
                native_definition=body.get("nativeDefinition", ""),
                example=body.get("example", ""),
                translation=body.get("translation", ""),
                vocab_templates=body.get("vocabTemplates"),
                tags=body.get("tags"),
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
            note = anki.get_note(note_id)
            if note is None:
                response.status = 404
                return {"error": "Note not found"}
            if "auto-generated" not in note.get("tags", []):
                response.status = 403
                return {"error": "Cannot delete notes not created by this app"}
            anki.delete_note(note_id)
            return {"success": True}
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
        return {"languages": ai.get_available_languages()}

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
                model_name, prefix, template_overrides, css_override,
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
            result = ai.get_text_completion(prompt, user_msg)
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
    def comprehensibility() -> dict:
        """Score what % of a passage's unique surface forms are known.

        Pipeline:
          1. Look up each surface form in the deck's word cache (free).
          2. Surface-form misses → batch-lemmatize via one AI call.
          3. Look up returned lemmas in the cache.
          4. Anything still missing = unknown.

        The ``lemmas`` map is returned so the client can prime its own
        tap-to-define cache (the lookup endpoint pays the same AI cost).
        """
        body = request.json or {}
        forms_raw = body.get("forms")
        rq_deck: str | None = body.get("deck")

        if not isinstance(forms_raw, list) or not forms_raw:
            response.status = 400
            return {"error": "forms (non-empty list) is required"}
        if len(forms_raw) > MAX_COMPREHENSIBILITY_FORMS:
            response.status = 400
            return {
                "error": f"too many forms (got {len(forms_raw)}, max {MAX_COMPREHENSIBILITY_FORMS})"
            }

        forms: list[dict[str, str]] = []
        for entry in forms_raw:
            if not isinstance(entry, dict):
                continue
            surface = entry.get("surface")
            if not isinstance(surface, str) or not surface:
                continue
            sentence = entry.get("sentence", "")
            if not isinstance(sentence, str):
                sentence = ""
            forms.append({"surface": surface, "sentence": sentence})

        if not forms:
            response.status = 400
            return {"error": "no valid surface forms in forms list"}

        try:
            settings = get_settings()
            target_deck = rq_deck or settings.get("defaultDeck", "Bangla")
            cache = anki_connect.get_cached_words(target_deck)

            unknown_surfaces: list[str] = []
            lemmas: dict[str, str] = {}
            usage: dict[str, Any] | None = None

            forms_needing_ai: list[dict[str, str]] = []
            for entry in forms:
                surface = entry["surface"]
                if surface.lower() in cache:
                    lemmas[surface] = surface
                else:
                    forms_needing_ai.append(entry)

            if forms_needing_ai:
                language = ai.get_language_for_deck(target_deck)
                ai_lemmas, usage = _lemmatize_batch_impl(forms_needing_ai, language)
                lemmas.update(ai_lemmas)
                for entry in forms_needing_ai:
                    surface = entry["surface"]
                    lemma = ai_lemmas.get(surface, surface)
                    if lemma.lower() not in cache:
                        unknown_surfaces.append(surface)

            total = len(forms)
            known_count = total - len(unknown_surfaces)
            return {
                "total": total,
                "knownCount": known_count,
                "unknownSurfaces": unknown_surfaces,
                "lemmas": lemmas,
                "usage": usage,
            }
        except httpx.HTTPError as e:
            log.error("comprehensibility HTTP error: %s", e)
            response.status = 502
            return {"error": format_http_error(e)}
        except (RuntimeError, ValueError, OSError) as e:
            log.error("comprehensibility failed: %s", e, exc_info=True)
            response.status = 500
            return {"error": str(e)}
