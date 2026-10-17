"""AI provider abstraction and prompt management.

Loads all 6 prompt templates from shared/prompts/*.json. Implements selectPrompt()
logic matching Express ai.ts, plus AI calls via the metered gateway (OpenRouter).

Language resolution: each deck can map to a language via deckLanguages setting.
Deck hierarchy is walked (e.g. "A::B::C" checks "A::B::C", then "A::B", then "A")
before falling back to the primary language (see ``primary_language_code``).
"""

from __future__ import annotations

import json
import logging
import re
import threading
from typing import Any

from ..config import PROMPTS_DIR
from . import ai_circuit, gateway, languages
from ._utils import UsageAccumulator
from .settings import get_settings

log = logging.getLogger(__name__)

DEFAULT_LANGUAGE_CODE = "bn-IN"

# --- Language loading ---


def _default_language(code: str, name: str) -> dict[str, Any]:
    """Generate a minimal language config for languages without a dedicated file."""
    return {
        "code": code,
        "name": name,
        "nativeName": name,
        "preamble": f"You are a {name} language expert helping a learner build Anki flashcards.",
        "lemmatizationRules": (
            "**Lemmatization**: Always use the dictionary/base form "
            "of the word, not the inflected form from the sentence."
        ),
        "spellingRules": "",
        "colloquialRules": "",
        "transliteration": {
            "instruction": {
                "true": (
                    f" Include romanized transliteration in parentheses"
                    f" after each {name} word."
                ),
                "false": " Do NOT include romanized transliteration/pronunciation.",
            },
            "marker": {"true": " ([transliteration])", "false": ""},
        },
        "lemmaExamples": {"inline": "", "relemmatize": "Use the dictionary/base form."},
        "sentenceAnalysis": {"skipParticles": ""},
        # No few-shot examples for a custom language: the prompt reads fine without them.
        "definitionExamples": "",
        "disambiguationExample": "",
        "phraseRules": (
            "**Phrase entries**: Vocabulary sections may contain idioms and multi-word "
            f"expressions alongside single words. Treat these as phrase entries -- keep the "
            f"full {name} phrase as written, do NOT lemmatize or strip words from it."
        ),
        "clozeExtractionRules": (
            "**Cloze extraction (fill-in-the-blank textbook exercises):**\n"
            "- Answers must fit the blank grammatically: apply any tense, case, or "
            "agreement the sentence or exercise heading requires.\n"
            "- When the exercise heading names a tense or form, apply it to all answers.\n"
            "- For generated hints (when the textbook gave none): use the dictionary form "
            "as a single-word hint."
        ),
        "translationGuidelines": (
            f"- Pick the MOST NATURAL {name} word \u2014 what a native speaker "
            f"would actually say in conversation.\n"
            f"- Prefer colloquial/spoken forms over formal/literary."
        ),
    }


def _resolve_language(code: str, settings: dict[str, Any]) -> dict[str, Any]:
    """Look up language by code -- file-backed first, then custom, then generate default.

    Falls back through BCP-47 variants: a regional code like ``es-MX`` will
    fall back to the bare language ``es`` if no region-specific file exists.
    """
    if code in _languages:
        return _languages[code]
    # Fallback: strip region subtag (es-MX -> es).
    if "-" in code:
        base = code.split("-", 1)[0]
        if base in _languages:
            return _languages[base]
    custom = _custom_language(code, settings)
    if custom is not None:
        return _default_language(code, custom["name"])
    return _default_language(code, code)


def _custom_language(code: str, settings: dict[str, Any]) -> dict[str, Any] | None:
    """The ``languages[]`` entry for a custom language *code* (one with a name), if any."""
    for entry in settings.get("languages") or []:
        if entry.get("code") == code and entry.get("custom") and entry.get("name"):
            return entry
    return None


def _code_for_deck(deck: str, settings: dict[str, Any]) -> str | None:
    """The ``deckLanguages`` code for *deck*, walking up the ``::`` hierarchy."""
    deck_langs = settings.get("deckLanguages") or {}
    parts = deck.split("::")
    while parts:
        code = deck_langs.get("::".join(parts))
        if code:
            return code
        parts.pop()
    return None


def primary_language_code(settings: dict[str, Any]) -> str:
    """The language used when no deck says otherwise.

    The language of ``defaultDeck``, else the first of ``languages``, else
    ``bn-IN``. (The client has the same rule in ``lib/languages.ts``.)
    """
    from_deck = _code_for_deck(settings.get("defaultDeck") or "", settings)
    if from_deck:
        return from_deck
    for entry in settings.get("languages") or []:
        if entry.get("code"):
            return entry["code"]
    return DEFAULT_LANGUAGE_CODE


def _get_default_language() -> dict[str, Any]:
    """The primary language (see ``primary_language_code``)."""
    settings = get_settings()
    return _resolve_language(primary_language_code(settings), settings)


def get_language_by_code(code: str) -> dict[str, Any] | None:
    """Look up a language by code, returning None if not found."""
    settings = get_settings()
    lang = _resolve_language(code, settings)
    # _resolve_language always returns a dict (falls back to default),
    # but we return None if the code doesn't match any known language file
    # and isn't a custom entry in ``languages``.
    if code not in _languages and _custom_language(code, settings) is None:
        # Check base code for regional variants (es-MX → es)
        base = code.split("-", 1)[0] if "-" in code else ""
        if base and base not in _languages:
            return None
    return lang


def get_language_for_deck(deck: str) -> dict[str, Any]:
    """Resolve language for a deck using :: hierarchy inheritance."""
    settings = get_settings()
    code = _code_for_deck(deck, settings) or primary_language_code(settings)
    return _resolve_language(code, settings)


def get_available_languages() -> list[dict[str, str]]:
    """Return list of available file-backed languages."""
    return [
        {
            "code": lang["code"],
            "name": lang["name"],
            "nativeName": lang.get("nativeName", ""),
            "ttsLocale": lang.get("ttsLocale") or lang["code"],
            "script": lang.get("script", "latin"),
        }
        for lang in _languages.values()
    ]


# --- Prompt loading and rendering ---


def _load_json(filename: str) -> Any:
    """Load a JSON file from the shared prompts directory."""
    path = PROMPTS_DIR / filename
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _load_variables() -> dict[str, Any]:
    return _load_json("variables.json")


def _build_language_rules(lang: dict[str, Any]) -> str:
    """Assemble the language-specific rules block from a language definition."""
    name = lang["name"]
    parts = [
        f"### {name}-Specific Rules\n",
        lang["lemmatizationRules"],
        "\n",
        lang["spellingRules"],
        "\n",
        lang["colloquialRules"],
    ]
    return "\n".join(parts)


def _load_all_prompts() -> dict[str, Any]:
    return {
        "word": _load_json("single-word.json"),
        "focusedWords": _load_json("focused-words.json"),
        "relemmatize": _load_json("relemmatize.json"),
        "englishToTarget": _load_json("english-to-target.json"),
        "sentence": _load_json("sentence.json"),
        "distractors": _load_json("distractors.json"),
        "photoExtract": _load_json("photo-extract.json"),
        "photoGenerate": _load_json("photo-generate.json"),
        "pdfScout": _load_json("pdf-scout.json"),
        "pdfVocabExtract": _load_json("pdf-vocab-extract.json"),
        "pdfPassageExtract": _load_json("pdf-passage-extract.json"),
        "photoClozeTranscribe": _load_json("photo-cloze-transcribe.json"),
        "photoClozeExtract": _load_json("photo-cloze-extract.json"),
        "translatePassage": _load_json("translate-passage.json"),
        "lemmatizeBatch": _load_json("lemmatize-batch.json"),
    }


# Cached at startup; reload_prompts() refreshes from disk
_variables: dict[str, Any] = _load_variables()
_languages: dict[str, dict[str, Any]] = languages.load_all_languages()
_prompt_templates: dict[str, Any] = _load_all_prompts()


def reload_prompts() -> None:
    """Reload prompt templates, variables, and languages from disk."""
    global _variables, _prompt_templates, _languages
    _variables = _load_variables()
    _languages = languages.load_all_languages()
    _prompt_templates = _load_all_prompts()


def _render_prompt(
    template: str, transliteration: bool, language: dict[str, Any] | None = None
) -> str:
    """Apply variable and language substitutions to a prompt template."""
    lang = language or _get_default_language()
    key = "true" if transliteration else "false"
    result = template
    # Language substitutions
    result = result.replace("{{preamble}}", lang["preamble"])
    result = result.replace("{{targetLanguage}}", lang["name"])
    result = result.replace("{{languageRules}}", _build_language_rules(lang))
    translit = lang.get("transliteration", {})
    result = result.replace(
        "{{transliterationInstruction}}", translit.get("instruction", {}).get(key, "")
    )
    result = result.replace("{{translitMarker}}", translit.get("marker", {}).get(key, ""))
    result = result.replace("{{lemmaExample}}", lang.get("lemmaExamples", {}).get("inline", ""))
    lemma_ex = lang.get("lemmaExamples", {})
    result = result.replace("{{relemmatizeRules}}", lemma_ex.get("relemmatize", ""))
    sentence_cfg = lang.get("sentenceAnalysis", {})
    result = result.replace("{{skipParticles}}", sentence_cfg.get("skipParticles", ""))
    result = result.replace("{{translationGuidelines}}", lang.get("translationGuidelines", ""))
    result = result.replace("{{definitionExamples}}", lang.get("definitionExamples", ""))
    result = result.replace(
        "{{disambiguationExample}}", lang.get("disambiguationExample", "")
    )
    result = result.replace("{{phraseRules}}", lang.get("phraseRules", ""))
    result = result.replace("{{clozeExtractionRules}}", lang.get("clozeExtractionRules", ""))
    # Global substitutions
    result = result.replace("{{outputRules}}", _variables["outputRules"])
    result = result.replace("{{jsonOutputRule}}", _variables.get("jsonOutputRule", ""))
    return result


def get_system_prompts(
    transliteration: bool, language: dict[str, Any] | None = None
) -> dict[str, str]:
    """Get rendered system prompts for all modes."""
    et = _prompt_templates["englishToTarget"]
    return {
        "word": _render_prompt(_prompt_templates["word"]["system"], transliteration, language),
        "focusedWords": _render_prompt(
            _prompt_templates["focusedWords"]["system"], transliteration, language
        ),
        "englishToTarget": _render_prompt(et["system"], transliteration, language),
        "englishToTargetFocused": _render_prompt(
            et.get("system_focused", et["system"]), transliteration, language
        ),
        "sentence": _render_prompt(
            _prompt_templates["sentence"]["system"], transliteration, language
        ),
    }


def render_user_template(
    template_key: str,
    variables: dict[str, str],
    variant: str | None = None,
) -> str | None:
    """Render a user_template from a prompt file with variable substitution."""
    template = _prompt_templates.get(template_key)
    if not template:
        return None

    if variant == "focused" and template.get("user_template_focused"):
        template_str = template["user_template_focused"]
    elif template.get("user_template"):
        template_str = template["user_template"]
    else:
        return None

    result = template_str
    result = result.replace("{{word}}", variables.get("word", ""))
    user_context = variables.get("userContext", "")
    if user_context:
        result = result.replace("{{userContext}}", f"\n\n(User note: {user_context})")
    else:
        result = result.replace("{{userContext}}", "")
    result = result.replace("{{sentence}}", variables.get("sentence", ""))
    result = result.replace("{{highlightedWords}}", variables.get("highlightedWords", ""))
    return result


class PromptSelection:
    __slots__ = ("mode", "system_prompt", "user_message")

    def __init__(self, mode: str, system_prompt: str, user_message: str) -> None:
        self.mode = mode
        self.system_prompt = system_prompt
        self.user_message = user_message


def select_prompt(
    prompts: dict[str, str],
    new_message: str,
    *,
    highlighted_words: list[str] | None = None,
    user_context: str | None = None,
    mode: str | None = None,
) -> PromptSelection:
    """Classify input and select the appropriate prompt + user message.

    Matches Express selectPrompt() logic exactly.
    """
    trimmed = new_message.strip()
    is_english_to_target = mode == "english-to-target"
    is_single_word = " " not in trimmed and len(trimmed) < 30
    has_highlights = bool(highlighted_words and len(highlighted_words) > 0)

    if is_english_to_target and has_highlights:
        assert highlighted_words is not None
        rendered = render_user_template(
            "englishToTarget",
            {"sentence": new_message, "highlightedWords": ", ".join(highlighted_words)},
            "focused",
        )
        return PromptSelection(
            mode="english-to-target-focused",
            system_prompt=prompts["englishToTargetFocused"],
            user_message=(
                rendered
                or f"Sentence: {new_message}\n\nFocus words: {', '.join(highlighted_words)}"
            ),
        )

    if is_english_to_target:
        rendered = render_user_template(
            "englishToTarget",
            {"word": new_message, "userContext": user_context or ""},
        )
        return PromptSelection(
            mode="english-to-target",
            system_prompt=prompts["englishToTarget"],
            user_message=rendered or new_message,
        )

    if has_highlights:
        assert highlighted_words is not None
        rendered = render_user_template(
            "focusedWords",
            {"sentence": new_message, "highlightedWords": ", ".join(highlighted_words)},
        )
        return PromptSelection(
            mode="focused-words",
            system_prompt=prompts["focusedWords"],
            user_message=(
                rendered
                or f"Sentence: {new_message}\n\nFocus words: {', '.join(highlighted_words)}"
            ),
        )

    if is_single_word:
        rendered = render_user_template(
            "word",
            {"word": new_message, "userContext": user_context or ""},
        )
        return PromptSelection(
            mode="single-word",
            system_prompt=prompts["word"],
            user_message=rendered or new_message,
        )

    rendered = render_user_template(
        "sentence",
        {"sentence": new_message, "userContext": user_context or ""},
    )
    return PromptSelection(
        mode="sentence-translate",
        system_prompt=prompts["sentence"],
        user_message=rendered or new_message,
    )


def get_relemmatize_prompt(
    word: str, sentence: str | None = None, language: dict[str, Any] | None = None
) -> str:
    """Build the relemmatize prompt with word/context and language substitution."""
    lang = language or _get_default_language()
    context = f"\nContext sentence: {sentence}" if sentence else ""
    raw = (
        _prompt_templates["relemmatize"]["system"]
        .replace("{{word}}", word)
        .replace("{{context}}", context)
    )
    # Apply language substitutions
    raw = raw.replace("{{targetLanguage}}", lang["name"])
    raw = raw.replace("{{relemmatizeRules}}", lang.get("lemmaExamples", {}).get("relemmatize", ""))
    return raw


def get_lemmatize_batch_prompt(
    forms: list[dict[str, str]],
    language: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """Build the batch lemmatization prompt.

    Each entry in ``forms`` is ``{"surface": str, "sentence": str}``. The
    sentence is optional context for disambiguation. Returns
    ``(system_prompt, user_message)``.
    """
    lang = language or _get_default_language()
    template = _prompt_templates["lemmatizeBatch"]
    system_prompt = _render_prompt(template["system"], False, lang)

    seen_sentences: dict[str, int] = {}
    sentence_lines: list[str] = []
    form_lines: list[str] = []
    for entry in forms:
        surface = entry.get("surface", "")
        sentence = entry.get("sentence", "")
        if not surface:
            continue
        if sentence:
            if sentence not in seen_sentences:
                seen_sentences[sentence] = len(sentence_lines) + 1
                sentence_lines.append(f"{seen_sentences[sentence]}. {sentence}")
            form_lines.append(f"- {surface} (sentence {seen_sentences[sentence]})")
        else:
            form_lines.append(f"- {surface}")

    user_message = (
        template["user_template"]
        .replace("{{sentences}}", "\n".join(sentence_lines) if sentence_lines else "(none)")
        .replace("{{formsList}}", "\n".join(form_lines))
    )
    return system_prompt, user_message


def lemmatize_batch(
    forms: list[dict[str, str]],
    language: dict[str, Any] | None,
    cancel: threading.Event | None = None,
    plan: ai_circuit.Plan | None = None,
) -> tuple[dict[str, str], dict[str, Any] | None]:
    """Lemmatize a batch of (surface, sentence?) forms via one AI call.

    Returns ``(lemmas, usage)`` mapping surface → lemma; ``usage`` sums the
    primary call and any heal retry. Surfaces the AI drops fall back to
    themselves. Recording is done by the gateway.
    """
    from ._utils import parse_json_with_healing

    system_prompt, user_message = get_lemmatize_batch_prompt(forms, language)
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
    return lemmas, acc.total()


def get_translate_passage_prompt(
    sentences: list[str],
    passage: str,
    language: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """Build the translate-passage prompt.

    Returns (system_prompt, user_message). The system prompt is
    language-substituted; the user prompt includes the full passage as
    context and the numbered sentences to translate.
    """
    lang = language or _get_default_language()
    template = _prompt_templates["translatePassage"]
    system_prompt = _render_prompt(template["system"], False, lang)
    numbered = "\n".join(f"{i + 1}. {s}" for i, s in enumerate(sentences))
    user_message = (
        template["user_template"]
        .replace("{{passage}}", passage)
        .replace("{{numberedSentences}}", numbered)
    )
    return system_prompt, user_message


def get_distractor_prompt(
    word: str,
    sentence: str,
    definition: str,
    language: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """Build the distractor generation prompt.

    Returns (system_prompt, user_message) tuple. The system prompt names the
    target language so the model does not answer in English.
    """
    template = _prompt_templates["distractors"]
    system_prompt = _render_prompt(template["system"], False, language)
    user_message = (
        template["user_template"]
        .replace("{{word}}", word)
        .replace("{{sentence}}", sentence)
        .replace("{{definition}}", definition)
    )
    return system_prompt, user_message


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
    system_prompt, user_message = get_distractor_prompt(word, sentence, definition, language)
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


# --- Provider dispatch (all paid calls go through services/gateway.py) ---


def get_completion(
    system_prompt: str,
    user_message: str,
    *,
    purpose: str = "completion",
    cancel: threading.Event | None = None,
) -> str:
    return get_text_completion(system_prompt, user_message, purpose=purpose, cancel=cancel)["text"]


def get_json_completion(
    system_prompt: str,
    user_message: str,
    *,
    max_output_tokens: int = 4096,
    purpose: str = "json",
    cancel: threading.Event | None = None,
    plan: ai_circuit.Plan | None = None,
) -> dict[str, Any]:
    """Metered JSON completion -> ``{"text", "usage"}`` (usage already recorded)."""
    spec = gateway.CallSpec(
        "json", system_prompt, user_message, purpose, max_tokens=max_output_tokens
    )
    return gateway.call(spec, cancel, plan).as_dict()


def get_text_completion(
    system_prompt: str,
    user_message: str,
    *,
    purpose: str = "text",
    cancel: threading.Event | None = None,
) -> dict[str, Any]:
    """Metered plain-text completion -> ``{"text", "usage"}`` (usage already recorded)."""
    spec = gateway.CallSpec("text", system_prompt, user_message, purpose)
    return gateway.call(spec, cancel).as_dict()


def reset_clients() -> None:
    gateway.reset_clients()
    from . import tts as _tts

    _tts.reset_clients()


def parse_json_response(raw: str) -> Any:
    """Strip markdown code fences and parse JSON."""
    stripped = re.sub(r"^```(?:json)?\s*\n?", "", raw, count=1)
    stripped = re.sub(r"\n?```\s*$", "", stripped, count=1)
    return json.loads(stripped)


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
    template = _prompt_templates["photoExtract"]
    system_prompt = _render_prompt(template["system"], False, language)
    user_message = template.get("user_template", "Extract vocabulary from this image.")
    if instructions:
        user_message += (
            "\n\nIMPORTANT — follow these additional instructions"
            f" strictly:\n{instructions}"
        )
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
    for item in pairs:
        if isinstance(item, dict) and item.get("word"):
            definition = str(item.get("definition", "")).strip()
            # Strip English articles from definitions
            lower_def = definition.lower()
            for article in ("the ", "a ", "an "):
                if lower_def.startswith(article):
                    definition = definition[len(article):]
                    break
            validated.append({
                "word": str(item["word"]).strip(),
                "definition": definition,
            })

    return {"pairs": validated, "usage": result.get("usage")}


def get_cloze_transcription(
    image_base64: str, mime_type: str, cancel: threading.Event | None = None
) -> dict[str, Any]:
    """Transcribe a fill-in-the-blank exercise image to structured text.

    Uses the configured vision model. Returns {"transcription": str, "usage": {...}}.
    """
    template = _prompt_templates["photoClozeTranscribe"]
    system_prompt = template["system"]
    user_message = template.get(
        "user_template", "Transcribe this textbook exercise page."
    )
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


def build_cloze_extract_prompt(
    transcription: str,
    language: dict[str, Any],
    transliteration: bool,
) -> tuple[str, str]:
    """Build the text prompt that turns a transcription into ClozeItem JSON.

    Returns (system_prompt, user_message).
    """
    template = _prompt_templates["photoClozeExtract"]
    system_prompt = _render_prompt(template["system"], transliteration, language)
    user_message = template["user_template"].replace(
        "{{transcription}}", transcription
    )
    return system_prompt, user_message


def build_photo_generate_prompt(
    pairs: list[dict[str, str]],
    language: dict[str, Any],
    transliteration: bool,
) -> tuple[str, str]:
    """Build a prompt to generate flashcards for a batch of word+definition pairs.

    Returns (system_prompt, user_message).
    """
    template = _prompt_templates["photoGenerate"]
    system_prompt = _render_prompt(template["system"], transliteration, language)

    word_lines = []
    for p in pairs:
        word_lines.append(f"- {p['word']}: {p.get('definition', '')}")
    word_list = "\n".join(word_lines)

    user_message = template["user_template"].replace("{{wordList}}", word_list)
    return system_prompt, user_message


def build_pdf_scout_prompt(
    sections: list[dict[str, Any]],
    language: dict[str, Any],
) -> tuple[str, str]:
    """Build the PDF scout prompt — classifies a list of structural sections.

    Input: list of PdfSection-shaped dicts (id, heading, pageStart, pageEnd,
    bodySnippet, fontProfile). Output expected from AI: one ScoutedSection per
    section with contentType, suggestedTags, worthExtracting, confidence,
    relatedTo.
    """
    template = _prompt_templates["pdfScout"]
    system_prompt = _render_prompt(template["system"], False, language)
    outline_json = json.dumps(sections, ensure_ascii=False, indent=2)
    user_message = template["user_template"].replace("{{outline}}", outline_json)
    return system_prompt, user_message


def build_pdf_vocab_extract_prompt(
    section_text: str,
    language: dict[str, Any],
) -> tuple[str, str]:
    """Build the PDF vocab-extract prompt — text block of pairs → VocabPair[]."""
    template = _prompt_templates["pdfVocabExtract"]
    system_prompt = _render_prompt(template["system"], False, language)
    user_message = template["user_template"].replace("{{sectionText}}", section_text)
    return system_prompt, user_message


def build_pdf_passage_extract_prompt(
    passage_text: str,
    glossary_text: str,
    language: dict[str, Any],
    transliteration: bool,
) -> tuple[str, str]:
    """Build the PDF passage-extract prompt — passage + optional glossary → cards."""
    template = _prompt_templates["pdfPassageExtract"]
    system_prompt = _render_prompt(template["system"], transliteration, language)
    user_message = (
        template["user_template"]
        .replace("{{passageText}}", passage_text)
        .replace("{{glossaryText}}", glossary_text or "(no glossary provided)")
    )
    return system_prompt, user_message
