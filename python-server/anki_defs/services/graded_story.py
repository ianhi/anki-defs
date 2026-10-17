"""Graded-reader helpers: sample known words, validate the model's story, fit TTS clips.

Pure functions (no network, no paid calls); ``routes/story.py`` orchestrates them around
the single ``ai.generate_graded_story`` call.
"""

from __future__ import annotations

import random
import re
from typing import Any

from .headwords import KnownWords
from .tts import MAX_SPEAK_CHARS

STORY_LENGTHS = (80, 150, 300)
MIN_KNOWN_WORDS = 30  # a deck with fewer known words cannot support a graded story
SAMPLE_SIZE = 450  # known headwords sent to the model (300-600 is the working range)
RECENT_SHARE = 150  # of those, up to this many come from the head (recently reviewed first)
MAX_PARAGRAPHS = 40
MAX_NEW_WORDS = 60

# Sentence ends in Latin, Bangla/Devanagari danda, ellipsis; closing quotes stay attached.
_SENTENCE_END = re.compile(r"(?<=[.!?…।॥؟])[\"'”’)\]]*\s+")


def sample_known_words(known: KnownWords, rng: random.Random | None = None) -> list[str]:
    """Pick the words shown to the model: the recent head first, then a random fill of
    headwords, then the sentence forms (pronouns, particles), all of them.

    Headwords arrive recently-reviewed first (``AnkiBackend.known_words``). At most
    ``SAMPLE_SIZE`` headwords are returned (a smaller list whole), then the capped
    ``forms`` (most frequent first).
    """
    words = known.headwords
    if len(words) <= SAMPLE_SIZE:
        sample = list(words)
    else:
        rng = rng or random.Random()
        head = words[:RECENT_SHARE]
        rest = words[RECENT_SHARE:]
        sample = head + rng.sample(rest, SAMPLE_SIZE - len(head))
    return sample + known.forms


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
    for sentence in _SENTENCE_END.split(text):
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
