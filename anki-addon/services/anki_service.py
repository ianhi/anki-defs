"""Anki collection operations -- direct access via mw.col.

All public functions use @main_thread to safely access the collection
from any thread (Bottle's request threads, daemon threads, etc.).
"""

from anki.errors import NotFoundError
from anki_defs._services import note_type_sync as _note_type_sync
from anki_defs._services.headwords import (
    deck_scope,
    KnownWords,
    get_root_deck,
    known_query,
    known_vocabulary,
)
from anki_defs._services.word_cache import WordCache
from anki_defs.server.bridge import main_thread
from aqt import mw

# Cache of (note_type_prefix, language_code, card_type) -> model_name for
# models we have already verified/created this process lifetime.
_ensured_models = {}


@main_thread
def get_decks():
    """List all deck names."""
    col = _col()
    deck_list = col.decks.all_names_and_ids()
    return [d.name for d in deck_list]


@main_thread
def get_models():
    """List all note type names."""
    col = _col()
    model_list = col.models.all_names_and_ids()
    return [m.name for m in model_list]


@main_thread
def get_model_fields(model_name):
    """Get ordered field names for a note type."""
    col = _col()
    model = col.models.by_name(model_name)
    if not model:
        raise ValueError("Model not found: {}".format(model_name))
    field_map = col.models.field_map(model)
    return sorted(field_map.keys(), key=lambda f: field_map[f][0])


@main_thread
def search_notes(query):
    """Search notes by Anki query string."""
    col = _col()
    note_ids = col.find_notes(query)
    results = []
    for nid in note_ids:
        note = col.get_note(nid)
        results.append(_note_to_dict(col, note))
    return results


@main_thread
def search_word(word, deck_name):
    """Search for a word in the standard Word/Front fields within a deck."""
    col = _col()
    escaped_deck = deck_name.replace("\\", "\\\\").replace('"', '\\"')
    escaped_word = word.replace("\\", "\\\\").replace('"', '\\"')

    # Auto-created note types always name the headword field "Word". Probe
    # "Front" too so duplicate detection keeps working on legacy/user notes.
    word_fields = ("Front", "Word")
    field_queries = " OR ".join('{}:"{}"'.format(f, escaped_word) for f in word_fields)
    query = 'deck:"{}" ({})'.format(escaped_deck, field_queries)

    note_ids = col.find_notes(query)
    if not note_ids:
        return None
    note = col.get_note(note_ids[0])
    return _note_to_dict(col, note)


@main_thread
def search_words(words, deck_name):
    """Search for multiple words, returning a dict of word -> note_dict."""
    results = {}
    for word in words:
        note = search_word(word, deck_name)
        if note:
            results[word] = note
    return results


@main_thread
def get_note(note_id):
    """Get a note by ID."""
    col = _col()
    try:
        note = col.get_note(note_id)
    except NotFoundError:
        # Anki's backend maps a missing note to anki.errors.NotFoundError.
        return None
    return _note_to_dict(col, note)


@main_thread
def create_model(model_name, fields, css, is_cloze, templates):
    """Create a new note type in the Anki collection.

    ``templates`` is a list of dicts with ``Name``/``Front``/``Back`` keys
    (mirroring the AnkiConnect createModel shape used on the standalone
    server side, so both backends share the same contract).
    """
    col = _col()
    model = col.models.new(model_name)
    if is_cloze:
        # Anki's MODEL_CLOZE constant is 1.
        model["type"] = 1
    for field_name in fields:
        field = col.models.new_field(field_name)
        col.models.add_field(model, field)
    model["css"] = css
    for tmpl in templates:
        template = col.models.new_template(tmpl["Name"])
        template["qfmt"] = tmpl["Front"]
        template["afmt"] = tmpl["Back"]
        col.models.add_template(model, template)
    col.models.add(model)
    return model


class _Store:
    """``NoteTypeStore`` over ``mw.col``.

    Only ever used from inside the ``@main_thread`` functions below, which is what
    makes touching the collection here safe.
    """

    def model_names(self):
        return [m.name for m in _col().models.all_names_and_ids()]

    def _model(self, model_name):
        model = _col().models.by_name(model_name)
        if model is None:
            raise ValueError("Model not found: {}".format(model_name))
        return model

    def field_names(self, model_name):
        return [f["name"] for f in self._model(model_name)["flds"]]

    def read_model(self, model_name):
        model = self._model(model_name)
        return _note_type_sync.ModelSnapshot(
            templates={t["name"]: (t["qfmt"], t["afmt"]) for t in model["tmpls"]},
            css=model.get("css", ""),
        )

    def create_model(self, model_name, fields, css, is_cloze, templates):
        create_model(model_name, fields, css, is_cloze, templates)

    def add_fields(self, model_name, fields):
        # Only adds fields -- never touches templates or CSS. Modifying templates
        # would destroy user customizations and trigger a forced one-way sync in
        # Anki (schema modification bumps scm).
        col = _col()
        model = self._model(model_name)
        for name in fields:
            col.models.add_field(model, col.models.new_field(name))
        col.models.update_dict(model)

    def write_templates_and_css(self, model_name, templates, css):
        model = self._model(model_name)
        for live in model["tmpls"]:
            if live["name"] in templates:
                live["qfmt"], live["afmt"] = templates[live["name"]]
        model["css"] = css
        _col().models.update_dict(model)


_store = _Store()


@main_thread
def ensure_language_models(language, note_type_prefix, tts_locale, card_types=None):
    """Ensure note types exist in the collection for the language (``{card_type: model_name}``)."""
    return _note_type_sync.ensure_language_models(
        _store, _ensured_models, language, note_type_prefix, tts_locale, card_types
    )


@main_thread
def check_pending_migrations(language, note_type_prefix, tts_locale, card_types=None):
    """Note types that need field additions, without modifying anything."""
    return _note_type_sync.check_pending_migrations(
        _store, _ensured_models, language, note_type_prefix, tts_locale, card_types
    )


@main_thread
def check_migrations_for_deck(deck, card_types=None):
    """Convenience wrapper: resolve deck language and check for pending migrations."""
    from .settings_service import get_settings

    return _note_type_sync.check_migrations_for_deck(
        _store, _ensured_models, get_settings(), deck, card_types
    )


@main_thread
def check_template_versions(note_type_prefix):
    """Models matching the prefix with outdated templates, CSS or missing fields."""
    from .settings_service import get_settings

    return _note_type_sync.check_template_versions(_store, get_settings(), note_type_prefix)


@main_thread
def update_model_templates(
    model_name, note_type_prefix, template_overrides=None, css_override=None
):
    """Update a model's templates and CSS (``template_overrides``: ``{name: {front, back}}``)."""
    from .settings_service import get_settings

    return _note_type_sync.update_model_templates(
        _store, get_settings(), model_name, note_type_prefix, template_overrides, css_override
    )


@main_thread
def _store_media(filename, data):
    """Write into the collection's media folder (hops to the main thread)."""
    _col().media.write_data(filename, data)


def create_card(
    deck,
    card_type,
    word,
    definition,
    native_definition,
    example,
    translation,
    vocab_templates=None,
    tags=None,
    distractors=None,
):
    """Domain-payload wrapper around create_note.

    Deliberately NOT ``@main_thread``: it runs on the calling (Bottle) thread so the
    slow, paid TTS synthesis inside ``prepare_card`` never blocks Qt's main thread.
    The collection work hops to main in small steps -- ``ensure_language_models``,
    each ``_store_media`` write and ``create_note`` are each ``@main_thread``.
    """
    # Local import to avoid a circular import during addon startup.
    from .settings_service import get_settings

    prepared = _note_type_sync.prepare_card(
        get_settings(),
        ensure_language_models,
        _store_media,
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

    note_id = create_note(deck, model_name, fields, tags)
    if word:
        word_cache.add_word(word, deck)  # visible to the next comprehensibility check
    return note_id, model_name


def reset_ensured_models_cache():
    """Drop the ensured-models cache (used by tests)."""
    _ensured_models.clear()


@main_thread
def create_note(deck_name, model_name, fields, tags=None):
    """Create a new note. fields is a dict of {field_name: value}."""
    col = _col()
    model = col.models.by_name(model_name)
    if not model:
        raise ValueError("Model not found: {}".format(model_name))

    deck = col.decks.by_name(deck_name)
    if not deck:
        raise ValueError("Deck not found: {}".format(deck_name))

    note = col.new_note(model)

    field_map = col.models.field_map(model)
    for field_name, value in fields.items():
        if field_name in field_map:
            ord_idx = field_map[field_name][0]
            note.fields[ord_idx] = value

    if tags:
        note.tags = tags
    else:
        note.tags = ["auto-generated"]

    check = note.fields_check()
    if check == 2:  # empty first field
        raise ValueError("First field is empty")
    # check == 1 means duplicate — we allow duplicates (user already confirmed)

    col.add_note(note, deck["id"])
    return note.id


@main_thread
def delete_note(note_id):
    """Delete a note by ID. Only deletes notes with the 'auto-generated' tag."""
    col = _col()
    try:
        note = col.get_note(note_id)
    except NotFoundError:
        raise ValueError("Note not found: {}".format(note_id))
    if "auto-generated" not in note.tags:
        raise ValueError("Cannot delete note without 'auto-generated' tag")
    col.remove_notes([note_id])


def _notes_by_ids(col, note_ids):
    """Notes-info dicts (``{"noteId", "fields"}``) for ``note_ids``, in that order.

    One SQL read for all notes (``get_note`` per note is a backend round trip each), with
    field names looked up once per note type.
    """
    ids = [int(i) for i in note_ids]
    if not ids:
        return []
    rows = []
    for start in range(0, len(ids), 5000):  # keep each statement far under SQLite's size limit
        chunk = ids[start : start + 5000]
        rows += col.db.all(
            "select id, mid, flds from notes where id in ({})".format(",".join(map(str, chunk)))
        )
    field_names = {}
    by_id = {}
    for nid, mid, flds in rows:
        if mid not in field_names:
            model = col.models.get(mid)
            field_names[mid] = [f["name"] for f in model["flds"]] if model else []
        values = flds.split("\x1f")
        by_id[nid] = {
            "noteId": nid,
            "fields": {
                name: {"value": values[i], "order": i}
                for i, name in enumerate(field_names[mid])
                if i < len(values)
            },
        }
    return [by_id[i] for i in ids if i in by_id]


@main_thread
def fetch_deck_notes(root_deck):
    """Notes-info for ``root_deck`` and all descendants (the add-on's ``WordCache`` fetcher)."""
    col = _col()
    return _notes_by_ids(col, col.find_notes(deck_scope(root_deck)))


@main_thread
def known_words(deck, recent_first=True):
    """Headwords of ``deck`` (and subdecks) whose cards have left the new queue.

    Recently reviewed (``rated:7``) first when ``recent_first``; deduplicated, plus the most
    frequent words seen only in sentences (``known_vocabulary``). Two searches and one SQL read on the main thread; free (no AI).
    """
    col = _col()
    ids = list(col.find_notes(known_query(deck, recent_only=True))) if recent_first else []
    seen = set(ids)
    ids += [i for i in col.find_notes(known_query(deck)) if i not in seen]
    if not ids:
        return KnownWords([], [])
    return known_vocabulary(_notes_by_ids(col, ids), deck)


@main_thread
def sync():
    """Trigger Anki sync."""
    mw.on_sync_button_clicked()


@main_thread
def get_status():
    """Check if collection is available."""
    return {"connected": mw.col is not None}


def _col():
    """Get the collection, raising if not available."""
    if mw.col is None:
        raise RuntimeError("Anki collection not available")
    return mw.col


def _note_to_dict(col, note):
    """Convert an Anki note to a dict matching the API contract."""
    nt = note.note_type()
    field_map = col.models.field_map(nt)
    fields = {}
    for name, (ord_idx, _) in field_map.items():
        fields[name] = {"value": note.fields[ord_idx], "order": ord_idx}
    return {
        "noteId": note.id,
        "modelName": nt["name"],
        "tags": list(note.tags),
        "fields": fields,
    }


# The add-on's word cache (comprehensibility, graded reader). Owned here, like
# anki_connect.word_cache, so create_card can add new words without waiting for the TTL.
word_cache = WordCache(fetch_deck_notes)
