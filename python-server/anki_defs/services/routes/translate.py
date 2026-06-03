"""Translate routes — batched natural-English translation for Reader mode."""

from __future__ import annotations

import json
import logging
from typing import Any

import httpx
from bottle import request, response

from .. import ai
from ._helpers import format_http_error

log = logging.getLogger(__name__)


def register(app: Any) -> None:
    @app.post("/api/translate/passage")
    def translate_passage() -> dict[str, Any]:
        body = request.json or {}
        sentences = body.get("sentences")
        passage: str = body.get("passage", "")
        language_code: str | None = body.get("language")

        if not isinstance(sentences, list) or not sentences:
            response.status = 400
            return {"error": "sentences (non-empty list) is required"}
        if not all(isinstance(s, str) for s in sentences):
            response.status = 400
            return {"error": "every sentence must be a string"}
        if len(sentences) > 50:
            # Cap batch size — keeps prompt cost bounded and quality high.
            response.status = 400
            return {
                "error": f"too many sentences (got {len(sentences)}, max 50)"
            }

        # Resolve language. Falls back to default deck's language if unset.
        language = (
            ai.get_language_by_code(language_code)
            if language_code
            else None
        )

        try:
            system_prompt, user_message = ai.get_translate_passage_prompt(
                sentences=sentences,
                passage=passage or "\n".join(sentences),
                language=language,
            )
            result = ai.get_json_completion(system_prompt, user_message)
            raw_response = result.get("text", "")
            usage = result.get("usage")

            try:
                parsed = ai.parse_json_response(raw_response)
            except (json.JSONDecodeError, ValueError) as e:
                log.error("translate_passage: failed to parse AI response: %s", e)
                response.status = 502
                return {"error": "AI returned malformed JSON"}

            translations = parsed.get("translations") if isinstance(parsed, dict) else None
            if not isinstance(translations, list):
                log.error(
                    "translate_passage: AI response missing 'translations' list: %r",
                    parsed,
                )
                response.status = 502
                return {"error": "AI response missing translations list"}

            # Coerce all entries to strings. Pad or truncate to match input
            # length so the client can blindly index by sentenceIndex.
            translations = [str(t) if t is not None else "" for t in translations]
            if len(translations) < len(sentences):
                translations.extend([""] * (len(sentences) - len(translations)))
            elif len(translations) > len(sentences):
                translations = translations[: len(sentences)]

            return {"translations": translations, "usage": usage}
        except httpx.HTTPError as e:
            log.error("translate_passage HTTP error: %s", e)
            response.status = 502
            return {"error": format_http_error(e)}
        except (RuntimeError, ValueError, OSError) as e:
            log.error("translate_passage failed: %s", e, exc_info=True)
            response.status = 500
            return {"error": str(e)}
