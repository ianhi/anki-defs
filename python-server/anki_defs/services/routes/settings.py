"""Settings routes — GET/PUT with masked API keys and keyring consent."""

from __future__ import annotations

import logging
from typing import Any

import httpx
from bottle import request, response

from .. import ai, tts, tts_providers
from .._utils import format_http_error
from ..settings import (
    get_settings,
    has_insecure_consent,
    keyring_available,
    save_settings,
    set_insecure_consent,
)
from ..settings_base import (
    get_masked,
    has_new_secrets,
    strip_masked_keys,
    strip_server_owned,
)

log = logging.getLogger(__name__)

# One spoken clip is a word or a sentence; this stops a bad client buying a long read-aloud.
MAX_SPEAK_CHARS = 500


def _response_settings(settings: dict) -> dict:
    """Mask keys and add keyring metadata to settings response."""
    result = get_masked(settings)
    result["_keyringAvailable"] = keyring_available()
    result["_insecureStorageConsent"] = has_insecure_consent()
    result["_ttsEffective"] = _tts_effective(settings)
    return result


def _tts_effective(settings: dict) -> dict:
    """``tts.effective_providers`` for every language the app knows or the user uses."""
    codes = {lang["code"] for lang in ai.get_available_languages()}
    codes.update(c["code"] for c in settings.get("customLanguages") or [] if c.get("code"))
    codes.update(c for c in (settings.get("deckLanguages") or {}).values() if c)
    if settings.get("targetLanguage"):
        codes.add(settings["targetLanguage"])
    locales: dict[str, str] = {}
    samples: dict[str, str | None] = {}
    for code in sorted(codes):
        language = ai.get_language_by_code(code)
        locales[code] = tts.resolve_locale(language, settings) if language else code
        samples[code] = language.get("ttsSample") if language else None
    effective = tts.effective_providers(settings, locales)
    for code, entry in effective.items():
        entry["locale"] = locales[code]
        entry["sample"] = samples[code]  # short fixed sentence for the voice preview
    return effective


def register(app: Any) -> None:
    @app.get("/api/settings")
    def get() -> dict:
        try:
            settings = get_settings()
            return _response_settings(settings)
        except RuntimeError as e:
            log.error("Error fetching settings: %s", e)
            response.status = 500
            return {"error": str(e)}

    @app.put("/api/settings")
    def put() -> dict:
        updates = request.json or {}

        updates = strip_server_owned(strip_masked_keys(updates))

        consent_flag = updates.pop("_insecureStorageConsent", None)
        if consent_flag is not None:
            set_insecure_consent(bool(consent_flag))

        if (
            has_new_secrets(updates)
            and not keyring_available()
            and not has_insecure_consent()
        ):
            response.status = 409
            return {
                "error": (
                    "No system keyring available. API keys would be stored"
                    " in plain text in the settings file. Confirm to proceed."
                )
            }

        try:
            updated = save_settings(updates)
        except RuntimeError as e:
            log.error("Error updating settings: %s", e)
            response.status = 500
            return {"error": str(e)}

        if any(
            k in updates
            for k in (
                "openRouterApiKey",
            )
        ):
            ai.reset_clients()

        return _response_settings(updated)

    @app.get("/api/tts/check")
    def check_tts() -> dict:
        """Probe a TTS provider's availability.

        Query params:
        - ``provider`` (optional): explicit provider id (``google``, ``mms`` …).
          When omitted, resolves via the per-language map / default.
        - ``language`` (optional): BCP-47 code used for per-language routing
          and passed to the provider's check (some need it for voice
          discovery).
        """
        provider_id = request.query.get("provider") or None
        language_code = request.query.get("language") or None
        return tts.check_available(
            provider_id=provider_id, language_code=language_code
        )

    @app.get("/api/tts/providers")
    def list_tts_providers() -> dict:
        """Static metadata for every registered TTS provider — drives the UI."""
        return {"providers": tts.list_providers()}

    @app.get("/api/tts/voices")
    def list_tts_voices() -> dict:
        """Available voices for a provider+locale, for the voice-picker UI.

        Query params:
        - ``provider`` (required): provider id (``google``, ``kurdishtts`` …).
        - ``locale`` (required): BCP-47 code, e.g. ``es-US``.

        Returns ``{"voices": [{id, displayName, gender, category}, ...]}``.
        Providers without a discovery endpoint return ``[]`` — the UI then
        falls back to the plain text input.
        """
        provider_id = request.query.get("provider") or ""
        locale = request.query.get("locale") or ""
        if not provider_id or not locale:
            return {"voices": []}
        return {
            "voices": tts.list_available_voices(provider_id, locale)
        }

    @app.post("/api/tts/speak")
    def speak_tts() -> Any:
        """Audio for the chat preview's speaker button (``audio/mpeg`` bytes).

        Body: ``{text, language, seedText?, voice?}``. ``seedText`` is the note's first
        audio text (the word, or the cloze sentence) so the preview gets the
        voice the note will get. An explicit ``voice`` (Settings voice preview)
        must be one the provider offers for its configured model, else 400
        before any provider call. Clips are cached under the card-media filename,
        so adding the card later reuses them. A tripped breaker maps to 429 via
        the shared plugin. 400 means "use browser speech instead".
        """
        body = request.json or {}
        text = tts.spoken_text(str(body.get("text") or ""))
        seed = str(body.get("seedText") or "") or text
        language = ai.get_language_by_code(str(body.get("language") or ""))
        settings = get_settings()
        if not text or len(text) > MAX_SPEAK_CHARS or language is None:
            response.status = 400
            return {"error": "text and a known language are required"}
        provider_id = tts.select_provider_id(settings, language["code"])
        if not tts.is_enabled(settings) or provider_id is None:
            response.status = 400
            return {"error": "No TTS provider is enabled for this language"}
        provider = tts_providers.get_provider(provider_id)
        locale = tts.resolve_locale(language, settings)
        voice = str(body.get("voice") or "") or None
        if voice is not None:
            allowed = provider.allowed_voices(settings)
            if allowed is not None and voice not in allowed:
                response.status = 400
                return {"error": f"Voice {voice!r} is not offered by the configured model"}
        else:
            voice = tts.note_voice(provider_id, locale, settings, seed)
        try:
            filename, audio = tts.synthesize_cached(
                provider, provider_id, text, locale, settings, voice
            )
        except httpx.HTTPError as e:
            log.error("tts/speak HTTP error: %s", e)
            response.status = 502
            return {"error": format_http_error(e)}
        except (RuntimeError, ValueError, NotImplementedError, OSError) as e:
            log.error("tts/speak failed: %s", e)
            response.status = 500
            return {"error": str(e)}
        content_type = "audio/wav" if filename.endswith(".wav") else "audio/mpeg"
        response.content_type = content_type
        return audio
