"""Shipped prompt templates against every shipped language.

Pure prompt rules (selection, rendering, builders) and language resolution are conformance
fixtures: ``shared/conformance/prompt_builder/`` and ``shared/conformance/language_resolver/``.
"""

from __future__ import annotations

import re
from typing import Any

import pytest

from anki_defs.services import language_resolver, prompt_builder, shared_files
from anki_defs.services.prompt_builder import render_user_template

_PLACEHOLDER = re.compile(r"\{\{\w+\}\}")


def _all_languages() -> list[dict[str, Any]]:
    # Every shipped language file plus the generated default used for custom languages.
    return [
        *shared_files.current().languages.values(),
        language_resolver.default_language("zz", "Zedish"),
    ]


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
