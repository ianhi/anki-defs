"""Note type definitions and per-language model rendering.

Loads `shared/data/note-types.json` (the source of truth for which fields,
CSS, and card templates each card type uses) and exposes helpers to:

- Build the concrete model definition (model name, fields, css, templates)
  for a given language by substituting `{{LOCALE}}` in template strings.
- Convert a domain card payload into the field map for a specific card type.

The client never sends raw field maps -- it sends a `CreateNoteRequest`-style
payload and the server routes that through `render_note_type` +
`build_card_fields` to decide what ends up in Anki.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any, Literal

from ..config import DATA_DIR

CardType = Literal["vocab", "cloze", "mcCloze"]

_CARD_TYPES: tuple[CardType, ...] = ("vocab", "cloze", "mcCloze")

_note_types_cache: dict[str, Any] | None = None


def _load_note_types() -> dict[str, Any]:
    """Load note-types.json once and cache the parsed result."""
    global _note_types_cache
    if _note_types_cache is None:
        with open(DATA_DIR / "note-types.json", encoding="utf-8") as f:
            _note_types_cache = json.load(f)
    assert _note_types_cache is not None
    return _note_types_cache


def get_note_type_definition(card_type: CardType) -> dict[str, Any]:
    """Return the raw note-type definition from shared/data/note-types.json."""
    data = _load_note_types()
    if card_type not in data:
        raise ValueError(f"Unknown card type: {card_type}")
    return data[card_type]


def all_card_types() -> tuple[CardType, ...]:
    return _CARD_TYPES


def locale_for_anki(ttslocale: str) -> str:
    """Convert a BCP-47 locale (bn-IN) to Anki's underscore form (bn_IN)."""
    return ttslocale.replace("-", "_")


def _substitute_locale(text: str, anki_locale: str) -> str:
    return text.replace("{{LOCALE}}", anki_locale)


def render_note_type(
    card_type: CardType,
    language: dict[str, Any],
    note_type_prefix: str,
    anki_tts_locale_override: str | None = None,
) -> dict[str, Any]:
    """Return a concrete, ready-to-create Anki model definition for a language.

    The returned dict has keys: ``modelName``, ``fields``, ``css``, ``isCloze``,
    ``templates`` (list of ``{"Name", "Front", "Back"}``).

    ``anki_tts_locale_override`` lets the user pin a different locale for the
    Anki TTS template tag, e.g. an ``es-MX`` deck whose voices are installed
    under ``es_US``. Accepts either ``es_US`` or ``es-US`` form.
    """
    definition = get_note_type_definition(card_type)
    code = language["code"]
    tts_locale = anki_tts_locale_override or language.get("ttsLocale") or code
    anki_locale = locale_for_anki(tts_locale)

    suffix = definition.get("modelNameSuffix", "")
    model_name = f"{note_type_prefix}-{code}{suffix}"

    version = definition.get("version", 0)
    tag = (
        f"<!-- card-template:v{version}"
        " \u2014 do not delete, used for auto-updating -->\n"
    )

    templates: list[dict[str, str]] = []
    for tmpl in definition["templates"]:
        templates.append(
            {
                "Name": tmpl["name"],
                "Front": tag + _substitute_locale(tmpl["front"], anki_locale),
                "Back": tag + _substitute_locale(tmpl["back"], anki_locale),
            }
        )

    return {
        "modelName": model_name,
        "version": version,
        "fields": list(definition["fields"]),
        "css": definition["css"],
        "isCloze": bool(definition.get("isCloze", False)),
        "templates": templates,
    }


_VERSION_RE = re.compile(r"<!--\s*card-template:v(\d+)\b")


def extract_template_version(template_text: str) -> int | None:
    """Extract the version number from a card-template version comment.

    Returns ``None`` if no version tag is found (pre-versioning template).
    """
    m = _VERSION_RE.search(template_text)
    return int(m.group(1)) if m else None


_BOLD_RE = re.compile(r"\*\*([^*]+)\*\*")


def _md_to_html(text: str) -> str:
    """Convert markdown bold (**foo**) to <b> tags. Anki renders fields as HTML."""
    return _BOLD_RE.sub(r"<b>\1</b>", text)


_CLOZE_RE = re.compile(r"\{\{c\d+::(.*?)(?:::.*?)?\}\}")


def cloze_text(word: str, example: str, *, single_card: bool = False) -> str:
    """The ``Text`` field of a cloze note: the sentence with its ``{{cN::...}}`` blanks.

    Callers send either ready-made cloze markup (photo cloze sends it as
    ``word``, next to the plain sentence) or an example sentence whose target
    word is marked ``**like this**`` (chat cards). Each marked span becomes its
    own blank (c1, c2, ...); ``single_card`` puts them all in c1, for a note
    that must stay one card (multiple choice has a single answer).

    Raises ``ValueError`` when nothing is marked: Anki cannot make a cloze
    card without a blank, and its own error for that is obscure.
    """
    for candidate in (example, word):
        if _CLOZE_RE.search(candidate):
            return candidate
    counter = iter(range(1, 1000))
    text, count = _BOLD_RE.subn(
        lambda m: f"{{{{c{1 if single_card else next(counter)}::{m.group(1)}}}}}", example
    )
    if count == 0:
        raise ValueError(
            "No word is marked in the example sentence, so there is nothing to blank out."
        )
    return text


def _plain_sentence(text: str) -> str:
    """Sentence as read aloud: cloze blanks filled in, bold markers dropped."""
    return _BOLD_RE.sub(r"\1", _CLOZE_RE.sub(r"\1", text))


def _flag(value: bool) -> str:
    """Anki uses non-empty strings as "true" for conditional fields."""
    return "1" if value else ""


def build_card_fields(
    card_type: CardType,
    *,
    word: str,
    definition: str,
    native_definition: str,
    example: str,
    translation: str,
    vocab_templates: dict[str, bool] | None = None,
    distractors: list[dict[str, str]] | None = None,
) -> dict[str, str]:
    """Build the field map for an Anki note from a domain card payload.

    For mcCloze cards, ``distractors`` (``{"word", "definition"}`` items, see
    ``ai.generate_distractors``) fill the Distractor1..3 fields; without them
    the card would offer the answer as its only choice.

    For vocab cards, ``vocab_templates`` toggles the EnableRecognition /
    EnableProduction / EnableListening gate fields. Callers should fall back
    to the global ``vocabCardTemplates`` setting before calling if nothing
    was overridden per-note.
    """
    example_html = _md_to_html(example)
    translation_html = _md_to_html(translation)

    if card_type == "vocab":
        tmpls = vocab_templates or {}
        return {
            "Word": word,
            "Definition": definition,
            "NativeDefinition": native_definition,
            "Example": example_html,
            "Translation": translation_html,
            "Image": "",
            "WordAudio": "",
            "ExampleAudio": "",
            "EnableRecognition": _flag(bool(tmpls.get("recognition", True))),
            "EnableProduction": _flag(bool(tmpls.get("production", False))),
            "EnableListening": _flag(bool(tmpls.get("listening", True))),
        }

    if card_type == "cloze":
        return {
            "Text": cloze_text(word, example),
            "English": translation_html,
            "FullSentence": _plain_sentence(example),
            "ShowEnglish": "",
            "Tense": "",
            "Image": "",
            "FullSentenceAudio": "",
        }

    if card_type == "mcCloze":
        options = list(distractors or [])[:3]
        options += [{}] * (3 - len(options))
        return {
            "Text": cloze_text(word, example, single_card=True),
            "FullSentence": _plain_sentence(example),
            "Answer": word,
            "AnswerDef": definition,
            "Distractor1": options[0].get("word", ""),
            "Distractor1Def": options[0].get("definition", ""),
            "Distractor2": options[1].get("word", ""),
            "Distractor2Def": options[1].get("definition", ""),
            "Distractor3": options[2].get("word", ""),
            "Distractor3Def": options[2].get("definition", ""),
            "Explanation": native_definition,
            "SentenceAnalysis": "",
            "Level": "",
            "Focus": "",
            "TatoebaID": "",
            "FullSentenceAudio": "",
            "AnswerAudio": "",
            "Distractor1Audio": "",
            "Distractor2Audio": "",
            "Distractor3Audio": "",
        }

    raise ValueError(f"Unknown card type: {card_type}")


def embed_audio_fields(
    fields: dict[str, str],
    card_type: CardType,
    word: str,
    example: str,
    generate_fn: Callable[[str], str | None],
) -> None:
    """Populate audio fields in-place using *generate_fn*.

    ``generate_fn(text)`` should return ``"[sound:filename.mp3]"`` on success
    or ``None`` on failure.  This function is backend-agnostic — the caller
    provides a *generate_fn* that handles TTS synthesis and media storage.
    """
    if card_type == "vocab":
        ref = generate_fn(word)
        if ref:
            fields["WordAudio"] = ref
        ref = generate_fn(example)
        if ref:
            fields["ExampleAudio"] = ref
    elif card_type in ("cloze", "mcCloze"):
        sentence = fields.get("FullSentence", "")
        ref = generate_fn(sentence)
        if ref:
            fields["FullSentenceAudio"] = ref
        if card_type == "mcCloze":
            answer = fields.get("Answer", "")
            ref = generate_fn(answer)
            if ref:
                fields["AnswerAudio"] = ref


def reset_cache() -> None:
    """Drop the cached note-types.json (used by tests)."""
    global _note_types_cache
    _note_types_cache = None
