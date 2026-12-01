"""Tests for AI service — prompt rendering, selection, and language resolution."""

from __future__ import annotations

import re
from typing import Any
from unittest.mock import patch

import pytest

from anki_defs.services import language_resolver, prompt_builder, shared_files
from anki_defs.services._utils import parse_json_response
from anki_defs.services.language_resolver import _default_language, get_language_for_deck
from anki_defs.services.prompt_builder import (
    get_relemmatize_prompt,
    get_system_prompts,
    render_user_template,
    select_prompt,
)

_PLACEHOLDER = re.compile(r"\{\{\w+\}\}")


def _all_languages() -> list[dict[str, Any]]:
    # Every shipped language file plus the generated default used for custom languages.
    return [*shared_files.current().languages.values(), _default_language("zz", "Zedish")]


_SYSTEM_TEMPLATES = [
    (key, field)
    for key, tpl in shared_files.current().prompts.items()
    for field, value in tpl.items()
    if field.startswith("system") and isinstance(value, str)
]


class TestPromptRendering:
    @pytest.mark.parametrize("transliteration", [True, False])
    @pytest.mark.parametrize("key,field", _SYSTEM_TEMPLATES)
    def test_no_unrendered_placeholders(self, key: str, field: str, transliteration: bool):
        """Every system prompt renders cleanly against every language."""
        template = shared_files.current().prompts[key][field]
        # relemmatize fills {{word}}/{{context}} per call, outside _render_prompt.
        per_call = {"{{word}}", "{{context}}"} if key == "relemmatize" else set()
        for lang in _all_languages():
            rendered = prompt_builder._render_prompt(template, transliteration, lang)
            leftover = set(_PLACEHOLDER.findall(rendered)) - per_call
            assert not leftover, f"{key}.{field} / {lang['code']}: {leftover}"

    def test_transliteration_toggle_changes_prompt(self):
        on = get_system_prompts(True)["word"]
        off = get_system_prompts(False)["word"]
        assert on != off

    def test_explicit_language_overrides_default(self):
        lang = _default_language("es", "Spanish")
        assert "Spanish language expert" in get_system_prompts(False, language=lang)["word"]


class TestRenderUserTemplate:
    def test_user_context_is_appended(self):
        result = render_user_template("word", {"word": "বাজার", "userContext": "market near home"})
        assert result is not None
        assert "বাজার" in result
        assert "User note: market near home" in result

    def test_focused_variant_uses_sentence_and_highlights(self):
        result = render_user_template(
            "englishToTarget",
            {"sentence": "I went to the market", "highlightedWords": "market"},
            "focused",
        )
        assert result is not None
        assert "I went to the market" in result

    def test_nonexistent_template(self):
        assert render_user_template("nonexistent", {"word": "test"}) is None


class TestSelectPrompt:
    @pytest.mark.parametrize(
        "message,kwargs,mode",
        [
            ("বাজার", {}, "single-word"),
            ("সে বাজারে গেল", {"highlighted_words": ["বাজারে", "গেল"]}, "focused-words"),
            ("সে বাজারে গেল", {}, "sentence-translate"),
            ("market", {"mode": "english-to-target"}, "english-to-target"),
            (
                "I went to the market",
                {"highlighted_words": ["market"], "mode": "english-to-target"},
                "english-to-target-focused",
            ),
        ],
    )
    def test_mode_selection(self, message: str, kwargs: dict[str, Any], mode: str):
        sel = select_prompt(get_system_prompts(False), message, **kwargs)
        assert sel.mode == mode
        assert sel.system_prompt
        assert message in sel.user_message


@pytest.mark.parametrize(("words", "asks"), [(12, False), (13, True)])
def test_only_a_long_sentence_asks_for_a_shortened_one(words: int, asks: bool):
    sentence = " ".join(["শব্দ"] * words)
    sel = select_prompt(get_system_prompts(False), sentence, highlighted_words=["শব্দ"])
    assert ("shortenedSentence" in sel.user_message) is asks
    assert "{{" not in sel.user_message


class TestRelemmatize:
    def test_word_and_context_are_substituted(self):
        prompt = get_relemmatize_prompt("বাজারে", "সে বাজারে গেল")
        assert "Context sentence:" in prompt
        assert "সে বাজারে গেল" in prompt
        assert "{{" not in prompt


class TestParseJsonResponse:
    @pytest.mark.parametrize(
        "raw,expected",
        [
            ('{"word": "test"}', {"word": "test"}),
            ('```json\n{"word": "test"}\n```', {"word": "test"}),
            ('[{"word": "a"}, {"word": "b"}]', [{"word": "a"}, {"word": "b"}]),
        ],
    )
    def test_parses(self, raw: str, expected: Any):
        assert parse_json_response(raw) == expected


class TestLanguageForDeck:
    @pytest.mark.parametrize(
        "deck,settings,code",
        [
            ("Spanish", {"deckLanguages": {"Spanish": "es"}, "languages": [{"code": "bn"}]}, "es"),
            (
                "Languages::Spanish::Verbs",
                {
                    "deckLanguages": {"Languages": "bn", "Languages::Spanish": "es"},
                    "languages": [{"code": "bn"}],
                },
                "es",
            ),
            (
                "Languages::Spanish::Verbs",
                {"deckLanguages": {"Languages": "fr"}, "languages": [{"code": "bn"}]},
                "fr",
            ),
            ("Unmapped", {"deckLanguages": {}, "languages": [{"code": "bn"}]}, "bn"),
            # the active language beats the first listed language
            (
                "Unmapped",
                {
                    "activeLanguage": "es",
                    "languages": [{"code": "bn"}, {"code": "es"}],
                },
                "es",
            ),
            ("Some", {}, "bn-IN"),
        ],
    )
    def test_resolution(self, deck: str, settings: dict[str, Any], code: str):
        with patch("anki_defs.services.language_resolver.get_settings", return_value=settings):
            assert get_language_for_deck(deck)["code"] == code


class TestLocaleFallback:
    @pytest.mark.parametrize("code", ["bn-IN", "es-MX"])
    def test_regional_file_wins(self, code: str):
        assert language_resolver._resolve_language(code, {})["code"] == code

    def test_regional_falls_back_to_base_language(self):
        bn = {"bn": {"code": "bn", "name": "Bangla"}}
        with patch.dict(shared_files.current().languages, bn, clear=True):
            assert language_resolver._resolve_language("bn-BD", {})["code"] == "bn"

    def test_unknown_code_generates_default(self):
        lang = language_resolver._resolve_language("zz-ZZ", {})
        assert lang["code"] == "zz-ZZ"
        assert "preamble" in lang

    def test_custom_language_name_is_used(self):
        settings = {"languages": [{"code": "tlh", "name": "Klingon", "custom": True}]}
        assert language_resolver._resolve_language("tlh", settings)["name"] == "Klingon"
