"""Registry part for the OpenRouter transport's pure functions (no network: ``complete`` and
``fetch_model_prices`` are not registered)."""

from __future__ import annotations

from anki_defs.services.providers import openrouter

from ..runner import Function, Json

# Optional keyword arguments of build_payload, by fixture key. Absent keys keep the
# function's own defaults; a present ``reasoning: null`` is passed as None.
_OPTIONAL_KWARGS = {
    "jsonMode": "json_mode",
    "imageBase64": "image_base64",
    "mimeType": "mime_type",
    "reasoning": "reasoning",
}


def _build_payload(i: Json) -> Json:
    kwargs = {py: i[key] for key, py in _OPTIONAL_KWARGS.items() if key in i}
    return openrouter.build_payload(
        i["model"],
        i["systemPrompt"],
        i["userMessage"],
        max_tokens=i["maxTokens"],
        **kwargs,
    )


def _parse_response(i: Json) -> Json:
    return openrouter.parse_response(i["reply"], i["model"])


FUNCTIONS: dict[str, Function] = {
    "providers.openrouter.build_payload": _build_payload,
    "providers.openrouter.parse_response": _parse_response,
}
