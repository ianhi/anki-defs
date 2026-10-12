"""OpenRouter AI provider using httpx (OpenAI-compatible API)."""

from __future__ import annotations

import logging
from typing import Any

import httpx

from ..settings import get_settings

log = logging.getLogger(__name__)

API_URL = "https://openrouter.ai/api/v1/chat/completions"

_client: httpx.Client | None = None


def _get_config() -> tuple[httpx.Client, str, str]:
    global _client
    settings = get_settings()
    key = settings.get("openRouterApiKey", "")
    if not key:
        raise ValueError("OpenRouter API key not configured")
    model = settings.get("openRouterModel", "deepseek/deepseek-v3.2")
    if _client is None:
        log.debug("Creating client (key ends ...%s)", key[-4:])
        _client = httpx.Client(timeout=60.0)
    return _client, key, model


def reset_client() -> None:
    global _client
    if _client is not None:
        _client.close()
        _client = None


def _build_messages(system_prompt: str, user_message: str) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_message},
    ]


def get_completion(system_prompt: str, user_message: str) -> str:
    """Get a non-streaming OpenRouter completion."""
    client, api_key, model = _get_config()
    resp = client.post(
        API_URL,
        json={
            "model": model,
            "messages": _build_messages(system_prompt, user_message),
            "max_tokens": 2048,
        },
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
    )
    resp.raise_for_status()
    result = resp.json()

    choices = result.get("choices", [])
    if choices:
        return choices[0].get("message", {}).get("content", "")
    return ""


def get_json_completion(
    system_prompt: str,
    user_message: str,
    *,
    max_output_tokens: int = 2048,
) -> dict[str, Any]:
    """Get a non-streaming completion, returning text and usage."""
    client, api_key, model = _get_config()
    resp = client.post(
        API_URL,
        json={
            "model": model,
            "messages": _build_messages(system_prompt, user_message),
            "max_tokens": max_output_tokens,
        },
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
    )
    resp.raise_for_status()
    result = resp.json()

    text = ""
    choices = result.get("choices", [])
    if choices:
        text = choices[0].get("message", {}).get("content", "")

    usage = None
    usage_data = result.get("usage")
    if usage_data:
        usage = {
            "inputTokens": usage_data.get("prompt_tokens", 0),
            "outputTokens": usage_data.get("completion_tokens", 0),
            "provider": "openrouter",
            "model": model,
        }
        # OpenRouter reports the exact USD charge; the gateway treats it as
        # authoritative over the static pricing table.
        if isinstance(usage_data.get("cost"), (int, float)):
            usage["cost"] = usage_data["cost"]

    return {"text": text, "usage": usage}


# OpenRouter doesn't use a JSON-specific mime type, so text and JSON completions are identical
get_text_completion = get_json_completion
