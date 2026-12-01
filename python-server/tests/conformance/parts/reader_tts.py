"""Pure graded-reader, Text-title, TTS and route-helper fixtures."""

from __future__ import annotations

from anki_defs.services import graded_story, lemma_index, texts_store, tts
from anki_defs.services.headwords import KnownWords
from anki_defs.services.routes import _helpers, _limits

from .. import support
from ..runner import Function, Json


def _prompt_words(i: Json) -> Json:
    known = KnownWords(i["headwords"], i["forms"])
    return graded_story.prompt_words(known)


def _strip_article(i: Json) -> Json:
    language = support.language(i["language"])
    if "skipParticles" in i:
        language["sentenceAnalysis"]["skipParticles"] = i["skipParticles"]
    return _helpers.strip_article(i["word"], language)


FUNCTIONS: dict[str, Function] = {
    "graded_story.prompt_words": _prompt_words,
    "graded_story.split_paragraph": lambda i: graded_story.split_paragraph(
        i["text"], i.get("cap", tts.MAX_SPEAK_CHARS)
    ),
    "graded_story.clean_story": lambda i: graded_story.clean_story(i["parsed"]),
    "lemma_index.language_code": lambda i: lemma_index.language_code(i["language"]),
    "texts_store.auto_title": lambda i: texts_store.auto_title(i["content"]),
    "tts.spoken_text": lambda i: tts.spoken_text(i["text"]),
    "tts.resolve_locale": lambda i: tts.resolve_locale(i["settings"], i["code"]),
    "tts.select_provider_id": lambda i: tts.select_provider_id(i["settings"], i["languageCode"]),
    "tts.language_entry": lambda i: tts.language_entry(i["settings"], i["code"]),
    "tts.pick_voice": lambda i: tts.pick_voice(i["settings"], i["languageCode"], i.get("seed", "")),
    "_limits.too_large": lambda i: _limits.too_large(
        i["what"], i["size"], i["limit"], i.get("unit", "characters")
    ),
    "_helpers.strip_article": _strip_article,
}
