"""Gemini (Google) AI provider using httpx."""

from __future__ import annotations

import logging
from typing import Any

import httpx

from ..settings import get_settings

log = logging.getLogger(__name__)

_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

_client: httpx.Client | None = None


def _get_config() -> tuple[httpx.Client, str, str]:
    global _client
    settings = get_settings()
    key = settings.get("geminiApiKey", "")
    if not key:
        raise ValueError("Gemini API key not configured")
    model = settings.get("geminiModel", "gemini-2.5-flash-lite")
    if _client is None:
        log.debug("Creating client (key ends ...%s)", key[-4:])
        _client = httpx.Client(timeout=60.0)
    return _client, key, model


def reset_client() -> None:
    global _client
    if _client is not None:
        _client.close()
        _client = None


def _build_body(
    system_prompt: str,
    user_message: str,
    *,
    max_output_tokens: int = 4096,
    **extra: Any,
) -> dict[str, Any]:
    return {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"parts": [{"text": user_message}]}],
        "generationConfig": {"maxOutputTokens": max_output_tokens, **extra},
    }


def parse_response(result: dict[str, Any], model: str) -> dict[str, Any]:
    """Extract text and usage from a Gemini generateContent response."""
    text = ""
    candidates = result.get("candidates", [])
    if candidates:
        parts = candidates[0].get("content", {}).get("parts", [])
        for part in parts:
            t = part.get("text", "")
            if t:
                text = t
                break

    usage = None
    usage_meta = result.get("usageMetadata", {})
    if usage_meta:
        usage = {
            "inputTokens": usage_meta.get("promptTokenCount", 0),
            "outputTokens": usage_meta.get("candidatesTokenCount", 0),
            "provider": "gemini",
            "model": model,
        }

    return {"text": text, "usage": usage}


def get_completion(system_prompt: str, user_message: str) -> str:
    """Get a non-streaming Gemini completion."""
    client, api_key, model = _get_config()
    url = f"{_BASE_URL}/{model}:generateContent?key={api_key}"

    resp = client.post(
        url,
        json=_build_body(system_prompt, user_message),
        headers={"Content-Type": "application/json"},
    )
    resp.raise_for_status()
    return parse_response(resp.json(), model)["text"] or ""


def get_json_completion(
    system_prompt: str,
    user_message: str,
    *,
    max_output_tokens: int = 4096,
) -> dict[str, Any]:
    """Get a non-streaming completion with JSON mime type."""
    client, api_key, model = _get_config()
    url = f"{_BASE_URL}/{model}:generateContent?key={api_key}"

    resp = client.post(
        url,
        json=_build_body(
            system_prompt,
            user_message,
            max_output_tokens=max_output_tokens,
            responseMimeType="application/json",
        ),
        headers={"Content-Type": "application/json"},
    )
    resp.raise_for_status()
    return parse_response(resp.json(), model)


def _post_vision(
    system_prompt: str,
    user_message: str,
    image_base64: str,
    mime_type: str,
    json_mode: bool,
) -> dict[str, Any]:
    client, api_key, model = _get_config()
    url = f"{_BASE_URL}/{model}:generateContent?key={api_key}"

    generation_config: dict[str, Any] = {"maxOutputTokens": 16384}
    if json_mode:
        generation_config["responseMimeType"] = "application/json"

    body: dict[str, Any] = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [
            {
                "parts": [
                    {"inline_data": {"mime_type": mime_type, "data": image_base64}},
                    {"text": user_message},
                ]
            }
        ],
        "generationConfig": generation_config,
    }

    resp = client.post(
        url,
        json=body,
        headers={"Content-Type": "application/json"},
        timeout=120.0,
    )
    resp.raise_for_status()
    return parse_response(resp.json(), model)


def get_vision_json_completion(
    system_prompt: str, user_message: str, image_base64: str, mime_type: str
) -> dict[str, Any]:
    """Get a non-streaming completion with an image input and JSON response."""
    return _post_vision(system_prompt, user_message, image_base64, mime_type, json_mode=True)


def get_vision_text_completion(
    system_prompt: str, user_message: str, image_base64: str, mime_type: str
) -> dict[str, Any]:
    """Get a non-streaming completion with an image input and plain-text response."""
    return _post_vision(system_prompt, user_message, image_base64, mime_type, json_mode=False)


def get_text_completion(
    system_prompt: str, user_message: str
) -> dict[str, Any]:
    """Get a non-streaming completion without JSON mime type."""
    client, api_key, model = _get_config()
    url = f"{_BASE_URL}/{model}:generateContent?key={api_key}"

    resp = client.post(
        url,
        json=_build_body(system_prompt, user_message),
        headers={"Content-Type": "application/json"},
    )
    resp.raise_for_status()
    return parse_response(resp.json(), model)
