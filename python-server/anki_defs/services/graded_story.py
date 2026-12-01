"""Graded-reader helpers: the model's word list, the code-decided new words, TTS clips.

Pure functions (no network, no paid calls); ``routes/story.py`` orchestrates them around
the single ``ai.generate_graded_story`` call.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from . import lemma_index
from .headwords import KnownWords, normalize_word, tokenize
from .known_check import Matcher, classify, new_words
from .limits import STORY
from .tts import MAX_SPEAK_CHARS

STORY_LENGTHS: tuple[int, ...] = tuple(STORY["lengths"])
# a deck with fewer known words cannot support a graded story
MIN_KNOWN_WORDS: int = STORY["minKnownWords"]
# Hard cap on the studied words in one prompt. Ian's deck is ~2,650 headwords plus forms
# (about 10-12k input tokens); 4,000 words is ~1.5x that, about 16k tokens, so one call stays
# at roughly half a cent of input even for a much larger deck.
MAX_PROMPT_WORDS: int = STORY["maxPromptWords"]
MAX_PARAGRAPHS: int = STORY["maxParagraphs"]
MAX_NEW_WORDS: int = STORY["maxNewWords"]  # a safety bound on the code-computed list, not a target

# Sentence ends in Latin, Bangla/Devanagari danda, Arabic, ellipsis; closing quotes and
# brackets after the mark belong to the sentence.
_SENTENCE_END = re.compile(r"[.!?…।॥؟][\"'”’)\]]*\s+")


def _sentences(text: str) -> list[str]:
    """``text`` cut after each sentence end, keeping every character."""
    pieces: list[str] = []
    start = 0
    for m in _SENTENCE_END.finditer(text):
        pieces.append(text[start : m.end()])
        start = m.end()
    pieces.append(text[start:])
    return pieces


def prompt_words(known: KnownWords) -> list[str]:
    """The studied words shown to the model: all of them, deduplicated and sorted.

    The sort makes the prompt identical for the same deck state, so the provider's implicit
    prefix cache can hit when the user taps "Try again". At most ``MAX_PROMPT_WORDS``: when
    the deck is larger, the most recently studied headwords are kept (``known`` arrives
    recent-first, headwords before sentence forms), then the result is sorted.
    """
    seen: set[str] = set()
    kept: list[str] = []
    for word in (*known.headwords, *known.forms):
        text = unicodedata.normalize("NFC", word.strip())
        key = normalize_word(text)
        if key and key not in seen:
            seen.add(key)
            kept.append(text)
        if len(kept) >= MAX_PROMPT_WORDS:
            break
    return sorted(kept, key=normalize_word)


def code_new_words(
    paragraphs: list[str],
    matcher: Matcher,
    language_code: str,
    glosses: list[dict[str, str]],
) -> list[dict[str, str]]:
    """The story's new words as decided by code, glossed from the model's list. Free.

    Each unique token is checked against the studied set, the language's suffix rules and
    the lemma cache. A token with no cached dictionary form cannot be resolved without a
    paid lemmatize, so it counts as new here; the Reader's comprehensibility check resolves
    it. ``glosses`` is the model's ``[{word, gloss}]`` and supplies glosses only.
    """
    seen: dict[str, str] = {}
    for paragraph in paragraphs:
        for token in tokenize(paragraph):
            seen.setdefault(token, token)
    result = classify(
        seen,
        matcher,
        lambda s: lemma_index.cached_lemma(language_code, s),
        lambda s: lemma_index.is_name(language_code, s),
    )
    new_surfaces = [t for t in seen if t in result.unknown or t in result.pending]
    lemmas = {t: result.unknown.get(t, t) for t in new_surfaces}
    return new_words(new_surfaces, lemmas, glosses)[:MAX_NEW_WORDS]


def split_paragraph(text: str, cap: int = MAX_SPEAK_CHARS) -> list[str]:
    """Split ``text`` into pieces of at most ``cap`` characters at sentence boundaries.

    Sentences are packed greedily; a single sentence over the cap is cut at the last
    whitespace before it (hard cut only when it has none).
    """
    text = text.strip()
    if len(text) <= cap:
        return [text] if text else []
    pieces: list[str] = []
    current = ""
    for sentence in _sentences(text):
        sentence = sentence.strip()
        while len(sentence) > cap:
            cut = sentence.rfind(" ", 0, cap)
            cut = cut if cut > 0 else cap
            if current:
                pieces.append(current)
                current = ""
            pieces.append(sentence[:cut].strip())
            sentence = sentence[cut:].strip()
        if not sentence:
            continue
        if current and len(current) + 1 + len(sentence) > cap:
            pieces.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        pieces.append(current)
    return pieces


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def clean_story(parsed: Any) -> dict[str, Any]:
    """Validate the model's JSON and return ``{title, titleTranslation, paragraphs, newWords}``.

    Every paragraph in the result fits one TTS clip. Raises ``ValueError`` (with a message
    fit to show the user) when the reply has no usable story.
    """
    if not isinstance(parsed, dict):
        raise ValueError("The model's reply was not a story. Try again.")
    raw_paragraphs = parsed.get("paragraphs")
    if not isinstance(raw_paragraphs, list):
        raise ValueError("The model's reply had no paragraphs. Try again.")

    paragraphs: list[str] = []
    for item in raw_paragraphs:
        paragraphs.extend(split_paragraph(_text(item)))
    if not paragraphs:
        raise ValueError("The model returned an empty story. Try again.")
    paragraphs = paragraphs[:MAX_PARAGRAPHS]

    new_words: list[dict[str, str]] = []
    seen: set[str] = set()
    raw_new = parsed.get("newWords")
    for item in raw_new if isinstance(raw_new, list) else []:
        if not isinstance(item, dict):
            continue
        word, gloss = _text(item.get("word")), _text(item.get("gloss"))
        if word and word.casefold() not in seen:
            seen.add(word.casefold())
            new_words.append({"word": word, "gloss": gloss})
    new_words = new_words[:MAX_NEW_WORDS]

    return {
        "title": _text(parsed.get("title")) or paragraphs[0][:40],
        "titleTranslation": _text(parsed.get("titleTranslation")),
        "paragraphs": paragraphs,
        "newWords": new_words,
    }
