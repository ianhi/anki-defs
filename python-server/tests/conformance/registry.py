"""``"module.function"`` → a callable taking the case ``input``; neutral error kinds.

New areas go in ``parts/<area>.py`` (merged below), not in this file.

Every fixture's ``function`` must be here, and every entry must have a fixture file. The Kotlin
runner keeps the same registry (``android/core/src/test/.../conformance/Registry.kt``).
"""

from __future__ import annotations

import importlib
import pkgutil
from collections.abc import Callable

from anki_defs.services import (
    _utils,
    ai_circuit,
    card_extraction,
    gateway,
    headwords,
    known_check,
    models,
    note_types,
)
from anki_defs.services import prompt_builder as pb
from anki_defs.services.http_errors import ClientError
from anki_defs.services.models import ModelCapabilityError

from . import parts, support, timelines
from .runner import ErrorMapper, Function, Json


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


_language = support.language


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
    "prompt_builder.render_prompt": lambda i: pb.render_prompt(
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
    "prompt_builder.build_template_merge_prompt": lambda i: _pair(
        pb.build_template_merge_prompt(i["current"], i["proposed"])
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


def _inject(i: Json) -> Json:
    cards = i["cards"]
    card_extraction.inject_textbook_definitions(cards, i["pairs"])
    return cards


def _split_not_found(i: Json) -> Json:
    found, notices = card_extraction.split_not_found(
        i["cards"], i["inputs"], english_input=i["englishInput"]
    )
    return {"found": found, "notices": notices}


def _build_card_fields(i: Json) -> Json:
    return note_types.build_card_fields(
        i["cardType"],
        word=i["word"],
        definition=i["definition"],
        native_definition=i["nativeDefinition"],
        example=i["example"],
        translation=i["translation"],
        vocab_templates=i.get("vocabTemplates"),
        distractors=i.get("distractors"),
    )


def _embed_audio(i: Json) -> Json:
    fields, calls = dict(i["fields"]), []

    def generate(text: str) -> str | None:
        calls.append(text)
        return i["audio"].get(text)

    note_types.embed_audio_fields(fields, i["cardType"], i["word"], i["example"], generate)
    return {"fields": fields, "ttsCalls": calls}


def _usage(i: Json) -> Json:
    acc = _utils.UsageAccumulator()
    for usage in i["adds"]:
        acc.add(usage)
    return acc.total()


_CARDS: dict[str, Function] = {
    "card_extraction.validate_card_responses": lambda i: card_extraction.validate_card_responses(
        i["parsed"]
    ),
    "card_extraction.usable_shortening": lambda i: card_extraction.usable_shortening(
        i["item"], i["full"]
    ),
    "card_extraction.split_not_found": _split_not_found,
    "card_extraction.apply_spelling_correction": lambda i: (
        card_extraction.apply_spelling_correction(i["sentence"], i["correction"])
    ),
    "card_extraction.inject_textbook_definitions": _inject,
    "card_extraction.build_card_previews": lambda i: card_extraction.build_card_previews(
        i["cards"], i["deck"], i["ankiResults"]
    ),
    "note_types.locale_for_anki": lambda i: note_types.locale_for_anki(i["locale"]),
    "note_types.render_note_type": lambda i: note_types.render_note_type(
        i["cardType"], _language(i["language"]), i["prefix"], i["ttsLocale"]
    ),
    "note_types.extract_template_version": lambda i: note_types.extract_template_version(i["text"]),
    "note_types.cloze_text": lambda i: note_types.cloze_text(
        i["word"], i["example"], single_card=i.get("singleCard", False)
    ),
    "note_types.build_card_fields": _build_card_fields,
    "note_types.embed_audio_fields": _embed_audio,
    "_utils.price_tokens": lambda i: _utils.price_tokens(
        i["model"], i["inputTokens"], i["outputTokens"]
    ),
    "_utils.UsageAccumulator": _usage,
    "_utils.parse_json_response": lambda i: _utils.parse_json_response(i["raw"]),
}


def _normalize_usage(i: Json) -> Json:
    usage, cost, priced = gateway.normalize_usage(i["raw"], i.get("provider", "openrouter"))
    return {"usage": usage, "cost": cost, "priced": priced}


def _with_live_prices(i: Json, fn: Callable[[], Json]) -> Json:
    """Runs ``fn`` with ``i["livePrices"]`` set, then restores the module's live prices."""
    saved = (models._live_prices, models._live_prices_at)  # pyright: ignore[reportPrivateUsage]
    try:
        models.set_live_prices({m: (p[0], p[1]) for m, p in i.get("livePrices", {}).items()})
        return fn()
    finally:
        models._live_prices, models._live_prices_at = saved  # pyright: ignore[reportPrivateUsage]


def _parse_registry(i: Json) -> Json:
    parsed, defaults = models.parse_registry(i["registry"])
    return {"models": parsed, "defaults": defaults}


_COST: dict[str, Function] = {
    "ai_circuit.timeline": lambda i: timelines.run(i["steps"]),
    "ai_circuit.padded": lambda i: ai_circuit.padded(i["calls"]),
    "gateway.normalize_usage": _normalize_usage,
    "models.parse_registry": _parse_registry,
    "models.price_per_million": lambda i: _with_live_prices(
        i, lambda: models.price_per_million(i["model"])
    ),
    "models.check_capability": lambda i: models.check_capability(
        i["model"], i["capability"], i["setting"]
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
    "headwords.words_search_query": lambda i: headwords.words_search_query(
        i["words"], i["rootDecks"]
    ),
    "headwords.ordered_unique_headwords": lambda i: headwords.ordered_unique_headwords(
        i["notes"], i["rootDecks"]
    ),
    "headwords.field_text": lambda i: headwords.field_text(i["value"]),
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
    **_CARDS,
    **_COST,
}


def _merge_parts() -> None:
    for info in pkgutil.iter_modules(parts.__path__):
        module = importlib.import_module(f"{parts.__name__}.{info.name}")
        for name, fn in module.FUNCTIONS.items():
            if name in FUNCTIONS:
                raise ValueError(f"{name} registered twice (parts/{info.name}.py)")
            FUNCTIONS[name] = fn


_merge_parts()


# First match wins: list subclasses before their bases. ``value_error`` stays last because
# ``ValueError`` is a base of many library errors.
def _capability_error(e: Exception) -> dict[str, Json]:
    assert isinstance(e, ModelCapabilityError)
    return {"kind": "capability_error", "message": e.message}


ERRORS: list[tuple[type[Exception], ErrorMapper]] = [
    (ClientError, _client_error),
    (ModelCapabilityError, _capability_error),
    (ValueError, lambda e: {"kind": "value_error"}),
]
