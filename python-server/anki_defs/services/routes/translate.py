"""Translate routes — batched natural-English translation for Reader mode."""

from __future__ import annotations

import json
import logging
from typing import Any

import httpx
from bottle import request, response

from .. import ai, language_resolver, prompt_builder
from .._utils import UsageAccumulator
from ._helpers import format_http_error, parse_json_with_healing
from ._limits import MAX_TRANSLATE_CHARS, too_large

log = logging.getLogger(__name__)

# Mirrors shared/types.ts MAX_TRANSLATE_BATCH_SENTENCES. Keep in sync.
MAX_BATCH = 50


def register(app: Any) -> None:
    @app.post("/api/translate/passage")
    def translate_passage() -> dict[str, Any]:
        body = request.json or {}
        sentences = body.get("sentences")
        passage: str = body.get("passage", "")
        language_code: str | None = body.get("language")

        if not isinstance(sentences, list) or not sentences or not all(
            isinstance(s, str) for s in sentences
        ):
            response.status = 400
            return {"error": "sentences must be a non-empty list of strings"}
        if len(sentences) > MAX_BATCH:
            response.status = 400
            return {
                "error": f"too many sentences (got {len(sentences)}, max {MAX_BATCH})"
            }

        total_chars = len(passage) + sum(len(s) for s in sentences)
        if total_chars > MAX_TRANSLATE_CHARS:
            response.status = 400
            return too_large("passage and sentences", total_chars, MAX_TRANSLATE_CHARS)

        language = language_resolver.get_language_by_code(language_code) if language_code else None

        try:
            system_prompt, user_message = prompt_builder.get_translate_passage_prompt(
                sentences=sentences,
                passage=passage or "\n".join(sentences),
                language=language,
            )
            result = ai.get_json_completion(
                system_prompt, user_message, purpose="translate-passage"
            )
            raw_response = result.get("text", "")
            acc = UsageAccumulator()
            acc.add(result.get("usage"))

            try:
                parsed = parse_json_with_healing(raw_response, acc.add)
            except (json.JSONDecodeError, ValueError):
                log.error("translate_passage: AI JSON parse failed even after healing")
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

            translations = [str(t) if t is not None else "" for t in translations]
            # Pad/truncate to input length so the client can index by sentenceIndex
            # without bounds checks.
            if len(translations) < len(sentences):
                translations.extend([""] * (len(sentences) - len(translations)))
            elif len(translations) > len(sentences):
                translations = translations[: len(sentences)]

            return {"translations": translations, "usage": acc.total()}
        except httpx.HTTPError as e:
            log.error("translate_passage HTTP error: %s", e)
            response.status = 502
            return {"error": format_http_error(e)}
        except (RuntimeError, ValueError, OSError) as e:
            log.error("translate_passage failed: %s", e, exc_info=True)
            response.status = 500
            return {"error": str(e)}
