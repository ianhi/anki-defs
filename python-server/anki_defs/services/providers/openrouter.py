"""OpenRouter transport (OpenAI-compatible chat completions) using httpx.

The only AI transport. It knows the wire format and nothing else: the model
id, token limit and capability checks are decided by ``services/gateway.py``
(via the model registry) before anything here runs.

Wire format, per OpenRouter's documentation:

* Images are OpenAI-style content parts. The docs recommend the text part
  first, then ``{"type": "image_url", "image_url": {"url": "data:<mime>;base64,<data>"}}``.
* JSON mode is ``"response_format": {"type": "json_object"}`` (documented on
  the API parameters page). Per-endpoint support varies, so malformed output
  is still healed by ``_utils.parse_json_with_healing``.
* ``usage.cost`` (USD) is always included in the response; no request flag
  is needed (``usage: {include: true}`` is deprecated and has no effect).
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from ..settings import get_settings

log = logging.getLogger(__name__)

API_URL = "https://openrouter.ai/api/v1/chat/completions"
TEXT_TIMEOUT = 60.0
VISION_TIMEOUT = 120.0

_client: httpx.Client | None = None


def _get_client() -> tuple[httpx.Client, str]:
    global _client
    key = get_settings().get("openRouterApiKey", "")
    if not key:
        raise ValueError("OpenRouter API key not configured")
    if _client is None:
        log.debug("Creating client (key ends ...%s)", key[-4:])
        _client = httpx.Client(timeout=TEXT_TIMEOUT)
    return _client, key


def reset_client() -> None:
    global _client
    if _client is not None:
        _client.close()
        _client = None


def build_payload(
    model: str,
    system_prompt: str,
    user_message: str,
    *,
    max_tokens: int,
    json_mode: bool = False,
    image_base64: str | None = None,
    mime_type: str = "image/jpeg",
) -> dict[str, Any]:
    """The JSON body for one chat completion (pure; unit-tested)."""
    user_content: str | list[dict[str, Any]]
    if image_base64 is None:
        user_content = user_message
    else:
        user_content = [
            {"type": "text", "text": user_message},
            {
                "type": "image_url",
                "image_url": {"url": f"data:{mime_type};base64,{image_base64}"},
            },
        ]
    payload: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ],
        "max_tokens": max_tokens,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    return payload


def parse_response(result: dict[str, Any], model: str) -> dict[str, Any]:
    """Extract ``{"text", "usage"}`` from a chat-completions response."""
    text = ""
    choices = result.get("choices") or []
    if choices:
        content = choices[0].get("message", {}).get("content")
        if isinstance(content, str):
            text = content

    usage: dict[str, Any] | None = None
    usage_data = result.get("usage")
    if usage_data:
        usage = {
            "inputTokens": usage_data.get("prompt_tokens", 0),
            "outputTokens": usage_data.get("completion_tokens", 0),
            "provider": "openrouter",
            "model": model,
        }
        # OpenRouter reports the exact USD charge; the gateway treats it as
        # authoritative over the registry's static pricing.
        cost = usage_data.get("cost")
        if isinstance(cost, (int, float)) and not isinstance(cost, bool):
            usage["cost"] = cost
    return {"text": text, "usage": usage}


def complete(
    model: str,
    system_prompt: str,
    user_message: str,
    *,
    max_tokens: int,
    json_mode: bool = False,
    image_base64: str | None = None,
    mime_type: str = "image/jpeg",
) -> dict[str, Any]:
    """One non-streaming completion -> ``{"text", "usage"}``."""
    client, api_key = _get_client()
    resp = client.post(
        API_URL,
        json=build_payload(
            model,
            system_prompt,
            user_message,
            max_tokens=max_tokens,
            json_mode=json_mode,
            image_base64=image_base64,
            mime_type=mime_type,
        ),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        timeout=VISION_TIMEOUT if image_base64 is not None else TEXT_TIMEOUT,
    )
    resp.raise_for_status()
    return parse_response(resp.json(), model)
