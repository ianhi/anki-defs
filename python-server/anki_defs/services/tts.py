"""TTS dispatcher.

Single entry point for embedded-audio synthesis. Routes per-language to
the configured provider (``ttsProviderByLanguage``), falling back to
``ttsDefaultProvider`` (see ``select_provider_id``). Importers should always go through this module
rather than calling a specific provider directly — that's what makes
multi-provider config transparent to the rest of the app.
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
from . import gateway, tts_providers
from .ai_circuit import AICircuitTripped
from .settings import get_settings
from .tts_providers import TtsProvider

log = logging.getLogger(__name__)


def select_provider_id(
    settings: dict[str, Any], language_code: str | None
) -> str | None:
    """Pick the provider id for *language_code*, or ``None`` for browser voice only.

    The single source of truth for provider routing: a ``ttsProviderByLanguage``
    entry (exact code, then base code) wins; otherwise ``ttsDefaultProvider``
    applies if it supports the language. The client never re-implements this;
    it reads the result from ``effective_providers`` (via ``GET /api/settings``).

    Exposed (no leading underscore) so callers like ``make_audio_generator``
    can resolve once and avoid re-resolving on every text fragment.
    """
    if not language_code:
        return None
    by_lang: dict[str, str] = settings.get("ttsProviderByLanguage") or {}
    if language_code in by_lang:
        return by_lang[language_code] or None
    if "-" in language_code:
        base_code = language_code.split("-", 1)[0]
        if base_code in by_lang:
            return by_lang[base_code] or None
    return _default_provider_id(settings, language_code)


def _default_provider_id(settings: dict[str, Any], language_code: str) -> str | None:
    """The ``ttsDefaultProvider`` if it can serve *language_code*, else ``None``.

    OpenRouter only counts when an OpenRouter key is configured, so enabling TTS
    without a key never picks a provider that cannot synthesize.
    """
    pid = settings.get("ttsDefaultProvider")
    if not pid:
        return None
    provider = tts_providers.PROVIDERS_BY_ID.get(pid)
    if provider is None or not provider.AVAILABLE or not provider.supports_language(language_code):
        return None
    if pid == "openrouter" and not settings.get("openRouterApiKey"):
        return None
    return pid


def effective_providers(
    settings: dict[str, Any], locales: dict[str, str]
) -> dict[str, dict[str, Any]]:
    """What TTS will do per language, for the settings summary and the client mirror.

    *locales* maps language code -> TTS locale (voice pools are keyed by locale).
    Returns ``{code: {provider, providerName, voiceCount, source}}`` where
    ``source`` is ``"language"`` (explicit override), ``"default"`` or ``None``.
    Built on ``select_provider_id``, so it cannot disagree with synthesis.
    """
    by_lang: dict[str, str] = settings.get("ttsProviderByLanguage") or {}
    out: dict[str, dict[str, Any]] = {}
    for code, locale in locales.items():
        pid = select_provider_id(settings, code)
        provider = tts_providers.PROVIDERS_BY_ID.get(pid) if pid else None
        explicit = code in by_lang or code.split("-", 1)[0] in by_lang
        out[code] = {
            "provider": pid,
            "providerName": provider.label(settings) if provider else None,
            "voiceCount": len(get_voices(pid, locale, settings)) if pid else 0,
            "source": None if pid is None else ("language" if explicit else "default"),
        }
    return out


def _resolve_provider_id(provider_id: str) -> TtsProvider:
    try:
        return tts_providers.get_provider(provider_id)
    except KeyError as exc:
        raise ValueError(f"Unknown TTS provider: {provider_id!r}") from exc


def get_voices(
    provider_id: str, locale: str, settings: dict[str, Any]
) -> list[str]:
    """Return the user-configured voice pool for *provider_id* + *locale*.

    Looks up ``ttsVoicesByProviderLanguage[provider_id][locale]``, falling
    back to the same map keyed by the bare language code (so a `kmr` pool
    serves `kmr-IQ`). Returns an empty list when nothing is configured —
    callers either pick a per-provider default or pass ``None``.
    """
    by_provider: dict[str, dict[str, list[str]]] = (
        settings.get("ttsVoicesByProviderLanguage") or {}
    )
    by_locale = by_provider.get(provider_id) or {}
    voices = by_locale.get(locale)
    if not voices and "-" in locale:
        voices = by_locale.get(locale.split("-", 1)[0])
    if not voices:
        voices = by_locale.get("*")  # pool shared by every language
    return [v for v in (voices or []) if isinstance(v, str) and v.strip()]


def pick_voice(
    provider_id: str, locale: str, settings: dict[str, Any], seed: str = ""
) -> str | None:
    """Choose one voice from the configured pool by *seed*, or ``None`` if empty.

    Deterministic: ``sha256(seed) % len(pool)``. Callers pass the note's
    content (its first audio text, i.e. the word or cloze sentence) so every
    audio field of a note shares one voice, different notes rotate through the
    pool, and a retry/regeneration of the same note picks the same voice.
    ``audio_filename`` folds the voice into the dedup hash.
    """
    voices = get_voices(provider_id, locale, settings)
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


def resolve_locale(language: dict[str, Any], settings: dict[str, Any]) -> str:
    """The TTS locale for a language: user override, else the language file's, else its code."""
    overrides = settings.get("ankiTtsLocaleByLanguage") or {}
    return overrides.get(language["code"]) or language.get("ttsLocale") or language["code"]


def note_voice(
    provider_id: str, locale: str, settings: dict[str, Any], first_text: str
) -> str | None:
    """The one voice a note gets, seeded by its first audio text (word or cloze sentence)."""
    return pick_voice(provider_id, locale, settings, spoken_text(first_text))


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
    previewed in chat is reused byte-for-byte when the card is added. Callers
    asking for the same clip at once share one synthesis: the second waits on
    a per-filename lock, then finds the file. Failures write nothing and are
    never retried here, so a failed clip costs one gateway call per request.
    """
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
    voice = pick_voice(pid, locale, settings, text)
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
    via the per-language map.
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
    provider_id: str, locale: str, settings: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    """Ask *provider_id* what voices it has for *locale*.

    Drives the Settings voice-picker UI: providers with a discovery
    endpoint (Google) return a list of ``{id, displayName, gender,
    category}`` dicts; others return ``[]`` and the UI falls back to the
    plain text input.
    """
    if settings is None:
        settings = get_settings()
    try:
        provider = _resolve_provider_id(provider_id)
    except ValueError:
        return []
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
    per word + sentence so we don't want it re-walking the per-language map.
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
                voice_pick.append(note_voice(provider_id, locale, settings, text))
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
        except Exception:  # noqa: BLE001 - best-effort; provider raises vary
            log.warning("TTS failed for %r", text[:50], exc_info=True)
            return None

    return generate
