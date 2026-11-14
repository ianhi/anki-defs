"""Known/new is decided by code: is a passage word one the learner has studied?

Free and deterministic (no AI call). A token is known when

1. it is in the studied set (headwords of notes with a card out of the new queue, plus
   sentence forms from those notes), or
2. it is a studied word plus an inflectional suffix (``বাদামগুলো`` from ``বাদাম``), or
   a studied word plus a derivational suffix in either direction (``সতর্ক`` <-> ``সতর্কতা``), or
3. it is a name: a proper name the lemmatizer flagged, or a word the user marked "Name"
   (``lemma_index.is_name``). A name is neither known nor new: never highlighted and left
   out of the known share;
4. its dictionary form (from the lemma cache, ``lemma_index``) satisfies 1 or 2.

Suffix matching runs only against the studied set, never the whole deck, and the stem left
after removing the suffix must be at least ``MIN_STEM_GRAPHEMES`` grapheme clusters, contain
no space and not end in a virama. Suffixes are listed per language in
``shared/languages/*.json``: ``knownSuffixes`` (inflection, forward only) and
``derivedSuffixes`` (both directions).
Everything is compared in NFC (``headwords.normalize_word``).

Both the story route (a free first pass over the generated text) and the comprehensibility
route (the same check plus, for words never lemmatized, one cached lemmatize call) use this
module, so there is one definition of "new".
"""

from __future__ import annotations

import unicodedata
from collections.abc import Callable, Iterable, Mapping
from typing import Any, NamedTuple

from . import lemma_index
from .headwords import KnownWords, normalize_word, studied_words

MIN_STEM_GRAPHEMES = 2
# A model gloss for "X" is attached to a code-new word that shares X as a stem when the two
# differ by at most this many characters (e.g. gloss "ভিড়" for the surface "ভিড়ে").
_GLOSS_STEM_SLACK = 4


def grapheme_count(text: str) -> int:
    """Approximate count of user-perceived characters (grapheme clusters).

    A combining mark, ZWJ/ZWNJ, or any letter following a virama joins the previous
    cluster, so Bangla ``ক্ষ`` (one conjunct) or ``কি`` (consonant + vowel sign) count once.
    """
    count = 0
    joined = False  # the previous character was a virama: the next letter joins it
    for ch in text:
        if unicodedata.category(ch)[0] == "M" or ch in "‌‍" or joined:
            joined = unicodedata.combining(ch) == 9
            count = max(count, 1)
            continue
        count += 1
        joined = False
    return count


def language_suffixes(language: dict[str, Any] | None, key: str = "knownSuffixes") -> list[str]:
    """The language's suffix list under ``key`` (empty when the language defines none).

    ``knownSuffixes``: inflectional, one direction. ``derivedSuffixes``: both directions.
    """
    raw = (language or {}).get(key) or []
    return [s for s in raw if isinstance(s, str) and s]


def matcher_for(studied: Iterable[str], language: dict[str, Any] | None) -> Matcher:
    """A :class:`Matcher` over ``studied`` with the language's two suffix lists."""
    return Matcher(
        studied,
        language_suffixes(language),
        language_suffixes(language, "derivedSuffixes"),
    )


def _clean_cut(stem: str, suffix: str, derived: bool) -> bool:
    """True when ``stem`` is a sound stem to take ``suffix`` off.

    Never in a multi-word entry (no space), never leaving a stem that ends in a virama
    (that would cut through a conjunct: ``মিষ্টি`` is not ``মিষ্`` + ``টি``), and at least
    ``MIN_STEM_GRAPHEMES`` clusters. A derived suffix must also start with a letter, not a
    combining mark, and leave a stem that ends in a letter (a stem ending in a vowel sign,
    like ``কলকা`` from ``কলকাতা``, is a word-internal cut). Inflectional vowel-sign
    suffixes such as ``ে`` do start with a mark and are allowed.
    """
    if " " in stem or unicodedata.combining(stem[-1:]) == 9:
        return False
    if derived and "M" in (unicodedata.category(suffix[:1])[0], unicodedata.category(stem[-1:])[0]):
        return False
    return grapheme_count(stem) >= MIN_STEM_GRAPHEMES


class Matcher:
    """Answers "is this token known?" against a studied set and two suffix lists.

    ``suffixes`` (inflection: case, classifier, plural) apply in one direction only:
    token = studied + suffix. ``derived_suffixes`` (derivation, e.g. ``সতর্ক`` / ``সতর্কতা``)
    apply in both. The reverse direction is limited to derived suffixes because a word-final
    letter (``র``, ``ে``) would otherwise "find" stems like ``অজগ`` in ``অজগর``.
    """

    def __init__(
        self,
        studied: Iterable[str],
        suffixes: Iterable[str] = (),
        derived_suffixes: Iterable[str] = (),
    ) -> None:
        self.studied = frozenset(normalize_word(w) for w in studied)
        inflected = {normalize_word(s) for s in suffixes if s}
        self._derived = {normalize_word(s) for s in derived_suffixes if s}
        self.suffixes = sorted(inflected | self._derived, key=lambda s: (-len(s), s))
        # stem -> a studied word equal to stem + derived suffix (the token is the shorter form).
        self._stems: dict[str, str] = {}
        for word in sorted(self.studied):
            for suffix in self._derived:
                if word.endswith(suffix) and len(word) > len(suffix):
                    stem = word[: -len(suffix)]
                    if _clean_cut(stem, suffix, True):
                        self._stems.setdefault(stem, word)

    def match(self, token: str) -> tuple[str, str] | None:
        """``(kind, studied word)`` when ``token`` is known, else ``None``.

        ``kind`` is ``"studied"`` (exact), ``"suffix"`` (token = studied + suffix) or
        ``"stem"`` (studied = token + derived suffix).
        """
        t = normalize_word(token)
        if t in self.studied:
            return ("studied", t)
        for suffix in self.suffixes:
            if t.endswith(suffix) and len(t) > len(suffix):
                stem = t[: -len(suffix)]
                if stem in self.studied and _clean_cut(stem, suffix, suffix in self._derived):
                    return ("suffix", stem)
        longer = self._stems.get(t)
        if longer is not None:
            return ("stem", longer)
        return None

    def is_known(self, token: str) -> bool:
        return self.match(token) is not None


def studied_set(known: KnownWords, language: dict[str, Any] | None) -> frozenset[str]:
    """Studied words in comparison form, plus cached dictionary forms of the studied headwords.

    The second part matters for a deck that stores *inflected* headwords: with the opt-in
    deck lemma index their lemmas are cached, and a passage lemma then matches.
    """
    code = lemma_index.language_code(language)
    return studied_words(known) | lemma_index.lemmas_of(code, known.headwords)


class Classified(NamedTuple):
    """The outcome of :func:`classify` for a set of unique surfaces."""

    known: dict[str, str]  # surface -> dictionary form
    unknown: dict[str, str]  # surface -> dictionary form, for resolved words that are new
    pending: list[str]  # surfaces with no cached dictionary form: a lemmatize would decide
    names: list[str]  # surfaces that are names or ignored: neither known nor new


def classify(
    surfaces: Iterable[str],
    matcher: Matcher,
    lemma_for: Callable[[str], str | None],
    is_name: Callable[[str], bool] = lambda _s: False,
) -> Classified:
    """Sort ``surfaces`` into known / new / name / needs-lemmatize without any AI.

    A surface the matcher knows is its own dictionary form. A name (``is_name``) is set aside
    before any lemma lookup, so it never becomes pending. Otherwise ``lemma_for(surface)``
    (the lemma cache; ``None`` when never lemmatized) is checked the same way; a surface with
    no lemma is ``pending``.
    """
    known: dict[str, str] = {}
    unknown: dict[str, str] = {}
    pending: list[str] = []
    names: list[str] = []
    for surface in surfaces:
        hit = matcher.match(surface)
        if hit is not None:
            # An inflected surface maps to the studied stem it was built from.
            known[surface] = hit[1] if hit[0] == "suffix" else surface
            continue
        if is_name(surface):
            names.append(surface)
            continue
        lemma = lemma_for(surface)
        if lemma is None:
            pending.append(surface)
        elif matcher.is_known(lemma):
            known[surface] = lemma
        else:
            unknown[surface] = lemma
    return Classified(known, unknown, pending, names)


def _related(a: str, b: str) -> bool:
    """True when the shorter of ``a``/``b`` is a stem of the other (see ``_GLOSS_STEM_SLACK``)."""
    short, long = sorted((a, b), key=len)
    return (
        long.startswith(short)
        and len(long) - len(short) <= _GLOSS_STEM_SLACK
        and grapheme_count(short) >= MIN_STEM_GRAPHEMES
    )


def new_words(
    surfaces: Iterable[str],
    lemmas: Mapping[str, str],
    glosses: Iterable[Mapping[str, str]],
) -> list[dict[str, str]]:
    """``[{word, gloss}]`` for the new ``surfaces``: one entry per dictionary form, in order.

    ``word`` is the surface's dictionary form from ``lemmas`` (the surface itself when it has
    none). ``glosses`` is a list of ``{word, gloss}`` (the model's, or an earlier result): it
    only supplies the gloss text, matched on the word or the surface exactly, else on a shared
    stem. A new word with no gloss is still listed, with ``gloss`` empty.
    """
    gloss_by_word: dict[str, str] = {}
    for entry in glosses:
        word, gloss = entry.get("word", ""), entry.get("gloss", "")
        if word and gloss:
            gloss_by_word.setdefault(normalize_word(word), gloss)

    result: list[dict[str, str]] = []
    seen: set[str] = set()
    for surface in surfaces:
        word = lemmas.get(surface) or surface
        key = normalize_word(word)
        if key in seen:
            continue
        seen.add(key)
        surface_key = normalize_word(surface)
        gloss = gloss_by_word.get(key) or gloss_by_word.get(surface_key)
        if gloss is None:
            gloss = next(
                (
                    g
                    for k, g in gloss_by_word.items()
                    if _related(k, key) or _related(k, surface_key)
                ),
                "",
            )
        result.append({"word": word, "gloss": gloss})
    return result
