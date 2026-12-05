"""Paid AI calls: every request goes through the metered gateway (OpenRouter).

Prompts are built by ``prompt_builder`` and languages resolved by
``language_resolver``; this module only sends them via ``gateway.call`` and
post-processes the replies (JSON parsing, distractor/lemma validation).
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Iterable
from typing import Any

from . import ai_circuit, gateway, models, prompt_builder, tts_providers
from ._utils import UsageAccumulator, parse_json_response, parse_json_with_healing
from .limits import AI, READER, STORY

log = logging.getLogger(__name__)

# A 300-word story in a script-heavy language (Bangla, Tamil) is thousands of tokens.
STORY_MAX_OUTPUT_TOKENS: int = STORY["maxOutputTokens"]


# --- Provider dispatch (all paid calls go through services/gateway.py) ---


def get_json_completion(
    system_prompt: str,
    user_message: str,
    *,
    max_output_tokens: int = AI["defaultTextMaxTokens"],
    purpose: str = "json",
    cancel: threading.Event | None = None,
    plan: ai_circuit.Plan | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    """Metered JSON completion -> ``{"text", "usage"}`` (usage already recorded).

    ``model`` overrides the model setting for this call (registry models only).
    """
    spec = gateway.CallSpec(
        "json", system_prompt, user_message, purpose, max_tokens=max_output_tokens, model=model
    )
    return gateway.call(spec, cancel, plan).as_dict()


def get_text_completion(
    system_prompt: str,
    user_message: str,
    *,
    purpose: str = "text",
    cancel: threading.Event | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    """Metered plain-text completion -> ``{"text", "usage"}`` (usage already recorded).

    ``model`` overrides the model setting for this call (registry models only).
    """
    spec = gateway.CallSpec("text", system_prompt, user_message, purpose, model=model)
    return gateway.call(spec, cancel).as_dict()


def reset_clients() -> None:
    gateway.reset_clients()
    tts_providers.reset_clients()


def lemmatize_batch(
    forms: list[dict[str, str]],
    language: dict[str, Any] | None,
    cancel: threading.Event | None = None,
    plan: ai_circuit.Plan | None = None,
) -> tuple[dict[str, str], set[str], dict[str, Any] | None]:
    """Lemmatize a batch of (surface, sentence?) forms via one AI call.

    Returns ``(lemmas, names, usage)``: ``lemmas`` maps surface → lemma, ``names`` is the
    input surfaces the model flagged as proper names; ``usage`` sums the
    primary call and any heal retry. Surfaces the AI drops fall back to
    themselves. Recording is done by the gateway.
    """
    system_prompt, user_message = prompt_builder.get_lemmatize_batch_prompt(forms, language)
    result = get_json_completion(
        system_prompt, user_message, purpose="lemmatize-batch", cancel=cancel, plan=plan
    )
    raw_response = result.get("text", "")
    acc = UsageAccumulator()
    acc.add(result.get("usage"))

    try:
        parsed = parse_json_with_healing(raw_response, acc.add, cancel=cancel, plan=plan)
    except (json.JSONDecodeError, ValueError) as exc:
        log.error("lemmatize_batch: JSON parse failed even after healing")
        # Raise rather than return an identity map: callers persist what we return, and a
        # fabricated "every word is its own lemma" would poison the deck index for good.
        raise ValueError("lemmatization response was not valid JSON") from exc

    candidate = parsed.get("lemmas") if isinstance(parsed, dict) else None
    if not isinstance(candidate, dict):
        raise ValueError("lemmatization response had no 'lemmas' object")
    ai_lemmas: dict[str, str] = {
        k: v for k, v in candidate.items() if isinstance(k, str) and isinstance(v, str)
    }

    lemmas: dict[str, str] = {}
    for entry in forms:
        surface = entry.get("surface", "")
        if not surface:
            continue
        lemmas[surface] = ai_lemmas.get(surface) or surface
    return lemmas, parse_names(parsed, lemmas), acc.total()


def parse_names(parsed: Any, surfaces: Iterable[str]) -> set[str]:
    """The ``names`` list of a lemmatize reply, limited to the input ``surfaces``."""
    raw = parsed.get("names") if isinstance(parsed, dict) else None
    if not isinstance(raw, list):
        return set()
    wanted = set(surfaces)
    return {n for n in raw if isinstance(n, str) and n in wanted}


def generate_graded_story(
    known_words: list[str],
    length_words: int,
    target_known_pct: int,
    level: str,
    topic: str,
    target_words: list[str],
    language: dict[str, Any] | None,
    cancel: threading.Event | None = None,
) -> tuple[Any, dict[str, Any] | None]:
    """One metered call (plus at most one JSON heal) -> ``(parsed JSON or None, usage)``.

    ``parsed`` is ``None`` when the reply was not JSON even after healing; ``usage`` sums
    the calls made (recording is done by the gateway). The caller validates the shape.
    """
    system_prompt, user_message = prompt_builder.get_graded_story_prompt(
        known_words, length_words, target_known_pct, level, topic, target_words, language
    )
    result = get_json_completion(
        system_prompt,
        user_message,
        max_output_tokens=STORY_MAX_OUTPUT_TOKENS,
        purpose="graded-story",
        cancel=cancel,
    )
    acc = UsageAccumulator()
    acc.add(result.get("usage"))
    try:
        parsed = parse_json_with_healing(result.get("text", ""), acc.add, cancel=cancel)
    except (json.JSONDecodeError, ValueError):
        log.error("graded story: JSON parse failed even after healing")
        parsed = None
    return parsed, acc.total()


def transcribe_reader_page(
    image_base64: str,
    mime_type: str,
    language: dict[str, Any] | None = None,
    cancel: threading.Event | None = None,
    plan: ai_circuit.Plan | None = None,
) -> dict[str, Any]:
    """One metered vision call: a page photo -> ``{"text", "title", "usage"}``.

    The model puts a short ``Title: ...`` line first (same call, no extra cost); it is split
    off here, so ``text`` is the page alone and ``title`` is ``None`` when the line is missing.

    A non-vision model is rejected by the gateway's capability guard (HTTP 400 upstream).
    ``plan`` attributes the call to a bulk job's declared work plan.
    """
    system_prompt, user_message = prompt_builder.build_reader_transcribe_prompt(language)
    spec = gateway.CallSpec(
        "vision_text",
        system_prompt,
        user_message,
        "reader-transcribe",
        images=(gateway.ImageInput(image_base64, mime_type),),
    )
    result = gateway.call(spec, cancel, plan).as_dict()
    title, text = split_title_line(result.get("text", ""))
    return {"text": text, "title": title, "usage": result.get("usage")}


_TITLE_PREFIX = "title:"
_MAX_TITLE_CHARS = READER["suggestedTitleChars"]
_TITLE_QUOTES = "\"'`*«»“”"


def _clean_title(raw: str) -> str | None:
    """A model's title with whitespace and quote or emphasis marks trimmed from both ends,
    cut to the title limit; ``None`` when nothing is left."""
    title = raw.strip().strip(_TITLE_QUOTES).strip()
    return title[:_MAX_TITLE_CHARS].strip() or None


def split_title_line(reply: str) -> tuple[str | None, str]:
    """``(title, text)`` from a transcription whose first line may be ``Title: ...``."""
    reply = reply.strip()
    first, _, rest = reply.partition("\n")
    if not first.lower().startswith(_TITLE_PREFIX):
        return None, reply
    return _clean_title(first[len(_TITLE_PREFIX) :]), rest.strip()


def suggest_text_title(text: str, language: dict[str, Any] | None = None) -> dict[str, Any]:
    """One metered call on the registry's cheap model -> ``{"title", "usage"}`` (``title`` is
    None when the reply is empty)."""
    system_prompt, user_message = prompt_builder.build_text_title_prompt(text, language)
    result = get_text_completion(
        system_prompt, user_message, purpose="text-title", model=models.default_model("cheap")
    )
    return {"title": _clean_title(result.get("text", "")), "usage": result.get("usage")}


def strip_code_fence(text: str) -> str:
    """``text`` trimmed, without one markdown code fence wrapped around all of it (with or
    without an ``html`` tag on the opening line)."""
    text = text.strip()
    if text.startswith("```") and text.endswith("```"):
        text = text[3:]
        if text.startswith("html\n"):
            text = text[5:]
        text = text[:-3].strip()
    return text


def merge_templates(current: str, proposed: str) -> dict[str, Any]:
    """One metered call merging a user's customized template with the latest official one ->
    ``{"merged", "usage"}``."""
    system_prompt, user_message = prompt_builder.build_template_merge_prompt(current, proposed)
    result = get_text_completion(system_prompt, user_message, purpose="template-merge")
    return {"merged": strip_code_fence(result.get("text", "")), "usage": result.get("usage")}


DISTRACTOR_COUNT = 3


def generate_distractors(
    word: str,
    sentence: str,
    definition: str,
    language: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    """One metered AI call -> exactly ``DISTRACTOR_COUNT`` ``{"word", "definition"}`` items.

    Raises ``ValueError`` when the reply is not JSON or holds fewer usable
    distractors (blank, repeated, or equal to the answer), so a caller never
    builds a multiple-choice card with missing options.
    """
    system_prompt, user_message = prompt_builder.get_distractor_prompt(
        word, sentence, definition, language
    )
    result = get_json_completion(system_prompt, user_message, purpose="distractors")
    try:
        parsed = parse_json_response(result.get("text", ""))
    except json.JSONDecodeError as e:
        raise ValueError("Failed to parse AI response as JSON") from e

    raw = parsed.get("distractors") if isinstance(parsed, dict) else None
    seen = {word.strip().casefold()}
    distractors: list[dict[str, str]] = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        d_word = str(item.get("word") or "").strip()
        d_def = str(item.get("definition") or "").strip()
        if not d_word or not d_def or d_word.casefold() in seen:
            continue
        seen.add(d_word.casefold())
        distractors.append({"word": d_word, "definition": d_def})
    if len(distractors) < DISTRACTOR_COUNT:
        raise ValueError(
            f"The model returned {len(distractors)} usable distractors, "
            f"{DISTRACTOR_COUNT} are needed. Try again."
        )
    return distractors[:DISTRACTOR_COUNT]


def get_vision_extraction(
    image_base64: str,
    mime_type: str,
    instructions: str = "",
    language: dict[str, Any] | None = None,
    cancel: threading.Event | None = None,
) -> dict[str, Any]:
    """Extract vocab pairs from an image using the configured vision model (OpenRouter).

    ``language`` supplies the {{languageRules}} / {{phraseRules}} placeholders;
    None falls back to the primary language.

    Returns {"pairs": [...], "usage": {...}}.
    """
    system_prompt, user_message = prompt_builder.build_photo_extract_prompt(instructions, language)
    if instructions:
        log.info("Photo extract with user instructions: %s", instructions)
    else:
        log.info("Photo extract with no user instructions")

    spec = gateway.CallSpec(
        "vision_json",
        system_prompt,
        user_message,
        "photo-extract",
        images=(gateway.ImageInput(image_base64, mime_type),),
    )
    result = gateway.call(spec, cancel).as_dict()
    raw = result.get("text", "")
    parsed = parse_json_response(raw)

    # Normalize: ensure we have a list of {word, definition} dicts
    if isinstance(parsed, dict) and "pairs" in parsed:
        pairs = parsed["pairs"]
    elif isinstance(parsed, list):
        pairs = parsed
    else:
        pairs = [parsed]

    validated: list[dict[str, str]] = []
    for item in pairs if isinstance(pairs, list) else []:
        if not isinstance(item, dict):
            continue
        word = item.get("word")
        if not isinstance(word, str) or not word.strip():
            continue
        definition = item.get("definition")
        definition = definition.strip() if isinstance(definition, str) else ""
        # Strip a leading English article from definitions
        for article in ("the ", "a ", "an "):
            if definition.lower().startswith(article):
                definition = definition[len(article) :]
                break
        validated.append({"word": word.strip(), "definition": definition})

    return {"pairs": validated, "usage": result.get("usage")}


def get_cloze_transcription(
    image_base64: str, mime_type: str, cancel: threading.Event | None = None
) -> dict[str, Any]:
    """Transcribe a fill-in-the-blank exercise image to structured text.

    Uses the configured vision model. Returns {"transcription": str, "usage": {...}}.
    """
    system_prompt, user_message = prompt_builder.build_cloze_transcribe_prompt()
    spec = gateway.CallSpec(
        "vision_text",
        system_prompt,
        user_message,
        "cloze-transcribe",
        images=(gateway.ImageInput(image_base64, mime_type),),
    )
    result = gateway.call(spec, cancel).as_dict()
    return {
        "transcription": result.get("text", "").strip(),
        "usage": result.get("usage"),
    }
