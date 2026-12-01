"""``"module.function"`` → a callable taking the case ``input``; neutral error kinds.

Every fixture's ``function`` must be here, and every entry must have a fixture file. The Kotlin
runner keeps the same registry (``android/core/src/test/.../conformance/Registry.kt``).
"""

from __future__ import annotations

import json

from anki_defs.services import headwords, known_check
from anki_defs.services import prompt_builder as pb
from anki_defs.services.http_errors import ClientError

from .runner import ROOT, ErrorMapper, Function, Json


def _client_error(e: Exception) -> dict[str, Json]:
    assert isinstance(e, ClientError)
    return {"kind": "client_error", "status": e.status}


def _known_vocabulary(i: Json) -> Json:
    known = headwords.known_vocabulary(i["notes"], i["rootDecks"], i["skipAscii"])
    return {"headwords": known.headwords, "forms": known.forms}


def _studied_words(i: Json) -> Json:
    return headwords.studied_words(headwords.KnownWords(i["headwords"], i["forms"]))


def _sentence_forms(i: Json) -> Json:
    return headwords.sentence_forms(
        i["notes"],
        min_notes=i.get("minNotes", headwords.SENTENCE_FORM_MIN_NOTES),
        skip_ascii=i.get("skipAscii", False),
    )


def _language(code: str) -> dict[str, Json]:
    """A ``shared/languages`` file, read directly (no settings)."""
    return json.loads((ROOT / "shared" / "languages" / f"{code}.json").read_text(encoding="utf-8"))


def _matcher(i: Json) -> known_check.Matcher:
    if "language" in i:
        return known_check.matcher_for(i["studied"], _language(i["language"]))
    return known_check.Matcher(i["studied"], i["suffixes"], i["derivedSuffixes"])


def _match(i: Json) -> Json:
    m = _matcher(i)
    return {"suffixOrder": m.suffixes, "matches": [m.match(t) for t in i["tokens"]]}


def _classify(i: Json) -> Json:
    names = set(i["names"])
    result = known_check.classify(i["surfaces"], _matcher(i), i["lemmas"].get, lambda s: s in names)
    return result._asdict()


def _language_suffixes(i: Json) -> Json:
    if "key" in i:
        return known_check.language_suffixes(i["language"], i["key"])
    return known_check.language_suffixes(i["language"])


def _pair(result: tuple[str, str]) -> Json:
    system, user = result
    return {"system": system, "user": user}


def _select_prompt(i: Json) -> Json:
    sel = pb.select_prompt(
        i["prompts"],
        i["message"],
        highlighted_words=i.get("highlightedWords"),
        user_context=i.get("userContext"),
        mode=i.get("mode"),
    )
    return {"mode": sel.mode, "systemPrompt": sel.system_prompt, "userMessage": sel.user_message}


def _lang(i: Json) -> dict[str, Json]:
    return _language(i["language"])


_PROMPTS: dict[str, Function] = {
    "prompt_builder._render_prompt": lambda i: pb._render_prompt(  # pyright: ignore[reportPrivateUsage]
        i["template"], i["transliteration"], _lang(i)
    ),
    "prompt_builder.get_system_prompts": lambda i: pb.get_system_prompts(
        i["transliteration"], _lang(i)
    ),
    "prompt_builder.select_prompt": _select_prompt,
    "prompt_builder.get_relemmatize_prompt": lambda i: pb.get_relemmatize_prompt(
        i["word"], i.get("sentence"), _lang(i)
    ),
    "prompt_builder.get_shorten_prompt": lambda i: _pair(
        pb.get_shorten_prompt(
            i["sentence"],
            i["word"],
            previous=i.get("previous"),
            note=i.get("note"),
            language=_lang(i),
        )
    ),
    "prompt_builder.get_lemmatize_batch_prompt": lambda i: _pair(
        pb.get_lemmatize_batch_prompt(i["forms"], _lang(i))
    ),
    "prompt_builder.get_graded_story_prompt": lambda i: _pair(
        pb.get_graded_story_prompt(
            i["knownWords"],
            i["lengthWords"],
            i["targetKnownPct"],
            i["level"],
            topic=i.get("topic", ""),
            target_words=i.get("targetWords"),
            language=_lang(i),
        )
    ),
    "prompt_builder.build_reader_transcribe_prompt": lambda i: _pair(
        pb.build_reader_transcribe_prompt(_lang(i))
    ),
    "prompt_builder.build_text_title_prompt": lambda i: _pair(
        pb.build_text_title_prompt(i["text"], _lang(i))
    ),
    "prompt_builder.get_translate_passage_prompt": lambda i: _pair(
        pb.get_translate_passage_prompt(i["sentences"], i["passage"], _lang(i))
    ),
    "prompt_builder.get_distractor_prompt": lambda i: _pair(
        pb.get_distractor_prompt(i["word"], i["sentence"], i["definition"], _lang(i))
    ),
    "prompt_builder.build_cloze_extract_prompt": lambda i: _pair(
        pb.build_cloze_extract_prompt(i["transcription"], _lang(i), i["transliteration"])
    ),
    "prompt_builder.build_photo_generate_prompt": lambda i: _pair(
        pb.build_photo_generate_prompt(i["pairs"], _lang(i), i["transliteration"])
    ),
    "prompt_builder.build_pdf_scout_prompt": lambda i: _pair(
        pb.build_pdf_scout_prompt(i["sections"], _lang(i))
    ),
    "prompt_builder.build_pdf_vocab_extract_prompt": lambda i: _pair(
        pb.build_pdf_vocab_extract_prompt(i["sectionText"], _lang(i))
    ),
    "prompt_builder.build_pdf_passage_extract_prompt": lambda i: _pair(
        pb.build_pdf_passage_extract_prompt(
            i["passageText"], i["glossaryText"], _lang(i), i["transliteration"]
        )
    ),
    "prompt_builder.build_photo_extract_prompt": lambda i: _pair(
        pb.build_photo_extract_prompt(i.get("instructions", ""), _lang(i))
    ),
    "prompt_builder.build_cloze_transcribe_prompt": lambda i: _pair(
        pb.build_cloze_transcribe_prompt()
    ),
}


FUNCTIONS: dict[str, Function] = {
    # headwords
    "headwords.normalize_word": lambda i: headwords.normalize_word(i["text"]),
    "headwords.is_definition_field": lambda i: headwords.is_definition_field(i["name"]),
    "headwords.get_root_deck": lambda i: headwords.get_root_deck(i["deck"]),
    "headwords.escape_search_term": lambda i: headwords.escape_search_term(i["text"]),
    "headwords.deck_scope": lambda i: headwords.deck_scope(i["deck"]),
    "headwords.decks_scope": lambda i: headwords.decks_scope(i["decks"]),
    "headwords.known_query": lambda i: headwords.known_query(i["decks"], i["recentOnly"]),
    "headwords.headword_fields": lambda i: headwords.headword_fields(i["rootDecks"]),
    "headwords.headword": lambda i: headwords.headword(i["note"], i["rootDecks"]),
    "headwords.word_search_query": lambda i: headwords.word_search_query(i["word"], i["rootDecks"]),
    "headwords.ordered_unique_headwords": lambda i: headwords.ordered_unique_headwords(
        i["notes"], i["rootDecks"]
    ),
    "headwords._field_text": lambda i: headwords._field_text(i["value"]),  # pyright: ignore[reportPrivateUsage]
    "headwords.tokenize": lambda i: headwords.tokenize(i["text"]),
    "headwords.sentence_forms": _sentence_forms,
    "headwords.known_vocabulary": _known_vocabulary,
    "headwords.studied_words": _studied_words,
    # known_check
    "known_check.grapheme_count": lambda i: known_check.grapheme_count(i["text"]),
    "known_check.language_suffixes": _language_suffixes,
    "known_check.Matcher.match": _match,
    "known_check.classify": _classify,
    "known_check.new_words": lambda i: known_check.new_words(
        i["surfaces"], i["lemmas"], i["glosses"]
    ),
    **_PROMPTS,
}

# First match wins: list subclasses before their bases. ``value_error`` stays last because
# ``ValueError`` is a base of many library errors.
ERRORS: list[tuple[type[Exception], ErrorMapper]] = [
    (ClientError, _client_error),
    (ValueError, lambda e: {"kind": "value_error"}),
]
