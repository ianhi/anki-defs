"""Settings-aware language resolution: code or deck name -> language definition.

File-backed definitions come from ``languages.py``; custom languages and the
per-deck mapping come from settings. Deck hierarchy is walked (``A::B::C``
checks ``A::B::C``, then ``A::B``, then ``A``) before falling back to the
primary language (see ``primary_language_code``).
"""

from __future__ import annotations

from typing import Any

from . import languages
from .settings import get_settings

DEFAULT_LANGUAGE_CODE = "bn-IN"

# Cached at startup; reload_languages() refreshes from disk
_languages: dict[str, dict[str, Any]] = languages.load_all_languages()


def reload_languages() -> None:
    global _languages
    _languages = languages.load_all_languages()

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

    ``activeLanguage`` (the header's choice) when it is a listed language, else the first
    of ``languages``, else ``bn-IN``. (The client has the same rule in ``lib/languages.ts``.)
    """
    codes = [e["code"] for e in settings.get("languages") or [] if e.get("code")]
    active = settings.get("activeLanguage") or ""
    if active in codes:
        return str(active)
    return codes[0] if codes else DEFAULT_LANGUAGE_CODE


def _entry(settings: dict[str, Any], code: str) -> dict[str, Any]:
    for entry in settings.get("languages") or []:
        if entry.get("code") == code:
            return entry
    return {}


def chat_deck(settings: dict[str, Any], code: str | None = None) -> str:
    """The deck Chat adds cards to for language *code* (default: the primary language).

    ``""`` when the language has none set.
    """
    return str(_entry(settings, code or primary_language_code(settings)).get("chatDeck") or "")


def reader_deck(settings: dict[str, Any], code: str | None = None) -> str:
    """The deck Reader cards go to for language *code*: its Reader deck, else its Chat deck."""
    code = code or primary_language_code(settings)
    return str(_entry(settings, code).get("readerDeck") or "") or chat_deck(settings, code)


def language_root_decks(deck: str) -> list[str]:
    """Top-level decks that hold the language of *deck*, *deck*'s own root first.

    The language is the one *deck* is mapped to (``deckLanguages``, walking ``::`` ancestors;
    the primary language when unmapped). Every deck mapped to that language contributes its
    top-level deck, so cards studied in any of them are known and count as duplicates.
    """
    settings = get_settings()
    code = _code_for_deck(deck, settings) or primary_language_code(settings)
    own = deck.split("::", 1)[0]
    roots = [own] if own else []
    for mapped, mapped_code in (settings.get("deckLanguages") or {}).items():
        root = mapped.split("::", 1)[0]
        if mapped_code == code and root and root not in roots:
            roots.append(root)
    return roots


def get_default_language() -> dict[str, Any]:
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
