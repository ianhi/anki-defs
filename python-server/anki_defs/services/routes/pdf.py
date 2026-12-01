"""PDF routes — scout (classify sections) and extract (cards per section).

The client parses the PDF with pdfjs and POSTs a list of structural sections
here. /api/pdf/scout runs one AI call that classifies each section and links
related ones via relatedTo. /api/pdf/extract takes a primary section plus any
supporting sections its relatedTo resolved to, and streams card previews.
"""

from __future__ import annotations

import json
import logging
import math
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import httpx
from bottle import request, response

from ...config import PROMPTS_DIR
from .. import ai, ai_circuit, card_extraction, language_resolver, prompt_builder
from .._utils import UsageAccumulator, parse_json_response
from ..settings import get_settings
from ._helpers import (
    check_words_parallel,
    format_http_error,
    parse_cards_with_healing,
    parse_json_with_healing,
    require_confirmation,
    sse_event,
    sse_stream,
)
from ._limits import (
    MAX_PDF_EXTRACT_CHARS,
    MAX_PDF_SCOUT_JSON_CHARS,
    MAX_PDF_SCOUT_SECTIONS,
    too_large,
)
from ._protocol import AnkiBackend

log = logging.getLogger(__name__)


def _normalize_tags(tags: list[str]) -> list[str]:
    """Deduplicate, strip whitespace, keep order."""
    seen: set[str] = set()
    out: list[str] = []
    for t in tags:
        t2 = t.strip()
        if t2 and t2 not in seen:
            seen.add(t2)
            out.append(t2)
    return out


def _prompt_exists(filename: str) -> bool:
    return (PROMPTS_DIR / filename).is_file()


def register(app: Any, anki: AnkiBackend) -> None:
    @app.post("/api/pdf/scout")
    def scout() -> dict:
        body = request.json or {}
        sections: list[dict[str, Any]] = body.get("sections", [])
        deck: str | None = body.get("deck")
        if not sections:
            response.status = 400
            return {"error": "sections is required"}
        if len(sections) > MAX_PDF_SCOUT_SECTIONS:
            response.status = 400
            return too_large("sections", len(sections), MAX_PDF_SCOUT_SECTIONS, "sections")
        outline_chars = len(json.dumps(sections, ensure_ascii=False))
        if outline_chars > MAX_PDF_SCOUT_JSON_CHARS:
            response.status = 400
            return too_large("sections", outline_chars, MAX_PDF_SCOUT_JSON_CHARS)

        try:
            settings = get_settings()
            target_deck = deck or language_resolver.chat_deck(settings)
            language = language_resolver.get_language_for_deck(target_deck)

            system_prompt, user_message = prompt_builder.build_pdf_scout_prompt(sections, language)
            # Scout output scales with section count (~100 tokens each).
            # Default 4096 truncates at ~40 sections.
            max_tokens = max(4096, len(sections) * 120)
            # One call plus at most one heal retry (parse_json_with_healing). No
            # cancel: a plain request can't observe a client disconnect (see
            # _helpers.sse_stream), and the gateway only checks it before a call.
            result = ai.get_json_completion(
                system_prompt,
                user_message,
                max_output_tokens=max_tokens,
                purpose="pdf-scout",
            )
            raw = result.get("text", "")
            acc = UsageAccumulator()
            acc.add(result.get("usage"))

            parsed = parse_json_with_healing(raw, acc.add)
            scouted_raw = parsed.get("sections") if isinstance(parsed, dict) else parsed
            if not isinstance(scouted_raw, list):
                raise ValueError("Scout response missing sections array")

            # Merge scout classifications back onto original sections.
            # If the AI truncated and missed some sections, default them
            # to prose / not-worth-extracting so they still appear in the UI.
            classified = {e["id"]: e for e in scouted_raw if isinstance(e, dict) and e.get("id")}
            merged: list[dict[str, Any]] = []
            for original in sections:
                entry = classified.get(original["id"])
                if entry:
                    merged.append(
                        {
                            **original,
                            "contentType": entry.get("contentType", "prose"),
                            "suggestedTags": entry.get("suggestedTags", []),
                            "worthExtracting": bool(entry.get("worthExtracting", False)),
                            "confidence": float(entry.get("confidence", 0.0)),
                            "relatedTo": entry.get("relatedTo", []),
                        }
                    )
                else:
                    # AI truncated — default to prose, show in UI but unchecked
                    merged.append(
                        {
                            **original,
                            "contentType": "prose",
                            "suggestedTags": [],
                            "worthExtracting": False,
                            "confidence": 0.0,
                            "relatedTo": [],
                        }
                    )

            n_classified = len(classified)
            n_total = len(sections)
            if n_classified < n_total:
                log.warning(
                    "Scout classified %d/%d sections (AI output truncated)",
                    n_classified,
                    n_total,
                )
            return {"sections": merged, "usage": acc.total()}
        except httpx.HTTPStatusError as e:
            log.error("PDF scout HTTP error: %s", e)
            response.status = e.response.status_code
            return {"error": format_http_error(e)}
        except (httpx.HTTPError, json.JSONDecodeError, ValueError) as e:
            log.error("PDF scout error: %s", e, exc_info=True)
            response.status = 500
            return {"error": f"Scout failed: {e}"}

    @app.post("/api/pdf/extract")
    def extract() -> Iterator[str] | dict[str, Any]:
        body = request.json or {}
        primary = body.get("primary") or {}
        supporting = body.get("supporting") or []
        tags = _normalize_tags(body.get("tags") or [])
        deck: str | None = body.get("deck")

        content_type = primary.get("contentType", "")
        primary_text = primary.get("text", "")
        if not content_type or not primary_text:
            response.status = 400
            return iter(
                [sse_event({"type": "error", "data": "primary.contentType and text required"})]
            )

        if content_type == "exercise" and not _prompt_exists("pdf-cloze-extract.json"):
            response.status = 400
            return iter(
                [
                    sse_event(
                        {
                            "type": "error",
                            "data": (
                                "Cloze extraction prompt (pdf-cloze-extract.json) is not yet "
                                "available. Exercise sections cannot be extracted yet."
                            ),
                        }
                    )
                ]
            )

        glossary_text = _join_supporting_text(supporting, ("glossary", "vocab"))
        for what, text in (("primary text", primary_text), ("supporting text", glossary_text)):
            if len(text) > MAX_PDF_EXTRACT_CHARS:
                response.status = 400
                msg = too_large(what, len(text), MAX_PDF_EXTRACT_CHARS)["error"]
                return iter([sse_event({"type": "error", "data": msg})])
        planned = _planned_calls(content_type, primary_text, glossary_text)
        if body.get("estimateOnly") is True:
            # Count only: lets the client ask the user to confirm before any AI call.
            return {"plannedCalls": planned}
        refusal = require_confirmation(body, planned)
        if refusal:
            return refusal

        def worker(q: Any, cancel: threading.Event) -> None:
            try:
                settings = get_settings()
                target_deck = deck or language_resolver.chat_deck(settings)
                language = language_resolver.get_language_for_deck(target_deck)
                transliteration = settings.get("showTransliteration", False)

                if content_type not in ("vocab", "glossary", "passage"):
                    q.put(
                        sse_event(
                            {
                                "type": "skipped",
                                "data": f"Skipped: contentType '{content_type}' not extractable",
                            }
                        )
                    )
                    return

                # Declared up front: admitted whole or refused before any call.
                # The job is sequential, so its rate is bounded by call latency.
                with ai_circuit.work_plan(ai_circuit.padded(planned), "PDF extraction") as plan:
                    ctx = _ExtractCtx(
                        q=q,
                        target_deck=target_deck,
                        language=language,
                        transliteration=transliteration,
                        tags=tags,
                        anki=anki,
                        cancel=cancel,
                        plan=plan,
                    )
                    if content_type == "passage":
                        _run_passage(ctx, primary_text, glossary_text)
                    else:
                        _run_vocab(ctx, primary_text)

                q.put(sse_event({"type": "done", "data": None}))
            except (httpx.HTTPError, json.JSONDecodeError, ValueError, OSError) as e:
                log.error("PDF extract worker error: %s", e, exc_info=True)
                q.put(sse_event({"type": "error", "data": str(e)}))

        return sse_stream(response, worker)


@dataclass
class _ExtractCtx:
    q: Any
    target_deck: str
    language: dict[str, Any]
    transliteration: bool
    tags: list[str]
    anki: AnkiBackend
    cancel: threading.Event
    plan: ai_circuit.Plan | None = None


def _join_supporting_text(supporting: list[dict[str, Any]], prefer: tuple[str, ...]) -> str:
    """Join supporting section text, preferring the given content types first."""
    picks = [s for s in supporting if s.get("contentType") in prefer]
    fallback = [s for s in supporting if s.get("contentType") not in prefer]
    return "\n\n".join(s.get("text", "") for s in picks + fallback if s.get("text"))


def _emit_usage(ctx: _ExtractCtx, usage: dict[str, Any] | None) -> None:
    if not usage:
        return
    ctx.q.put(sse_event({"type": "usage", "data": usage}))


def _ai_json(ctx: _ExtractCtx, system_prompt: str, user_message: str) -> str:
    """Run a JSON completion, stream usage, return raw text."""
    result = ai.get_json_completion(
        system_prompt, user_message, purpose="pdf-extract", cancel=ctx.cancel, plan=ctx.plan
    )
    _emit_usage(ctx, result.get("usage"))
    return result.get("text", "")


def _stream_previews(ctx: _ExtractCtx, cards: list[dict[str, Any]]) -> None:
    """Check cards against Anki, build previews, attach tags, emit via SSE."""
    words = [c.get("word", "") for c in cards if c.get("word")]
    anki_results = check_words_parallel(ctx.anki, words, ctx.target_deck)
    for preview in card_extraction.build_card_previews(cards, ctx.target_deck, anki_results):
        if ctx.tags:
            preview["tags"] = ctx.tags
        ctx.q.put(sse_event({"type": "card_preview", "data": preview}))


_VOCAB_BATCH_SIZE = 12
_PASSAGE_GLOSSARY_BATCH = 12


def _planned_calls(content_type: str, primary_text: str, glossary_text: str) -> int:
    """Expected AI calls for an extract, from the text alone (no AI).

    Vocab: one pair-extraction call, then one card call per 12 pairs (a pair
    is estimated as one non-empty line). Passage: one call per 12 glossary
    lines, or a single call without a glossary. Exercises/others make none.
    """
    if content_type == "passage":
        lines = sum(1 for ln in glossary_text.splitlines() if ln.strip())
        return max(1, math.ceil(lines / _PASSAGE_GLOSSARY_BATCH))
    if content_type in ("vocab", "glossary"):
        lines = sum(1 for ln in primary_text.splitlines() if ln.strip())
        return 1 + math.ceil(lines / _VOCAB_BATCH_SIZE)
    return 0


def _run_vocab(ctx: _ExtractCtx, section_text: str) -> None:
    """Extract pairs, then generate full cards in batches.

    The photo-generate prompt works best with ≤12 words at a time.
    Larger inputs cause the model to silently truncate output.
    """
    sys1, usr1 = prompt_builder.build_pdf_vocab_extract_prompt(section_text, ctx.language)
    parsed = parse_json_response(_ai_json(ctx, sys1, usr1))
    pairs = parsed if isinstance(parsed, list) else parsed.get("pairs", [])
    pairs = [p for p in pairs if isinstance(p, dict) and p.get("word")]
    if not pairs:
        return

    for i in range(0, len(pairs), _VOCAB_BATCH_SIZE):
        batch = pairs[i : i + _VOCAB_BATCH_SIZE]
        sys2, usr2 = prompt_builder.build_photo_generate_prompt(
            batch, ctx.language, ctx.transliteration
        )
        cards = parse_cards_with_healing(
            _ai_json(ctx, sys2, usr2),
            lambda u: _emit_usage(ctx, u),
            cancel=ctx.cancel,
            plan=ctx.plan,
        )
        card_extraction.inject_textbook_definitions(cards, batch)
        _stream_previews(ctx, cards)


def _run_passage(ctx: _ExtractCtx, passage_text: str, glossary_text: str) -> None:
    """Passage + glossary → cards.  Batches glossary entries if large.

    The passage text is the same for every batch; only the glossary
    slice changes.  Without a glossary the prompt picks its own words
    from the passage (single call).
    """
    glossary_lines = (
        [ln for ln in glossary_text.splitlines() if ln.strip()] if glossary_text else []
    )

    if len(glossary_lines) <= _PASSAGE_GLOSSARY_BATCH:
        # Small enough for one call
        sys1, usr1 = prompt_builder.build_pdf_passage_extract_prompt(
            passage_text, glossary_text, ctx.language, ctx.transliteration
        )
        cards = parse_cards_with_healing(
            _ai_json(ctx, sys1, usr1),
            lambda u: _emit_usage(ctx, u),
            cancel=ctx.cancel,
            plan=ctx.plan,
        )
        _stream_previews(ctx, cards)
    else:
        for i in range(0, len(glossary_lines), _PASSAGE_GLOSSARY_BATCH):
            batch_text = "\n".join(glossary_lines[i : i + _PASSAGE_GLOSSARY_BATCH])
            sys1, usr1 = prompt_builder.build_pdf_passage_extract_prompt(
                passage_text, batch_text, ctx.language, ctx.transliteration
            )
            cards = parse_cards_with_healing(
                _ai_json(ctx, sys1, usr1),
                lambda u: _emit_usage(ctx, u),
                cancel=ctx.cancel,
                plan=ctx.plan,
            )
            _stream_previews(ctx, cards)
