"""Shipped prompt templates against every shipped language, plus settings-aware lookups.

Pure prompt rules (selection, rendering, builders) are conformance fixtures:
``shared/conformance/prompt_builder/``.
"""

from __future__ import annotations

import re
from typing import Any
from unittest.mock import patch

import pytest

from anki_defs.services import language_resolver, prompt_builder, shared_files
from anki_defs.services.language_resolver import _default_language, get_language_for_deck
from anki_defs.services.prompt_builder import render_user_template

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
        # relemmatize fills {{word}}/{{context}} per call, outside render_prompt.
        per_call = {"{{word}}", "{{context}}"} if key == "relemmatize" else set()
        for lang in _all_languages():
            rendered = prompt_builder.render_prompt(template, transliteration, lang)
            leftover = set(_PLACEHOLDER.findall(rendered)) - per_call
            assert not leftover, f"{key}.{field} / {lang['code']}: {leftover}"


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
