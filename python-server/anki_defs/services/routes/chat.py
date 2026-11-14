"""Chat routes — SSE streaming for AI card generation + relemmatize."""

from __future__ import annotations

import json
import logging
import os
import queue
import threading
from collections.abc import Iterator
from typing import Any

import httpx
from bottle import request, response

from .. import ai, card_extraction, language_resolver, prompt_builder
from .._utils import parse_json_response
from ..settings import get_settings
from ._helpers import (
    check_words_parallel,
    format_http_error,
    parse_cards_with_healing,
    sse_event,
    sse_stream,
)
from ._limits import (
    MAX_CHAT_MESSAGE_CHARS,
    MAX_SHORTEN_NOTE_CHARS,
    MAX_SHORTEN_SENTENCE_CHARS,
    too_large,
)
from ._protocol import AnkiBackend

log = logging.getLogger(__name__)

def register(app: Any, anki: AnkiBackend) -> None:
    @app.post("/api/chat/stream")
    def stream() -> Iterator[str]:
        body = request.json or {}
        new_message: str = body.get("newMessage", "")
        deck: str | None = body.get("deck")
        highlighted_words: list[str] | None = body.get("highlightedWords")
        user_context: str | None = body.get("userContext")
        mode: str | None = body.get("mode")
        # Optional per-request model (registry models only; the gateway enforces it).
        model: str | None = body.get("model") or None

        if not new_message:
            response.status = 400
            return iter([sse_event({"type": "error", "data": "newMessage is required"})])
        if len(new_message) > MAX_CHAT_MESSAGE_CHARS:
            response.status = 400
            msg = too_large("newMessage", len(new_message), MAX_CHAT_MESSAGE_CHARS)["error"]
            return iter([sse_event({"type": "error", "data": msg})])

        def worker(q: queue.Queue[str | None], cancel: threading.Event) -> None:
            try:
                if cancel.is_set():
                    return
                if os.environ.get("ANKI_DEFS_DEV"):
                    prompt_builder.reload_prompts()
                settings = get_settings()
                target_deck = deck or language_resolver.chat_deck(settings)
                language = language_resolver.get_language_for_deck(target_deck)
                prompts = prompt_builder.get_system_prompts(
                    settings.get("showTransliteration", False), language
                )

                selection = prompt_builder.select_prompt(
                    prompts,
                    new_message,
                    highlighted_words=highlighted_words,
                    user_context=user_context,
                    mode=mode,
                )

                if cancel.is_set():
                    return

                if selection.mode == "sentence-translate":
                    _sentence_translate(
                        q, selection.system_prompt, selection.user_message, cancel, model
                    )
                    return

                _json_pipeline(
                    q, anki, selection, target_deck, highlighted_words, cancel, model
                )
            except (RuntimeError, ValueError, OSError) as e:
                log.error("Stream worker error: %s", e, exc_info=True)
                q.put(sse_event({"type": "error", "data": str(e)}))

        return sse_stream(response, worker)

    @app.post("/api/chat/shorten")
    def shorten() -> dict:
        """Re-make a card's shortened sentence: one paid call per tap, never retried."""
        body = request.json or {}
        sentence = str(body.get("sentence") or "").strip()
        word = str(body.get("word") or "").strip()
        previous = str(body.get("previous") or "").strip() or None
        note = str(body.get("note") or "").strip() or None
        if not sentence or not word:
            response.status = 400
            return {"error": "sentence and word are required"}
        if len(sentence) > MAX_SHORTEN_SENTENCE_CHARS:
            response.status = 400
            return too_large("sentence", len(sentence), MAX_SHORTEN_SENTENCE_CHARS)
        for name, value in (("previous", previous), ("note", note)):
            if value and len(value) > MAX_SHORTEN_NOTE_CHARS:
                response.status = 400
                return too_large(name, len(value), MAX_SHORTEN_NOTE_CHARS)

        target_deck = body.get("deck") or language_resolver.chat_deck(get_settings())
        language = language_resolver.get_language_for_deck(target_deck)
        system, user = prompt_builder.get_shorten_prompt(
            sentence, word, previous=previous, note=note, language=language
        )
        try:
            result = ai.get_json_completion(system, user, purpose="shorten-sentence")
        except httpx.HTTPError as e:
            log.error("Shorten HTTP error: %s", e)
            response.status = 502
            return {"error": format_http_error(e)}
        usage = result.get("usage")
        try:
            parsed = parse_json_response(result.get("text", ""))
        except (json.JSONDecodeError, ValueError):
            parsed = None
        shortened = (
            card_extraction.usable_shortening(parsed, sentence)
            if isinstance(parsed, dict)
            else None
        )
        if shortened is None:
            response.status = 422
            return {
                "error": "Couldn't make a shorter sentence that keeps the word.",
                "usage": usage,
            }
        return {
            "shortenedSentence": shortened[0],
            "shortenedTranslation": shortened[1],
            "usage": usage,
        }

    @app.post("/api/chat/distractors")
    def generate_distractors() -> dict:
        body = request.json or {}
        word: str = body.get("word", "")
        sentence: str = body.get("sentence", "")
        definition: str = body.get("definition", "")
        rq_deck: str | None = body.get("deck")

        if not word or not sentence or not definition:
            response.status = 400
            return {"error": "word, sentence, and definition are required"}

        try:
            target_deck = rq_deck or language_resolver.chat_deck(get_settings())
            distractors = ai.generate_distractors(
                word, sentence, definition, language_resolver.get_language_for_deck(target_deck)
            )
            return {"distractors": distractors}
        except httpx.HTTPError as e:
            log.error("Error generating distractors: %s", e)
            response.status = 500
            return {"error": format_http_error(e)}
        except (RuntimeError, ValueError, OSError) as e:
            log.error("Error generating distractors: %s", e)
            response.status = 500
            return {"error": f"Failed to generate distractors: {e}"}

    @app.post("/api/chat/relemmatize")
    def relemmatize() -> dict:
        body = request.json or {}
        word: str = body.get("word", "")
        sentence: str | None = body.get("sentence")
        rq_deck: str | None = body.get("deck")

        if not word:
            response.status = 400
            return {"error": "word is required"}

        try:
            settings = get_settings()
            target_deck = rq_deck or language_resolver.chat_deck(settings)
            language = language_resolver.get_language_for_deck(target_deck)
            prompt = prompt_builder.get_relemmatize_prompt(word, sentence, language)
            resp = ai.get_text_completion(prompt, word, purpose="relemmatize")["text"]

            try:
                parsed = json.loads(resp)
            except (json.JSONDecodeError, ValueError):
                return {"lemma": word, "definition": ""}

            return {
                "lemma": parsed.get("lemma", word),
                "definition": parsed.get("definition", ""),
            }
        except httpx.HTTPError as e:
            log.error("Error relemmatizing word: %s", e)
            response.status = 500
            return {"error": format_http_error(e)}
        except (RuntimeError, ValueError, OSError) as e:
            log.error("Error relemmatizing word: %s", e)
            response.status = 500
            return {"error": "Failed to relemmatize word"}


def _sentence_translate(
    q: queue.Queue[str | None],
    system_prompt: str,
    user_message: str,
    cancel: threading.Event,
    model: str | None,
) -> None:
    try:
        result = ai.get_text_completion(
            system_prompt,
            user_message,
            purpose="sentence-translate",
            cancel=cancel,
            model=model,
        )
        usage = result.get("usage")
        if usage:
            q.put(sse_event({"type": "usage", "data": usage}))
        q.put(sse_event({"type": "text", "data": result.get("text", "")}))
    except httpx.HTTPError as e:
        log.error("Sentence translate HTTP error: %s", e)
        q.put(sse_event({"type": "error", "data": format_http_error(e)}))
    except (RuntimeError, ValueError, OSError) as e:
        log.error("Sentence translate error: %s", e)
        q.put(sse_event({"type": "error", "data": str(e)}))
    q.put(sse_event({"type": "done", "data": None}))


def _json_pipeline(
    q: queue.Queue[str | None],
    anki: AnkiBackend,
    selection: Any,
    target_deck: str,
    highlighted_words: list[str] | None,
    cancel: threading.Event,
    model: str | None,
) -> None:
    is_english_to_target = selection.mode.startswith("english-to-target")
    has_highlighted = bool(highlighted_words and len(highlighted_words) > 0)

    words_to_check: list[str] = []
    if not is_english_to_target:
        words_to_check = (
            (highlighted_words or []) if has_highlighted else [selection.user_message]
        )

    anki_results: dict[str, Any | None] = {}
    if words_to_check:
        anki_results = check_words_parallel(anki, words_to_check, target_deck)

    try:
        result = ai.get_json_completion(
            selection.system_prompt,
            selection.user_message,
            purpose="chat-cards",
            cancel=cancel,
            model=model,
        )
        raw_response = result.get("text", "")
        usage = result.get("usage")

        if usage:
            q.put(sse_event({"type": "usage", "data": usage}))

        def _emit_usage(u: dict[str, Any]) -> None:
            q.put(sse_event({"type": "usage", "data": u}))

        try:
            cards = parse_cards_with_healing(raw_response, _emit_usage, cancel=cancel)
        except (json.JSONDecodeError, ValueError):
            q.put(sse_event({
                "type": "error",
                "data": "Failed to parse AI response as JSON",
            }))
            q.put(sse_event({"type": "done", "data": None}))
            return

        cards, not_found = card_extraction.split_not_found(
            cards,
            (highlighted_words or []) if has_highlighted else [selection.user_message],
            english_input=is_english_to_target,
        )
        for notice in not_found:
            q.put(sse_event({"type": "not_found", "data": notice}))

        new_words = [
            c.get("word", "")
            for c in cards
            if c.get("word") and c["word"] not in anki_results
        ]
        if new_words:
            anki_results.update(
                check_words_parallel(anki, new_words, target_deck)
            )

        previews = card_extraction.build_card_previews(
            cards, target_deck, anki_results
        )
        for preview in previews:
            q.put(sse_event({"type": "card_preview", "data": preview}))

        q.put(sse_event({"type": "done", "data": None}))

    except httpx.HTTPError as e:
        log.error("JSON pipeline HTTP error: %s", e)
        q.put(sse_event({"type": "error", "data": format_http_error(e)}))
        q.put(sse_event({"type": "done", "data": None}))
    except (RuntimeError, ValueError, OSError) as e:
        log.error("JSON pipeline error: %s", e, exc_info=True)
        q.put(sse_event({"type": "error", "data": str(e)}))
        q.put(sse_event({"type": "done", "data": None}))
