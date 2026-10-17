"""TTS dispatcher.

Single entry point for embedded-audio synthesis. Every decision comes from the
language's entry in ``settings["languages"]`` (``tts.provider``, ``tts.voices``,
``ttsLocale``): see ``language_entry``, ``select_provider_id``, ``get_voices`` and
``resolve_locale``. Importers should always go through this module rather than
calling a specific provider directly -- that's what makes multi-provider config
transparent to the rest of the app.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..config import CONFIG_DIR
from . import gateway, languages, tts_providers
from .ai_circuit import AICircuitTripped
from .settings import get_settings
from .tts_providers import TtsProvider

log = logging.getLogger(__name__)


# Longest text one clip may carry (code points, after ``spoken_text``). Enforced inside
# ``synthesize_cached`` / ``synthesize`` so every caller (chat preview, card creation)
# gets it; the hourly character budget lives in ``ai_circuit``.
MAX_SPEAK_CHARS = 500


class TtsTextTooLong(ValueError):
    """The text exceeds ``MAX_SPEAK_CHARS``; nothing was sent to the provider."""


def _check_length(text: str) -> None:
    if len(text) > MAX_SPEAK_CHARS:
        raise TtsTextTooLong(
            f"text is {len(text)} characters; the audio limit is {MAX_SPEAK_CHARS}"
        )


def language_entry(settings: dict[str, Any], code: str | None) -> dict[str, Any] | None:
    """The ``languages[]`` entry for *code* (exact code, then its base code), or ``None``."""
    if not code:
        return None
    entries = [e for e in settings.get("languages") or [] if isinstance(e, dict)]
    for wanted in (code, code.split("-", 1)[0]):
        for entry in entries:
            if entry.get("code") == wanted:
                return entry
    return None


def resolve_provider(
    settings: dict[str, Any], language_code: str | None
) -> tuple[str | None, str | None]:
    """``(provider_id, reason)`` for *language_code*.

    ``provider_id`` is the language's own ``tts.provider`` when that provider can
    serve it right now. Otherwise it is ``None`` and ``reason`` says why:
    a short human sentence ("no provider set", "no OpenRouter key", "X does not
    support bn-IN", ...). A language set to the browser voice reads "no provider set".
    There is no fallback to any other provider.
    """
    entry = language_entry(settings, language_code)
    pid = ((entry or {}).get("tts") or {}).get("provider")
    if language_code is None:
        return None, None
    if not pid:
        return None, "no provider set"
    provider = tts_providers.PROVIDERS_BY_ID.get(pid)
    if provider is None or not provider.AVAILABLE:
        return None, f"{pid} is not available"
    if not provider.supports_language(language_code):
        return None, f"{provider.label(settings)} does not support {language_code}"
    if pid == "openrouter" and not settings.get("openRouterApiKey"):
        return None, "no OpenRouter key"
    return pid, None


def select_provider_id(
    settings: dict[str, Any], language_code: str | None
) -> str | None:
    """Pick the provider id for *language_code*, or ``None`` for browser voice only.

    The single source of truth for provider routing (see ``resolve_provider``).
    The client never re-implements this; it reads ``effective_providers`` (via
    ``GET /api/settings``). Exposed (no leading underscore) so callers like
    ``make_audio_generator`` can resolve once.
    """
    return resolve_provider(settings, language_code)[0]


def resolve_locale(settings: dict[str, Any], code: str) -> str:
    """The TTS locale for language *code*, hyphen form. The only place it is computed.

    The language entry's ``ttsLocale`` override, else the language file's
    ``ttsLocale``, else the code itself. Anki's ``{{tts}}`` tag derives from this
    through ``note_types.locale_for_anki``.
    """
    entry = language_entry(settings, code)
    file_language = languages.file_language(code)
    locale = (
        (entry or {}).get("ttsLocale")
        or (file_language or {}).get("ttsLocale")
        or code
    )
    return str(locale).replace("_", "-")


def effective_providers(settings: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """What TTS will do per language in ``languages[]``, for the settings summary.

    Returns ``{code: {provider, providerName, voiceCount, reason, locale, sample}}``.
    Built on ``resolve_provider``, so it cannot disagree with synthesis.
    """
    out: dict[str, dict[str, Any]] = {}
    for entry in settings.get("languages") or []:
        code = entry.get("code")
        if not code:
            continue
        pid, reason = resolve_provider(settings, code)
        provider = tts_providers.PROVIDERS_BY_ID.get(pid) if pid else None
        file_language = languages.file_language(code)
        out[code] = {
            "provider": pid,
            "providerName": provider.label(settings) if provider else None,
            "voiceCount": len(get_voices(settings, code)) if pid else 0,
            "reason": reason,
            "locale": resolve_locale(settings, code),
            "sample": (file_language or {}).get("ttsSample"),
        }
    return out


def _resolve_provider_id(provider_id: str) -> TtsProvider:
    try:
        return tts_providers.get_provider(provider_id)
    except KeyError as exc:
        raise ValueError(f"Unknown TTS provider: {provider_id!r}") from exc


def get_voices(settings: dict[str, Any], language_code: str) -> list[str]:
    """The voice pool configured for *language_code* (its entry's ``tts.voices``).

    Empty when nothing is chosen -- callers pass ``None`` and the provider uses
    its model default. Save-time normalization keeps the pool inside the
    provider's configured model.
    """
    voices = (((language_entry(settings, language_code) or {}).get("tts")) or {}).get("voices")
    return [v for v in (voices or []) if isinstance(v, str) and v.strip()]


def pick_voice(
    settings: dict[str, Any], language_code: str, seed: str = ""
) -> str | None:
    """Choose one voice from the configured pool by *seed*, or ``None`` if empty.

    Deterministic: ``sha256(seed) % len(pool)``. Callers pass the note's
    content (its first audio text, i.e. the word or cloze sentence) so every
    audio field of a note shares one voice, different notes rotate through the
    pool, and a retry/regeneration of the same note picks the same voice.
    ``audio_filename`` folds the voice into the dedup hash.
    """
    voices = get_voices(settings, language_code)
    if not voices:
        return None
    digest = hashlib.sha256(seed.encode("utf-8")).digest()
    return voices[int.from_bytes(digest[:8], "big") % len(voices)]


_BOLD_RE = re.compile(r"\*\*([^*]+)\*\*")
_CLOZE_RE = re.compile(r"\{\{c\d+::(.*?)(?:::.*?)?\}\}")


def spoken_text(text: str) -> str:
    """Text as read aloud: cloze blanks filled in, ``**bold**`` markers dropped.

    Every audio request (card creation and the chat preview button) normalizes
    through this, so a vocab example and the matching cloze sentence share one
    cached file and one voice seed.
    """
    return _BOLD_RE.sub(r"\1", _CLOZE_RE.sub(r"\1", text)).strip()


def note_voice(settings: dict[str, Any], language_code: str, first_text: str) -> str | None:
    """The one voice a note gets, seeded by its first audio text (word or cloze sentence)."""
    return pick_voice(settings, language_code, spoken_text(first_text))


# --- Disk cache: the same files card creation stores in Anki's media folder ---

CACHE_MAX_BYTES = 200 * 1024 * 1024  # ~thousands of short clips; oldest-first eviction
_cache_lock = threading.Lock()  # guards _inflight and eviction
_inflight: dict[str, tuple[threading.Lock, int]] = {}  # filename -> (lock, waiters)


def cache_dir() -> Path:
    return CONFIG_DIR / "tts-cache"


def _evict(directory: Path, keep: Path) -> None:
    """Delete oldest-used files until the cache fits CACHE_MAX_BYTES (never *keep*)."""
    try:
        entries = [(p, p.stat()) for p in directory.iterdir() if p.is_file()]
    except OSError as exc:
        log.warning("TTS cache scan failed: %s", exc)
        return
    total = sum(st.st_size for _, st in entries)
    for path, st in sorted(entries, key=lambda e: e[1].st_mtime):
        if total <= CACHE_MAX_BYTES:
            break
        if path == keep:
            continue
        try:
            path.unlink()
            total -= st.st_size
        except OSError as exc:
            log.warning("TTS cache eviction failed for %s: %s", path.name, exc)


def synthesize_cached(
    provider: TtsProvider,
    provider_id: str,
    text: str,
    locale: str,
    settings: dict[str, Any],
    voice: str | None,
) -> tuple[str, bytes]:
    """Return ``(filename, audio)``, synthesizing (paid, via the gateway) only on a cache miss.

    The filename is the card-media name from ``audio_filename``, so a clip
    previewed in chat is reused byte-for-byte when the card is added. Text over
    ``MAX_SPEAK_CHARS`` raises :class:`TtsTextTooLong` before any provider call. Callers
    asking for the same clip at once share one synthesis: the second waits on
    a per-filename lock, then finds the file. Failures write nothing and are
    never retried here, so a failed clip costs one gateway call per request.
    """
    _check_length(text)
    filename = tts_providers.audio_filename(text, locale, provider_id, voice, provider.OUTPUT_EXT)
    path = cache_dir() / filename
    with _cache_lock:
        lock, waiters = _inflight.get(filename, (threading.Lock(), 0))
        _inflight[filename] = (lock, waiters + 1)
    try:
        with lock:
            try:
                audio = path.read_bytes()
                os.utime(path)  # recency for eviction
                return filename, audio
            except FileNotFoundError:
                pass
            audio = gateway.synthesize_speech(provider, text, locale, settings, voice)
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp = path.with_name(path.name + ".tmp")
                tmp.write_bytes(audio)
                tmp.replace(path)
                with _cache_lock:
                    _evict(path.parent, keep=path)
            except OSError as exc:  # cache is an optimization; the audio is still good
                log.warning("TTS cache write failed for %s: %s", filename, exc)
            return filename, audio
    finally:
        with _cache_lock:
            lock, waiters = _inflight[filename]
            if waiters <= 1:
                del _inflight[filename]
            else:
                _inflight[filename] = (lock, waiters - 1)


def is_enabled(settings: dict[str, Any] | None = None) -> bool:
    if settings is None:
        settings = get_settings()
    return bool(settings.get("ttsEnabled"))


def synthesize(
    text: str,
    locale: str,
    settings: dict[str, Any],
    language_code: str | None = None,
) -> bytes:
    """Generate audio bytes for *text* via the provider chosen for *language_code*.

    Picks a voice from the configured pool (deterministic on *text*) and passes it through.
    Raises ``ValueError`` if no provider is configured for the language or
    the configured id is unknown, ``NotImplementedError`` if the provider is
    a stub, and provider-specific HTTP errors otherwise.
    """
    pid = select_provider_id(settings, language_code)
    if pid is None:
        raise ValueError(
            f"No TTS provider configured for language {language_code!r}"
        )
    provider = _resolve_provider_id(pid)
    _check_length(text)
    voice = pick_voice(settings, language_code or "", text)
    return gateway.synthesize_speech(provider, text, locale, settings, voice)


def audio_filename(
    text: str,
    locale: str,
    settings: dict[str, Any] | None = None,
    language_code: str | None = None,
    voice: str | None = None,
) -> str | None:
    """Deterministic filename for media-folder dedup.

    Returns ``None`` when no provider is configured for the language. The
    *voice* argument should be the SAME voice the dispatcher passed to
    ``synthesize`` for this call — see ``make_audio_generator`` for the
    fused operation that handles this automatically.
    """
    if settings is None:
        settings = get_settings()
    provider_id = select_provider_id(settings, language_code)
    if provider_id is None:
        return None
    provider = _resolve_provider_id(provider_id)
    return tts_providers.audio_filename(
        text, locale, provider_id, voice, provider.OUTPUT_EXT
    )


def check_available(
    settings: dict[str, Any] | None = None,
    provider_id: str | None = None,
    language_code: str | None = None,
) -> dict[str, Any]:
    """Probe a provider's availability for the settings 'Test' button.

    If *provider_id* is given, check that one specifically. Otherwise resolve
    via the language entry.
    """
    if settings is None:
        settings = get_settings()
    pid = provider_id or select_provider_id(settings, language_code)
    if pid is None:
        return {
            "available": False,
            "error": f"No TTS provider configured for language {language_code!r}",
        }
    try:
        provider = _resolve_provider_id(pid)
    except ValueError as exc:
        return {"available": False, "error": str(exc)}
    return provider.check_available(settings, language_code)


def list_available_voices(
    provider_id: str,
    locale: str,
    settings: dict[str, Any] | None = None,
    model: str | None = None,
) -> list[dict[str, Any]]:
    """Ask *provider_id* what voices it has for *locale*.

    Drives the Settings voice-picker UI: providers with a discovery
    endpoint (Google) return a list of ``{id, displayName, gender,
    category}`` dicts; others return ``[]`` and the UI falls back to the
    plain text input. *model* lists a not-yet-saved model's voices instead of
    the configured one (``ValueError`` if the provider rejects it).
    """
    if settings is None:
        settings = get_settings()
    try:
        provider = _resolve_provider_id(provider_id)
    except ValueError:
        return []
    if model:
        config = dict(settings.get("ttsProviderConfig") or {})
        config[provider_id] = {**(config.get(provider_id) or {}), "model": model}
        settings = {**settings, "ttsProviderConfig": config}
    return provider.list_voices(settings, locale)


def list_providers() -> list[dict[str, Any]]:
    return [p.metadata() for p in tts_providers.ALL_PROVIDERS]


def reset_clients() -> None:
    tts_providers.reset_clients()


def make_audio_generator(
    locale: str,
    language_code: str,
    settings: dict[str, Any],
    store_fn: Callable[[str, bytes], None],
) -> Callable[[str], str | None]:
    """Return a closure that synthesizes + stores audio for a single text fragment.

    Resolves the provider once at construction time; the inner closure runs
    per word + sentence so we don't want it re-resolving the language entry.
    Each backend supplies its own ``store_fn`` (AnkiConnect HTTP vs direct
    ``mw.col.media.write_data``); the rest of the pipeline is identical.
    Returns the Anki ``[sound:filename]`` reference on success or ``None`` if
    synth/storage failed (TTS is best-effort and never blocks card creation).
    Returns a no-op generator when no provider is configured for the language.
    One generator serves one note: the first non-blank fragment (the word, or the
    cloze sentence) seeds the voice choice, and every later fragment of the same
    generator reuses that voice. See :func:`note_voice`. Audio goes through
    :func:`synthesize_cached`, so a clip already previewed in chat is not paid for twice.
    """
    provider_id = select_provider_id(settings, language_code)
    if provider_id is None:
        return lambda _text: None
    provider = tts_providers.get_provider(provider_id)
    voice_pick: list[str | None] = []  # filled once, from the note's first text

    def generate(text: str) -> str | None:
        if not text.strip():
            return None
        try:
            if not voice_pick:
                voice_pick.append(note_voice(settings, language_code, text))
            spoken = spoken_text(text)
            if not spoken:
                return None
            filename, audio_bytes = synthesize_cached(
                provider, provider_id, spoken, locale, settings, voice_pick[0]
            )
            store_fn(filename, audio_bytes)
            return f"[sound:{filename}]"
        except AICircuitTripped:
            raise  # a tripped TTS breaker must surface, not become "no audio"
        except TtsTextTooLong as exc:
            log.warning("Skipping audio for %r: %s", text[:50], exc)
            return None
        except Exception:  # noqa: BLE001 - best-effort; provider raises vary
            log.warning("TTS failed for %r", text[:50], exc_info=True)
            return None

    return generate
