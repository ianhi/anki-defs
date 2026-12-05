"""Anki collection transport for the add-on -- direct access via mw.col.

Only I/O lives here; every decision is in ``anki_engine.AnkiEngine``, which the
standalone server shares. Each transport method is ``@main_thread``, so the engine can
call it from any thread (Bottle's request threads, daemon threads) and slow work between
calls (TTS synthesis in ``create_card``) never blocks Qt's main thread.
"""

from anki.errors import NotFoundError
from anki_defs._services.anki_engine import AnkiEngine
from anki_defs._services.note_type_sync import ModelSnapshot
from anki_defs.server.bridge import main_thread
from aqt import mw

# Anki's MODEL_CLOZE constant.
_MODEL_CLOZE = 1


def _col():
    """Get the collection, raising if not available."""
    if mw.col is None:
        raise RuntimeError("Anki collection not available")
    return mw.col


def _model(col, model_name):
    model = col.models.by_name(model_name)
    if model is None:
        raise ValueError("Model not found: {}".format(model_name))
    return model


class _Transport:
    """``AnkiTransport`` over ``mw.col``."""

    @main_thread
    def deck_names(self):
        return [d.name for d in _col().decks.all_names_and_ids()]

    @main_thread
    def model_names(self):
        return [m.name for m in _col().models.all_names_and_ids()]

    @main_thread
    def field_names(self, model_name):
        return [f["name"] for f in _model(_col(), model_name)["flds"]]

    @main_thread
    def find_notes(self, query):
        return list(_col().find_notes(query))

    @main_thread
    def notes_info(self, note_ids):
        """One SQL read for all notes (``get_note`` per note is a backend round trip each),
        with note-type names and fields looked up once per note type."""
        col = _col()
        ids = [int(i) for i in note_ids]
        rows = []
        for start in range(0, len(ids), 5000):  # far under SQLite's statement size limit
            chunk = ids[start : start + 5000]
            rows += col.db.all(
                "select id, mid, tags, flds from notes where id in ({})".format(
                    ",".join(map(str, chunk))
                )
            )
        models = {}
        by_id = {}
        for nid, mid, tags, flds in rows:
            if mid not in models:
                model = col.models.get(mid)
                models[mid] = (
                    (model["name"], [f["name"] for f in model["flds"]]) if model else ("", [])
                )
            model_name, field_names = models[mid]
            values = flds.split("\x1f")
            by_id[nid] = {
                "noteId": nid,
                "modelName": model_name,
                "tags": tags.split(),
                "fields": {
                    name: {"value": values[i], "order": i}
                    for i, name in enumerate(field_names)
                    if i < len(values)
                },
            }
        return [by_id[i] for i in ids if i in by_id]

    @main_thread
    def add_note(self, deck, model_name, fields, tags):
        col = _col()
        model = _model(col, model_name)
        target = col.decks.by_name(deck)
        if not target:
            raise ValueError("Deck not found: {}".format(deck))
        note = col.new_note(model)
        field_map = col.models.field_map(model)
        for field_name, value in fields.items():
            if field_name in field_map:
                note.fields[field_map[field_name][0]] = value
        note.tags = list(tags)
        if note.fields_check() == 2:  # empty first field (1 = duplicate, which we allow)
            raise ValueError("First field is empty")
        col.add_note(note, target["id"])
        return note.id

    @main_thread
    def delete_notes(self, note_ids):
        col = _col()
        for nid in note_ids:
            try:
                col.get_note(nid)
            except NotFoundError:
                raise ValueError("Note not found: {}".format(nid))
        col.remove_notes(list(note_ids))

    @main_thread
    def store_media(self, filename, data):
        return _col().media.write_data(filename, data)

    @main_thread
    def sync(self):
        mw.on_sync_button_clicked()

    @main_thread
    def is_connected(self):
        return mw.col is not None

    @main_thread
    def read_model(self, model_name):
        model = _model(_col(), model_name)
        return ModelSnapshot(
            templates={t["name"]: (t["qfmt"], t["afmt"]) for t in model["tmpls"]},
            css=model.get("css", ""),
        )

    @main_thread
    def create_model(self, model_name, fields, css, is_cloze, templates):
        """``templates`` items have ``Name``/``Front``/``Back`` keys."""
        col = _col()
        model = col.models.new(model_name)
        if is_cloze:
            model["type"] = _MODEL_CLOZE
        for field_name in fields:
            col.models.add_field(model, col.models.new_field(field_name))
        model["css"] = css
        for tmpl in templates:
            template = col.models.new_template(tmpl["Name"])
            template["qfmt"] = tmpl["Front"]
            template["afmt"] = tmpl["Back"]
            col.models.add_template(model, template)
        col.models.add(model)

    @main_thread
    def add_fields(self, model_name, fields):
        # Only adds fields -- never touches templates or CSS. Modifying templates
        # would destroy user customizations and trigger a forced one-way sync in
        # Anki (schema modification bumps scm).
        col = _col()
        model = _model(col, model_name)
        for name in fields:
            col.models.add_field(model, col.models.new_field(name))
        col.models.update_dict(model)

    @main_thread
    def write_templates_and_css(self, model_name, templates, css):
        col = _col()
        model = _model(col, model_name)
        for live in model["tmpls"]:
            if live["name"] in templates:
                live["qfmt"], live["afmt"] = templates[live["name"]]
        model["css"] = css
        col.models.update_dict(model)


def _get_settings():
    # Local import to avoid a circular import during addon startup.
    from .settings_service import get_settings

    return get_settings()


# The add-on's engine; handlers hand it (and its word cache) to the routes.
engine = AnkiEngine(_Transport(), _get_settings)
