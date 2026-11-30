"""Prompt loading, rendering and building (no network, no paid calls).

Loads the templates in shared/prompts/*.json, substitutes language and global
variables, and builds the ``(system_prompt, user_message)`` pairs that
``ai.py`` sends through the gateway. ``select_prompt`` matches Express
selectPrompt() logic.
"""

from __future__ import annotations

import json
from typing import Any

from ..config import PROMPTS_DIR
from . import language_resolver
from .language_resolver import get_default_language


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
        "gradedStory": _load_json("graded-story.json"),
        "readerTranscribe": _load_json("reader-transcribe.json"),
        "textTitle": _load_json("text-title.json"),
        "shortenSentence": _load_json("shorten-sentence.json"),
    }


# Cached at startup; reload_prompts() refreshes from disk
_variables: dict[str, Any] = _load_variables()
_prompt_templates: dict[str, Any] = _load_all_prompts()


def reload_prompts() -> None:
    """Reload prompt templates, variables, and languages from disk."""
    global _variables, _prompt_templates
    _variables = _load_variables()
    language_resolver.reload_languages()
    _prompt_templates = _load_all_prompts()


def _render_prompt(
    template: str, transliteration: bool, language: dict[str, Any] | None = None
) -> str:
    """Apply variable and language substitutions to a prompt template."""
    lang = language or get_default_language()
    key = "true" if transliteration else "false"
    # Shared rule blocks first: they contain language placeholders themselves.
    result = template.replace("{{shortenRules}}", _variables.get("shortenRules", ""))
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
    result = result.replace("{{shortenRequest}}", variables.get("shortenRequest", ""))
    return result


# A sentence longer than this many words gets a shortened version on each card.
SHORTEN_MIN_WORDS = 12


def _shorten_request(sentence: str) -> str:
    """The user-message line asking for shortened sentences, or "" for a short sentence."""
    count = len(sentence.split())
    if count <= SHORTEN_MIN_WORDS:
        return ""
    template = _prompt_templates["focusedWords"].get("shorten_request", "")
    return template.replace("{{wordCount}}", str(count))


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
            {
                "sentence": new_message,
                "highlightedWords": ", ".join(highlighted_words),
                "shortenRequest": _shorten_request(new_message),
            },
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
    lang = language or get_default_language()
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


def get_shorten_prompt(
    sentence: str,
    word: str,
    *,
    previous: str | None = None,
    note: str | None = None,
    language: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """``(system, user)`` for re-making a card's shortened sentence.

    ``previous`` is the shortening the user wants replaced; ``note`` is their hint.
    """
    template = _prompt_templates["shortenSentence"]
    system = _render_prompt(template["system"], False, language)
    user = (
        template["user_template"]
        .replace("{{sentence}}", sentence)
        .replace("{{word}}", word)
        .replace("{{previous}}", f"\n\nPrevious attempt: {previous}" if previous else "")
        .replace("{{userContext}}", f"\n\n(User note: {note})" if note else "")
    )
    return system, user


def get_lemmatize_batch_prompt(
    forms: list[dict[str, str]],
    language: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """Build the batch lemmatization prompt.

    Each entry in ``forms`` is ``{"surface": str, "sentence": str}``. The
    sentence is optional context for disambiguation. Returns
    ``(system_prompt, user_message)``.
    """
    lang = language or get_default_language()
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


def get_graded_story_prompt(
    known_words: list[str],
    length_words: int,
    target_known_pct: int,
    level: str,
    topic: str = "",
    target_words: list[str] | None = None,
    language: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """Build the graded-story prompt. Returns ``(system_prompt, user_message)``.

    Built for the provider's implicit prefix cache: the system prompt depends only on the
    language, and the user message starts with the known-word list (``known_words`` must
    arrive sorted, see ``graded_story.prompt_words``), so "Try again" with the same deck
    shares one long prefix. Everything that varies per request comes after the list.
    """
    lang = language or get_default_language()
    template = _prompt_templates["gradedStory"]
    system_prompt = _render_prompt(template["system"], False, lang)
    user_message = (
        template["user_template"]
        .replace("{{levelDescriptor}}", template["levels"][level])
        .replace("{{lengthWords}}", str(length_words))
        .replace("{{targetKnownPct}}", str(target_known_pct))
        .replace("{{level}}", level)
        .replace("{{topic}}", topic or "(your choice)")
        .replace("{{targetWords}}", ", ".join(target_words) if target_words else "(none)")
        .replace("{{knownCount}}", str(len(known_words)))
        .replace("{{knownWords}}", ", ".join(known_words))
    )
    return system_prompt, user_message


def build_reader_transcribe_prompt(language: dict[str, Any] | None = None) -> tuple[str, str]:
    """Build the page-photo transcription prompt for the Reader. ``(system, user)``."""
    lang = language or get_default_language()
    template = _prompt_templates["readerTranscribe"]
    return _render_prompt(template["system"], False, lang), template["user_template"]


TITLE_SOURCE_CHARS = 1_500


def build_text_title_prompt(
    text: str, language: dict[str, Any] | None = None
) -> tuple[str, str]:
    """The title-suggestion prompt for a Text's first page (its start only). ``(system, user)``."""
    lang = language or get_default_language()
    template = _prompt_templates["textTitle"]
    user = template["user_template"].replace("{{text}}", text[:TITLE_SOURCE_CHARS])
    return _render_prompt(template["system"], False, lang), user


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
    lang = language or get_default_language()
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


def build_photo_extract_prompt(
    instructions: str = "", language: dict[str, Any] | None = None
) -> tuple[str, str]:
    """Build the photo vocab-extraction prompt; ``language`` None = primary language."""
    template = _prompt_templates["photoExtract"]
    system_prompt = _render_prompt(template["system"], False, language)
    user_message = template.get("user_template", "Extract vocabulary from this image.")
    if instructions:
        user_message += (
            "\n\nIMPORTANT — follow these additional instructions"
            f" strictly:\n{instructions}"
        )
    return system_prompt, user_message


def build_cloze_transcribe_prompt() -> tuple[str, str]:
    """Build the (language-independent) cloze-exercise transcription prompt."""
    template = _prompt_templates["photoClozeTranscribe"]
    user_message = template.get("user_template", "Transcribe this textbook exercise page.")
    return template["system"], user_message
