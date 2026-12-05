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
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import httpx

from ..limits import AI
from ..settings import get_settings

log = logging.getLogger(__name__)

API_URL = "https://openrouter.ai/api/v1/chat/completions"
MODELS_URL = "https://openrouter.ai/api/v1/models"  # public, free, no key needed
TEXT_TIMEOUT = float(AI["textTimeoutSeconds"])
VISION_TIMEOUT = float(AI["visionTimeoutSeconds"])
MODEL_LIST_TIMEOUT = float(AI["modelListTimeoutSeconds"])


class _Slot:
    """One shared client plus the number of in-flight requests using it."""

    def __init__(self, client: httpx.Client) -> None:
        self.client = client
        self.users = 0
        self.retired = False


_lock = threading.Lock()
_slot: _Slot | None = None


def _new_client() -> httpx.Client:
    return httpx.Client(timeout=TEXT_TIMEOUT)


@contextmanager
def _acquire() -> Iterator[tuple[httpx.Client, str]]:
    """Lend the shared client (and the *current* API key) for one request.

    ``reset_client`` may run on another thread at any time (settings saved). It retires
    the slot instead of closing it under a request; the last user closes a retired slot.
    The key is read on every call so a new key applies immediately.
    """
    global _slot
    key = get_settings().get("openRouterApiKey", "")
    if not key:
        raise ValueError("OpenRouter API key not configured")
    with _lock:
        if _slot is None:
            log.debug("Creating client (key ends ...%s)", key[-4:])
            _slot = _Slot(_new_client())
        slot = _slot
        slot.users += 1
    try:
        yield slot.client, key
    finally:
        with _lock:
            slot.users -= 1
            close_now = slot.retired and slot.users == 0
        if close_now:
            slot.client.close()


def reset_client() -> None:
    """Swap in a fresh client on next use; close the old one once nobody is using it."""
    global _slot
    with _lock:
        slot, _slot = _slot, None
        if slot is None:
            return
        slot.retired = True
        close_now = slot.users == 0
    if close_now:
        slot.client.close()


def build_payload(
    model: str,
    system_prompt: str,
    user_message: str,
    *,
    max_tokens: int,
    json_mode: bool = False,
    image_base64: str | None = None,
    mime_type: str = "image/jpeg",
    reasoning: dict[str, Any] | None = None,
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
            # The system prompt is the stable prefix. Gemini via OpenRouter caches only with
            # this explicit breakpoint, and only past the model's minimum (4,096 tokens on
            # Gemini 3.8 Flash); below it the marker is ignored at no cost.
            {
                "role": "system",
                "content": [
                    {"type": "text", "text": system_prompt, "cache_control": {"type": "ephemeral"}}
                ],
            },
            {"role": "user", "content": user_content},
        ],
        "max_tokens": max_tokens,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    if reasoning is not None:
        payload["reasoning"] = reasoning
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
        details = usage_data.get("prompt_tokens_details") or {}
        # A count the provider left out stays None: the gateway must not price it as zero.
        usage = {
            "inputTokens": usage_data.get("prompt_tokens"),
            # Part of inputTokens served from the provider's prompt cache (billed cheaper).
            "cachedInputTokens": details.get("cached_tokens", 0) or 0,
            "outputTokens": usage_data.get("completion_tokens"),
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
    reasoning: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """One non-streaming completion -> ``{"text", "usage"}``."""
    with _acquire() as (client, api_key):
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
                reasoning=reasoning,
            ),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            timeout=VISION_TIMEOUT if image_base64 is not None else TEXT_TIMEOUT,
        )
        resp.raise_for_status()
    return parse_response(resp.json(), model)


def fetch_model_prices() -> dict[str, tuple[float, float]]:
    """OpenRouter's current list prices: model id -> (input, output) USD per million tokens.

    A free, unauthenticated metadata request (no completion, nothing billed). OpenRouter
    gives prices per token as decimal strings; models without both are left out. Raises
    ``httpx.HTTPError`` or ``ValueError`` when the list can't be read.
    """
    with httpx.Client(timeout=MODEL_LIST_TIMEOUT) as client:
        resp = client.get(MODELS_URL)
        resp.raise_for_status()
        data = resp.json().get("data")
    if not isinstance(data, list):
        raise ValueError("OpenRouter model list: no 'data' array")
    prices: dict[str, tuple[float, float]] = {}
    for entry in data:
        pricing = entry.get("pricing") if isinstance(entry, dict) else None
        if not isinstance(pricing, dict):
            continue
        try:
            prompt = float(pricing["prompt"])
            completion = float(pricing["completion"])
        except (KeyError, TypeError, ValueError):
            continue
        if prompt < 0 or completion < 0:  # OpenRouter uses -1 for "varies" (routers)
            continue
        prices[str(entry["id"])] = (round(prompt * 1e6, 6), round(completion * 1e6, 6))
    return prices
