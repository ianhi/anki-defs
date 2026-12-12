"""Engine-independent note-type logic shared by both Anki engines.

``anki_engine.AnkiEngine`` calls this with the engine's transport as the
``NoteTypeStore``. The decisions live here -- which note types exist, which fields are
missing, which templates are stale, what a card's fields are; the store only reads and
writes. This module does no I/O of its own.

Migration rule: ``ensure_language_models`` only ever *adds missing fields* to an
existing note type. Templates and CSS are rewritten only by ``update_model_templates``,
which the user triggers through the approve-migration flow.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, MutableMapping
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from . import language_resolver, note_types, tts
from .note_types import CardType, build_card_fields, embed_audio_fields, render_note_type

log = logging.getLogger(__name__)

# (note_type_prefix, language_code, card_type) -> model_name, per engine process.
EnsuredModels = MutableMapping[tuple[str, str, str], str]

# template name -> (front, back)
TemplateTexts = dict[str, tuple[str, str]]


@dataclass(frozen=True)
class ModelSnapshot:
    """A note type's live templates and CSS."""

    templates: TemplateTexts
    css: str


class NoteTypeStore(Protocol):
    """The note-type I/O each engine provides."""

    def model_names(self) -> list[str]: ...

    def field_names(self, model_name: str) -> list[str]:
        """Ordered field names of an existing note type."""
        ...

    def read_model(self, model_name: str) -> ModelSnapshot: ...

    def create_model(
        self,
        model_name: str,
        fields: list[str],
        css: str,
        is_cloze: bool,
        templates: list[dict[str, str]],
    ) -> None:
        """``templates`` items have ``Name``/``Front``/``Back`` keys."""
        ...

    def add_fields(self, model_name: str, fields: list[str]) -> None:
        """Append fields to an existing note type, in order."""
        ...

    def write_templates_and_css(
        self, model_name: str, templates: TemplateTexts, css: str
    ) -> None: ...


def _missing_fields(wanted: list[str], existing: list[str]) -> list[str]:
    have = set(existing)
    return [f for f in wanted if f not in have]


def ensure_language_models(
    store: NoteTypeStore,
    ensured: EnsuredModels,
    language: dict[str, Any],
    note_type_prefix: str,
    tts_locale: str,
    card_types: list[CardType] | None = None,
) -> dict[str, str]:
    """Ensure note types exist for the language; returns ``{card_type: model_name}``.

    Idempotent: consults the store once for models not yet in ``ensured``, creates
    what is absent and adds missing fields to what exists (never touches templates/CSS).
    """
    wanted: tuple[CardType, ...] = tuple(card_types) if card_types else note_types.all_card_types()
    code = language["code"]

    result: dict[str, str] = {}
    missing: list[CardType] = []
    for ct in wanted:
        key = (note_type_prefix, code, ct)
        if key in ensured:
            result[ct] = ensured[key]
        else:
            missing.append(ct)
    if not missing:
        return result

    existing_models = set(store.model_names())
    for ct in missing:
        rendered = render_note_type(ct, language, note_type_prefix, tts_locale)
        model_name = rendered["modelName"]
        if model_name not in existing_models:
            log.info("Auto-creating Anki note type: %s", model_name)
            store.create_model(
                model_name,
                rendered["fields"],
                rendered["css"],
                rendered["isCloze"],
                rendered["templates"],
            )
        else:
            _add_missing_fields(store, model_name, rendered)
        ensured[(note_type_prefix, code, ct)] = model_name
        result[ct] = model_name
    return result


def _add_missing_fields(store: NoteTypeStore, model_name: str, rendered: dict[str, Any]) -> None:
    new_fields = _missing_fields(rendered["fields"], store.field_names(model_name))
    for name in new_fields:
        log.info("Adding field %s to existing model %s", name, model_name)
    if new_fields:
        store.add_fields(model_name, new_fields)


def check_pending_migrations(
    store: NoteTypeStore,
    ensured: EnsuredModels,
    language: dict[str, Any],
    note_type_prefix: str,
    tts_locale: str,
    card_types: list[CardType] | None = None,
) -> list[dict[str, Any]]:
    """Note types that exist but lack fields, as ``{"modelName", "newFields"}``.

    Modifies nothing. Models already ensured this process are skipped.
    """
    wanted: tuple[CardType, ...] = tuple(card_types) if card_types else note_types.all_card_types()
    code = language["code"]
    to_check: list[CardType] = [ct for ct in wanted if (note_type_prefix, code, ct) not in ensured]
    if not to_check:
        return []

    existing_models = set(store.model_names())
    pending: list[dict[str, Any]] = []
    for ct in to_check:
        rendered = render_note_type(ct, language, note_type_prefix, tts_locale)
        model_name = rendered["modelName"]
        if model_name not in existing_models:
            continue  # new model: will be created, not migrated
        new_fields = _missing_fields(rendered["fields"], store.field_names(model_name))
        if new_fields:
            pending.append({"modelName": model_name, "newFields": new_fields})
    return pending


def check_migrations_for_deck(
    store: NoteTypeStore,
    ensured: EnsuredModels,
    settings: dict[str, Any],
    deck: str,
    card_types: list[CardType] | None = None,
) -> list[dict[str, Any]]:
    """Resolve the deck's language, then ``check_pending_migrations``."""
    prefix = settings.get("noteTypePrefix", "anki-defs")
    language = language_resolver.get_language_for_deck(deck)
    tts_locale = tts.resolve_locale(settings, language["code"])
    return check_pending_migrations(store, ensured, language, prefix, tts_locale, card_types)


def _parse_model_name(model_name: str, note_type_prefix: str) -> tuple[CardType, str]:
    """``(card_type, language_code)`` encoded in an auto-created note type's name."""
    remainder = model_name[len(note_type_prefix + "-") :]
    card_type: CardType = "vocab"  # no suffix = vocab
    # Longest suffix first: "-mc-cloze" also ends with "-cloze".
    suffixes: dict[CardType, str] = {
        ct: note_types.get_note_type_definition(ct).get("modelNameSuffix", "")
        for ct in note_types.all_card_types()
    }
    for ct in sorted(suffixes, key=lambda ct: len(suffixes[ct]), reverse=True):
        if suffixes[ct] and remainder.endswith(suffixes[ct]):
            card_type = ct
            break
    suffix = note_types.get_note_type_definition(card_type).get("modelNameSuffix", "")
    return card_type, remainder[: -len(suffix)] if suffix else remainder


def check_template_versions(
    store: NoteTypeStore, settings: dict[str, Any], note_type_prefix: str
) -> list[dict[str, Any]]:
    """One issue per prefixed note type with missing fields, stale templates or old CSS."""
    prefix_with_dash = note_type_prefix + "-"
    matching = [m for m in store.model_names() if m.startswith(prefix_with_dash)]

    issues: list[dict[str, Any]] = []
    for model_name in matching:
        card_type, lang_code = _parse_model_name(model_name, note_type_prefix)
        language = language_resolver.get_language_by_code(lang_code)
        if language is None:
            continue

        rendered = render_note_type(
            card_type, language, note_type_prefix, tts.resolve_locale(settings, lang_code)
        )
        missing_fields = _missing_fields(rendered["fields"], store.field_names(model_name))

        live = store.read_model(model_name)
        latest_version = rendered.get("version", 0)
        stale_templates: list[dict[str, Any]] = []
        for tmpl in rendered["templates"]:
            live_front, live_back = live.templates.get(tmpl["Name"], ("", ""))
            versions = [
                v
                for v in (
                    note_types.extract_template_version(live_front),
                    note_types.extract_template_version(live_back),
                )
                if v is not None
            ]
            current_ver = min(versions) if versions else None
            if current_ver is None or current_ver < latest_version:
                stale_templates.append(
                    {
                        "name": tmpl["Name"],
                        "currentVersion": current_ver,
                        "current": {"front": live_front, "back": live_back},
                        "proposed": {"front": tmpl["Front"], "back": tmpl["Back"]},
                    }
                )

        css_outdated = live.css.strip() != rendered["css"].strip()
        if missing_fields or stale_templates or css_outdated:
            issue: dict[str, Any] = {
                "modelName": model_name,
                "cardType": card_type,
                "latestVersion": latest_version,
                "missingFields": missing_fields,
                "staleTemplates": stale_templates,
                "cssOutdated": css_outdated,
            }
            if css_outdated:
                issue["currentCss"] = live.css
                issue["proposedCss"] = rendered["css"]
            issues.append(issue)
    return issues


def update_model_templates(
    store: NoteTypeStore,
    settings: dict[str, Any],
    model_name: str,
    note_type_prefix: str,
    template_overrides: dict[str, dict[str, str]] | None = None,
    css_override: str | None = None,
) -> dict[str, Any]:
    """Rewrite a note type's templates and CSS (user-approved), adding missing fields.

    ``template_overrides`` (``{templateName: {front, back}}``) replaces the rendered
    default for the templates it names. Raises ``ValueError`` for an unknown language
    or note type, and for a name that is not exactly the app's own note type (never write
    to the user's note types).
    """
    card_type, lang_code = _parse_model_name(model_name, note_type_prefix)
    language = language_resolver.get_language_by_code(lang_code)
    if language is None:
        raise ValueError(f"Unknown language code: {lang_code}")

    rendered = render_note_type(
        card_type, language, note_type_prefix, tts.resolve_locale(settings, lang_code)
    )
    if model_name != rendered["modelName"]:
        raise ValueError(f"Not a note type of this app: {model_name}")
    if model_name not in store.model_names():
        raise ValueError(f"Model not found: {model_name}")

    _add_missing_fields(store, model_name, rendered)

    overrides: dict[str, dict[str, str]] = template_overrides or {}
    templates: TemplateTexts = {}
    for t in rendered["templates"]:
        override: dict[str, str] = overrides.get(t["Name"], {})
        templates[t["Name"]] = (
            override["front"] if "front" in override else t["Front"],
            override["back"] if "back" in override else t["Back"],
        )
    final_css = css_override if css_override is not None else rendered["css"]

    log.info("Updating templates on model %s to v%s", model_name, rendered.get("version"))
    store.write_templates_and_css(model_name, templates, final_css)
    return {
        "modelName": model_name,
        "version": rendered.get("version", 0),
        "updated": True,
    }


@dataclass(frozen=True)
class PreparedCard:
    model_name: str
    fields: dict[str, str]


def prepare_card(
    settings: dict[str, Any],
    ensure_models: Callable[[dict[str, Any], str, str, list[CardType]], dict[str, str]],
    store_media: Callable[[str, bytes], str],
    deck: str,
    card_type: CardType,
    word: str,
    definition: str,
    native_definition: str,
    example: str,
    translation: str,
    vocab_templates: dict[str, bool] | None,
    distractors: list[dict[str, str]] | None,
) -> PreparedCard:
    """Everything ``create_card`` does before writing the note.

    Resolves the deck's language, ensures the note type (``ensure_models(language,
    prefix, tts_locale, [card_type])``), builds the field map and embeds TTS audio
    (best-effort; ``store_media`` saves a file into the collection).
    """
    note_type_prefix = settings.get("noteTypePrefix", "anki-defs")
    language = language_resolver.get_language_for_deck(deck)
    tts_locale = tts.resolve_locale(settings, language["code"])
    model_name = ensure_models(language, note_type_prefix, tts_locale, [card_type])[card_type]

    # Fall back to the global default when the caller didn't override per-note.
    if card_type == "vocab" and vocab_templates is None:
        vocab_templates = settings.get("vocabCardTemplates") or {}

    fields = build_card_fields(
        card_type,
        word=word,
        definition=definition,
        native_definition=native_definition,
        example=example,
        translation=translation,
        vocab_templates=vocab_templates,
        distractors=distractors,
    )

    if tts.is_enabled(settings):
        generate_fn = tts.make_audio_generator(tts_locale, language["code"], settings, store_media)
        try:
            embed_audio_fields(fields, card_type, word, example, generate_fn)
        except (OSError, ValueError, RuntimeError, NotImplementedError, httpx.HTTPError):
            log.warning("TTS audio embedding failed", exc_info=True)

    return PreparedCard(model_name, fields)
