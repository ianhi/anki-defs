"""Settings rules, the request guard, language resolution and log redaction (pure parts only).

Settings-reading functions (``get_settings``, ``SettingsService``, ``language_root_decks``) and
the keyring/DNS-dependent guard helpers are not here: see ``shared/DOCS/conformance.md``.
"""

from __future__ import annotations

from typing import Any

from anki_defs.services import language_resolver, log_redaction, request_guard, settings_base

from ..runner import Function, Json


def _rejection(r: request_guard.Rejection | None) -> Json:
    return None if r is None else {"status": r.status, "message": r.message}


def _check_request(i: Json) -> Json:
    return _rejection(
        request_guard.check_request(
            host=i["host"],
            origin=i["origin"],
            sec_fetch_site=i["secFetchSite"],
            peer_ip=i["peerIp"],
            authorization=i["authorization"],
            token=i["token"],
            forwarded_for=i["forwardedFor"],
            enforce_token=i.get("enforceToken", True),
        )
    )


def _check_preflight(i: Json) -> Json:
    return _rejection(request_guard.check_preflight(host=i["host"], origin=i["origin"]))


def _chat_deck(i: Json) -> str:
    return language_resolver.chat_deck(i["settings"], i.get("code"))


def _code_for_deck(i: Json) -> str | None:
    return language_resolver.code_for_deck(i["deck"], i["settings"])


def _custom_language(i: Json) -> dict[str, Any] | None:
    return language_resolver.custom_language(i["code"], i["settings"])


def _identity(language: dict[str, Any] | None) -> Json:
    # A resolved language is named by its code and name; its full text is the language file's
    # (or default_language's, pinned in its own fixture).
    return None if language is None else {"code": language["code"], "name": language["name"]}


FUNCTIONS: dict[str, Function] = {
    # settings_base (pure: explicit inputs; field lists come from shared/data)
    "settings_base.normalize_languages": lambda i: settings_base.normalize_languages(i["settings"]),
    "settings_base.normalize_updates": lambda i: settings_base.normalize_updates(i["updates"]),
    "settings_base.strip_masked_keys": lambda i: settings_base.strip_masked_keys(i["updates"]),
    "settings_base.strip_server_owned": lambda i: settings_base.strip_server_owned(i["updates"]),
    "settings_base.has_new_secrets": lambda i: settings_base.has_new_secrets(i["updates"]),
    "settings_base.mask_key": lambda i: settings_base.mask_key(i["key"]),
    "settings_base.is_masked": lambda i: settings_base.is_masked(i["value"]),
    "settings_base.get_masked": lambda i: settings_base.get_masked(i["settings"]),
    "settings_base.clamp_story_pct": lambda i: settings_base.clamp_story_pct(i["value"]),
    "settings_base.normalize_story_level": lambda i: settings_base.normalize_story_level(
        i["value"]
    ),
    "settings_base.map_language_decks": lambda i: settings_base.map_language_decks(i["settings"]),
    # request_guard (no DNS, no *.ts.net names, no ANKI_DEFS_ALLOWED_HOSTS)
    "request_guard.is_loopback_ip": lambda i: request_guard.is_loopback_ip(i["ip"]),
    "request_guard.is_tailscale_ip": lambda i: request_guard.is_tailscale_ip(i["ip"]),
    "request_guard.host_from_header": lambda i: request_guard.host_from_header(i["host"]),
    "request_guard.origin_hostname": lambda i: request_guard.origin_hostname(i["origin"]),
    "request_guard.effective_peer": lambda i: request_guard.effective_peer(
        i["remoteAddr"], i.get("forwardedFor", "")
    ),
    "request_guard.is_host_allowed": lambda i: request_guard.is_host_allowed(i["hostname"]),
    "request_guard.is_origin_allowed": lambda i: request_guard.is_origin_allowed(i["origin"]),
    "request_guard.check_preflight": _check_preflight,
    "request_guard.check_request": _check_request,
    "request_guard.cors_headers": lambda i: request_guard.cors_headers(i["origin"]),
    # language_resolver (settings are explicit; the language files are the shipped ones)
    "language_resolver.primary_language_code": lambda i: language_resolver.primary_language_code(
        i["settings"]
    ),
    "language_resolver.chat_deck": _chat_deck,
    "language_resolver.code_for_deck": _code_for_deck,
    "language_resolver.custom_language": _custom_language,
    "language_resolver.default_language": lambda i: language_resolver.default_language(
        i["code"], i["name"]
    ),
    "language_resolver.known_language": lambda i: _identity(
        language_resolver.known_language(i["code"], i["settings"])
    ),
    "language_resolver.resolve_language": lambda i: _identity(
        language_resolver.resolve_language(i["code"], i["settings"])
    ),
    "language_resolver.language_for_deck": lambda i: _identity(
        language_resolver.language_for_deck(i["deck"], i["settings"])
    ),
    # log_redaction
    "log_redaction.redact": lambda i: log_redaction.redact(i["text"]),
}
