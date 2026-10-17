"""AnkiConnect HTTP client for standalone server.

Communicates with Anki Desktop via the AnkiConnect add-on API (localhost:8765).
Owns the single ``word_cache`` instance (see ``word_cache.py``), fed by AnkiConnect
reads, and auto-creates per-language note types on demand via `ensure_language_models`.
"""

from __future__ import annotations

import base64
import logging
from typing import Any

import httpx

from . import note_type_sync
from .ai_circuit import AICircuitTripped
from .headwords import KnownWords, deck_scope, get_root_deck, known_query, known_vocabulary
from .note_type_sync import ModelSnapshot, TemplateTexts
from .note_types import CardType
from .settings import get_settings
from .word_cache import WordCache

log = logging.getLogger(__name__)

_client: httpx.Client | None = None
_client_url: str | None = None

# Cache of (note_type_prefix, language_code, card_type) -> model_name for
# models we have already verified exist in Anki this process lifetime.
_ensured_models: dict[tuple[str, str, str], str] = {}


def _get_client() -> tuple[httpx.Client, str]:
    global _client, _client_url
    settings = get_settings()
    url = settings.get("ankiConnectUrl", "http://localhost:8765")

    if _client is None or _client_url != url:
        if _client is not None:
            _client.close()
        _client = httpx.Client(timeout=10.0)
        _client_url = url
    return _client, url


def _invoke(action: str, **params: Any) -> Any:
    """Send a request to AnkiConnect and return the result."""
    client, url = _get_client()
    body: dict[str, Any] = {"action": action, "version": 6}
    if params:
        body["params"] = params
    resp = client.post(url, json=body)
    resp.raise_for_status()
    data = resp.json()
    if data.get("error"):
        raise RuntimeError(f"AnkiConnect error: {data['error']}")
    return data.get("result")


def _fetch_deck_notes(root_deck: str) -> list[dict[str, Any]]:
    """notesInfo for ``root_deck`` and all its descendants (the ``WordCache`` fetcher)."""
    query = deck_scope(root_deck)
    note_ids = _invoke("findNotes", query=query)
    if not note_ids:
        return []
    return _invoke("notesInfo", notes=note_ids)


def known_words(deck: str, recent_first: bool = True) -> KnownWords:
    """Headwords of ``deck`` (and subdecks) whose cards have left the new queue.

    Recently reviewed (``rated:7``) first when ``recent_first``; deduplicated; plus the
    most frequent words that appear only in sentences (``headwords.known_vocabulary``). Two
    ``findNotes`` plus one ``notesInfo``, no per-note round trips. Free (no AI).
    """
    ids: list[int] = []
    if recent_first:
        ids = _invoke("findNotes", query=known_query(deck, recent_only=True)) or []
    all_ids = _invoke("findNotes", query=known_query(deck)) or []
    seen = set(ids)
    ids = ids + [i for i in all_ids if i not in seen]
    if not ids:
        return KnownWords([], [])
    notes = _invoke("notesInfo", notes=ids) or []
    return known_vocabulary(notes, deck)


# The one word cache for this engine; main.py hands it to the routes that need it.
word_cache = WordCache(_fetch_deck_notes, lambda deck: known_words(deck, recent_first=False))


# --- Public API ---

def get_decks() -> list[str]:
    return _invoke("deckNames")


def get_models() -> list[str]:
    return _invoke("modelNames")


def get_model_fields(model_name: str) -> list[str]:
    return _invoke("modelFieldNames", modelName=model_name)


def create_model(
    model_name: str,
    fields: list[str],
    css: str,
    is_cloze: bool,
    templates: list[dict[str, str]],
) -> None:
    """Create a new note type via AnkiConnect's ``createModel`` action.

    ``templates`` is a list of dicts with ``Name``/``Front``/``Back`` keys,
    matching the AnkiConnect API shape.
    """
    _invoke(
        "createModel",
        modelName=model_name,
        inOrderFields=fields,
        css=css,
        isCloze=is_cloze,
        cardTemplates=templates,
    )


class _Store:
    """``NoteTypeStore`` over AnkiConnect."""

    def model_names(self) -> list[str]:
        return _invoke("modelNames") or []

    def field_names(self, model_name: str) -> list[str]:
        return _invoke("modelFieldNames", modelName=model_name) or []

    def read_model(self, model_name: str) -> ModelSnapshot:
        live = _invoke("modelTemplates", modelName=model_name) or {}
        css = (_invoke("modelStyling", modelName=model_name) or {}).get("css", "")
        return ModelSnapshot(
            templates={n: (t.get("Front", ""), t.get("Back", "")) for n, t in live.items()},
            css=css,
        )

    def create_model(
        self,
        model_name: str,
        fields: list[str],
        css: str,
        is_cloze: bool,
        templates: list[dict[str, str]],
    ) -> None:
        create_model(model_name, fields, css, is_cloze, templates)

    def add_fields(self, model_name: str, fields: list[str]) -> None:
        index = len(self.field_names(model_name))
        for name in fields:
            _invoke("modelFieldAdd", modelName=model_name, fieldName=name, index=index)
            index += 1

    def write_templates_and_css(
        self, model_name: str, templates: TemplateTexts, css: str
    ) -> None:
        payload = {n: {"Front": f, "Back": b} for n, (f, b) in templates.items()}
        _invoke("updateModelTemplates", model={"name": model_name, "templates": payload})
        log.info("Updating CSS on model %s", model_name)
        _invoke("updateModelStyling", model={"name": model_name, "css": css})


_store = _Store()


def ensure_language_models(
    language: dict[str, Any],
    note_type_prefix: str,
    tts_locale: str,
    card_types: list[CardType] | None = None,
) -> dict[str, str]:
    """Ensure note types exist in Anki for the given language (``{card_type: model_name}``)."""
    return note_type_sync.ensure_language_models(
        _store, _ensured_models, language, note_type_prefix, tts_locale, card_types
    )


def check_pending_migrations(
    language: dict[str, Any],
    note_type_prefix: str,
    tts_locale: str,
    card_types: list[CardType] | None = None,
) -> list[dict[str, Any]]:
    return note_type_sync.check_pending_migrations(
        _store, _ensured_models, language, note_type_prefix, tts_locale, card_types
    )


def check_migrations_for_deck(
    deck: str,
    card_types: list[CardType] | None = None,
) -> list[dict[str, Any]]:
    return note_type_sync.check_migrations_for_deck(
        _store, _ensured_models, get_settings(), deck, card_types
    )


def check_template_versions(
    note_type_prefix: str,
) -> list[dict[str, Any]]:
    return note_type_sync.check_template_versions(_store, get_settings(), note_type_prefix)


def update_model_templates(
    model_name: str,
    note_type_prefix: str,
    template_overrides: dict[str, dict[str, str]] | None = None,
    css_override: str | None = None,
) -> dict[str, Any]:
    return note_type_sync.update_model_templates(
        _store, get_settings(), model_name, note_type_prefix, template_overrides, css_override
    )


def search_notes(query: str) -> list[dict[str, Any]]:
    note_ids = _invoke("findNotes", query=query)
    if not note_ids:
        return []
    notes_info = _invoke("notesInfo", notes=note_ids)
    return [
        {
            "noteId": n["noteId"],
            "modelName": n["modelName"],
            "tags": n["tags"],
            "fields": n["fields"],
        }
        for n in notes_info
        if n is not None
    ]


def search_word(word: str, deck_name: str) -> dict[str, Any] | None:
    """Search for a word in the root deck across standard field names.

    Falls back to an in-memory/SQLite word cache when AnkiConnect is
    unreachable, returning a stub note so duplicate detection still works
    offline.
    """
    root_deck = get_root_deck(deck_name)
    try:
        escaped_deck = root_deck.replace("\\", "\\\\").replace('"', '\\"')
        escaped_word = word.replace("\\", "\\\\").replace('"', '\\"')

        word_fields = ("Front", "Word")
        field_queries = " OR ".join(
            f'{f}:"{escaped_word}"' for f in word_fields
        )
        query = f'deck:"{escaped_deck}" ({field_queries})'
        notes = search_notes(query)
        return notes[0] if notes else None
    except (httpx.HTTPError, RuntimeError):
        if word.lower() in word_cache.cached_words(root_deck):
            return {"noteId": 0, "modelName": "", "tags": [], "fields": {}}
        return None


def get_note(note_id: int) -> dict[str, Any] | None:
    notes = _invoke("notesInfo", notes=[note_id])
    if not notes or notes[0] is None:
        return None
    n = notes[0]
    return {
        "noteId": n["noteId"],
        "modelName": n["modelName"],
        "tags": n["tags"],
        "fields": n["fields"],
    }


def _store_media_file(filename: str, data: bytes) -> None:
    """Store an audio file in Anki's media folder via AnkiConnect."""
    _invoke("storeMediaFile", filename=filename, data=base64.b64encode(data).decode())


def create_card(
    deck: str,
    card_type: CardType,
    word: str,
    definition: str,
    native_definition: str,
    example: str,
    translation: str,
    vocab_templates: dict[str, bool] | None = None,
    tags: list[str] | None = None,
    distractors: list[dict[str, str]] | None = None,
) -> tuple[int, str]:
    """Create a new Anki note from a domain payload.

    The server resolves the deck's language, ensures the right note type
    exists in Anki (auto-creating it on first use), builds the field map,
    and finally calls ``addNote``. The client never deals with model names.

    Returns ``(note_id, model_name)`` so callers can record which note type
    was used (for session card display, history, etc.).
    """
    settings = get_settings()
    prepared = note_type_sync.prepare_card(
        settings,
        ensure_language_models,
        _store_media_file,
        deck,
        card_type,
        word,
        definition,
        native_definition,
        example,
        translation,
        vocab_templates,
        distractors,
    )
    model_name, fields = prepared.model_name, prepared.fields

    log.info("Creating %s card with model: %s", card_type, model_name)
    log.debug("Fields: %s", fields)

    note_id = _invoke(
        "addNote",
        note={
            "deckName": deck,
            "modelName": model_name,
            "fields": fields,
            "tags": tags or ["auto-generated"],
            "options": {"allowDuplicate": True},
        },
    )

    if note_id is None:
        raise RuntimeError(
            f"Cannot create note. The first field of note type '{model_name}' may be empty."
        )

    # Add to word cache
    if word:
        word_cache.add_word(word, deck)

    return note_id, model_name


def delete_note(note_id: int) -> None:
    _invoke("deleteNotes", notes=[note_id])


def sync() -> None:
    _invoke("sync")


def get_status() -> dict[str, bool]:
    """Check whether AnkiConnect is reachable."""
    return {"connected": test_connection()}


def test_connection() -> bool:
    try:
        _invoke("version")
        # Free refresh only (AnkiConnect reads): this is the status poll, which must never
        # start a paid lemma-index build. The build runs from the comprehensibility route.
        try:
            word_cache.refresh()
        except (httpx.HTTPError, RuntimeError, AICircuitTripped) as e:
            log.warning("Word cache refresh failed: %s", e)
        return True
    except (httpx.HTTPError, RuntimeError):
        return False


def reset_ensured_models_cache() -> None:
    """Drop the ensured-models cache (used by tests)."""
    _ensured_models.clear()
