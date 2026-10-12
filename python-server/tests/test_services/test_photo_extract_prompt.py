"""Photo-extract prompt must be fully rendered before it reaches the model.

The provider and circuit breaker are mocked, so no network or AI call is made.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock, patch

from anki_defs.services import ai, gateway, providers


def _capture_vision_call(language: dict[str, Any] | None) -> tuple[str, str]:
    fake_result = {"text": "[]", "usage": None}
    provider_mock = MagicMock(return_value=fake_result)
    with (
        patch.object(providers.gemini, "get_vision_json_completion", provider_mock),
        patch.object(gateway.ai_circuit, "record_and_check", MagicMock()),
    ):
        ai.get_vision_extraction("aGVsbG8=", "image/jpeg", "", language)
    system_prompt: str = provider_mock.call_args.args[0]
    user_message: str = provider_mock.call_args.args[1]
    return system_prompt, user_message


def test_photo_extract_system_prompt_has_no_placeholders() -> None:
    system_prompt, _ = _capture_vision_call(None)
    assert "{{" not in system_prompt
    assert "Bangla (India)-Specific Rules" in system_prompt


def test_photo_extract_user_message_has_no_placeholders() -> None:
    _, user_message = _capture_vision_call(None)
    assert "{{" not in user_message


def test_photo_extract_uses_supplied_language() -> None:
    lang = ai.get_language_by_code("es-MX")
    assert lang is not None
    system_prompt, _ = _capture_vision_call(lang)
    assert "{{" not in system_prompt
    assert lang["name"] in system_prompt
