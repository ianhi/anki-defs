"""Card extraction from AI responses — validation, Anki checking, preview building.

Ports Express cardExtraction.ts + addon card_extraction.py into shared service.
"""

from __future__ import annotations

import re
from typing import Any

MAX_SPELLING_CANDIDATES = 3


def _text(item: dict[str, Any], key: str) -> str:
    """A text field of a model reply: its string, or ``""`` when absent or not a string."""
    value = item.get(key)
    return value if isinstance(value, str) else ""


def _parse_spelling_candidates(raw: Any) -> list[dict[str, str]]:
    """Normalize the model's ``spellingCandidates`` into ``[{word, meaning}]`` (max 3).

    Fewer than two usable candidates means the model was not actually unsure, so
    the result is empty and the card is handled as usual.
    """
    if not isinstance(raw, list):
        return []
    out: list[dict[str, str]] = []
    for c in raw:
        if not isinstance(c, dict):
            continue
        word = _text(c, "word").strip()
        if not word or any(o["word"] == word for o in out):
            continue
        out.append({"word": word, "meaning": _text(c, "meaning").strip()})
    return out[:MAX_SPELLING_CANDIDATES] if len(out) >= 2 else []


def usable_shortening(item: dict[str, Any], full: str) -> tuple[str, str] | None:
    """The model's ``(shortenedSentence, shortenedTranslation)`` when usable, else ``None``.

    Usable means both are present, the shortened sentence still bolds the word,
    and it has fewer words than the full sentence ``full``.
    """
    short = _text(item, "shortenedSentence").strip()
    translation = _text(item, "shortenedTranslation").strip()
    if not short or not translation or "**" not in short:
        return None
    if len(short.split()) >= len(full.split()):
        return None
    return short, translation


def validate_card_responses(parsed: Any) -> list[dict[str, Any]]:
    """Validate a parsed AI response into card dicts. Raises if unrecoverable.

    A text field that is not a string (a number, ``null``, a list) reads as absent.
    """
    items = parsed if isinstance(parsed, list) else [parsed]
    cards = []
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            raise ValueError(f"Card {i}: expected object, got {type(item).__name__}")
        word = _text(item, "word").strip()
        # The model may omit meaningFound; only an explicit false means "not found".
        candidates = _parse_spelling_candidates(item.get("spellingCandidates"))
        # Ambiguous misspelling: never build a card from a guess.
        found = item.get("meaningFound") is not False and not candidates
        if not word and found:
            raise ValueError(f'Card {i}: missing "word" field')
        card: dict[str, Any] = {
            "word": word,
            "definition": _text(item, "definition"),
            "nativeDefinition": _text(item, "nativeDefinition"),
            "exampleSentence": _text(item, "exampleSentence"),
            "sentenceTranslation": _text(item, "sentenceTranslation"),
        }
        if not found:
            card["meaningFound"] = False
        if candidates:
            card["spellingCandidates"] = candidates
            card["misspelledWord"] = (_text(item, "misspelledWord") or word).strip()
        spelling = _text(item, "spellingCorrection")
        if spelling:
            card["spellingCorrection"] = spelling
        shortened = usable_shortening(item, card["exampleSentence"])
        if shortened:
            card["shortenedSentence"], card["shortenedTranslation"] = shortened
        cards.append(card)
    return cards


def split_not_found(
    cards: list[dict[str, Any]], inputs: list[str], *, english_input: bool
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Separate cards the model flagged ``meaningFound: false`` from real ones.

    Returns ``(found_cards, notices)``; each notice is ``{"word", "message"}``, plus
    ``spellingSuggestion`` (``{misspelled, candidates}``) when the model offered
    ``spellingCandidates`` instead of guessing.
    ``inputs`` are the user's words in request order, used when the model left
    ``word`` blank on a not-found entry.
    """
    found: list[dict[str, Any]] = []
    notices: list[dict[str, Any]] = []
    for i, card in enumerate(cards):
        if card.get("meaningFound", True):
            found.append(card)
            continue
        word = card.get("word") or (inputs[i] if i < len(inputs) else "")
        candidates = card.get("spellingCandidates")
        if candidates:
            misspelled = card.get("misspelledWord") or word
            notices.append(
                {
                    "word": word,
                    "message": f"\u201c{misspelled}\u201d isn't a recognized word.",
                    "spellingSuggestion": {"misspelled": misspelled, "candidates": candidates},
                }
            )
            continue
        if english_input:
            message = (
                f"\u201c{word}\u201d doesn't have a natural equivalent \u2014 no card generated."
            )
        else:
            message = f"Couldn't find a meaning for \u201c{word}\u201d \u2014 no card generated."
        notices.append({"word": word, "message": message})
    return found, notices


def apply_spelling_correction(sentence: str, correction: str) -> str:
    """Parse 'input → standard' and apply to sentence, preserving **bold** markers."""
    match = re.match(r"^(.+?)\s*→\s*(.+)$", correction)
    if not match:
        return sentence
    wrong = match.group(1)
    right = match.group(2)
    result = sentence.replace(wrong, right).replace(f"**{wrong}**", f"**{right}**")
    return result


# Standard field names used by the auto-created note types. Legacy notes
# that still use "Front" for the headword are handled as a fallback below.
_STANDARD_FIELDS: dict[str, tuple[str, ...]] = {
    "word": ("Word", "Front"),
    "definition": ("Definition",),
    "nativeDefinition": ("NativeDefinition",),
    "exampleSentence": ("Example",),
    "sentenceTranslation": ("Translation",),
}


def _note_to_card_content(note: dict[str, Any]) -> dict[str, str]:
    """Extract card content from an Anki note using the canonical field names."""
    fields = note.get("fields", {})

    def get_field(*candidates: str) -> str:
        for name in candidates:
            field_data = fields.get(name)
            if field_data:
                value = field_data.get("value", "")
                if value:
                    return value
        return ""

    return {key: get_field(*names) for key, names in _STANDARD_FIELDS.items()}


def inject_textbook_definitions(
    cards: list[dict[str, Any]],
    pairs: list[dict[str, str]],
) -> None:
    """Override LLM-generated definitions with user-verified textbook definitions.

    The LLM may lemmatize words (e.g. "ascensores" → "ascensor"), so we try
    exact match first, then fall back to checking if the card word is a
    substring of a textbook word (or vice versa) for inflected forms.
    """
    exact = {p["word"]: p.get("definition", "") for p in pairs}
    for card in cards:
        word = card.get("word", "")
        # Exact match (common case)
        tb_def = exact.get(word, "")
        # Fuzzy fallback: lemmatized word may differ from textbook form
        if not tb_def:
            word_lower = word.lower()
            for p in pairs:
                pw = p["word"].lower()
                if word_lower in pw or pw in word_lower:
                    tb_def = p.get("definition", "")
                    break
        if tb_def:
            card["definition"] = tb_def


def build_card_previews(
    cards: list[dict[str, Any]],
    target_deck: str,
    anki_results: dict[str, Any | None],
) -> list[dict[str, Any]]:
    """Build card preview dicts from parsed AI JSON cards + Anki duplicate checks."""
    previews = []
    for card in cards:
        word = card.get("word", "")
        existing_note = anki_results.get(word)

        existing_card = None
        if existing_note and existing_note.get("noteId", 0) != 0:
            existing_card = _note_to_card_content(existing_note)

        example_sentence = card.get("exampleSentence", "")
        spelling_correction = card.get("spellingCorrection")
        if spelling_correction and example_sentence:
            example_sentence = apply_spelling_correction(example_sentence, spelling_correction)

        preview: dict[str, Any] = {
            "word": word,
            "definition": card.get("definition", ""),
            "nativeDefinition": card.get("nativeDefinition", ""),
            "exampleSentence": example_sentence,
            "sentenceTranslation": card.get("sentenceTranslation", ""),
            "alreadyExists": existing_note is not None,
        }
        if spelling_correction:
            preview["spellingCorrection"] = spelling_correction
        shortened = card.get("shortenedSentence")
        if shortened:
            if spelling_correction:
                shortened = apply_spelling_correction(shortened, spelling_correction)
            preview["shortenedSentence"] = shortened
            preview["shortenedTranslation"] = card.get("shortenedTranslation", "")
        if existing_card:
            preview["existingCard"] = existing_card

        previews.append(preview)

    return previews
