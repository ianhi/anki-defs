"""Tests for the engine-independent note-type logic, against a fake store."""

from __future__ import annotations

from typing import Any

import pytest

from anki_defs.services import note_type_sync
from anki_defs.services.note_type_sync import ModelSnapshot
from anki_defs.services.note_types import render_note_type

LANG = {"code": "bn-IN", "name": "Bangla (India)", "ttsLocale": "bn-IN"}
SETTINGS: dict[str, Any] = {}
MODEL = "anki-defs-bn-IN"


def _rendered() -> dict[str, Any]:
    return render_note_type("vocab", LANG, "anki-defs", "bn-IN")


class FakeStore:
    """In-memory note types; records every write."""

    def __init__(self) -> None:
        self.models: dict[str, dict[str, Any]] = {}
        self.writes: list[tuple[str, tuple[Any, ...]]] = []

    def add_current_vocab(self, *, drop_field: str | None = None, version: int | None = None):
        r = _rendered()
        templates = {}
        for t in r["templates"]:
            front, back = t["Front"], t["Back"]
            if version is not None:
                front = front.replace(f"card-template:v{r['version']}", f"card-template:v{version}")
                back = back.replace(f"card-template:v{r['version']}", f"card-template:v{version}")
            templates[t["Name"]] = (front, back)
        self.models[MODEL] = {
            "fields": [f for f in r["fields"] if f != drop_field],
            "templates": templates,
            "css": r["css"],
        }

    def model_names(self) -> list[str]:
        return list(self.models)

    def field_names(self, model_name: str) -> list[str]:
        return list(self.models[model_name]["fields"])

    def read_model(self, model_name: str) -> ModelSnapshot:
        m = self.models[model_name]
        return ModelSnapshot(templates=dict(m["templates"]), css=m["css"])

    def create_model(self, model_name, fields, css, is_cloze, templates) -> None:
        self.writes.append(("create_model", (model_name,)))
        self.models[model_name] = {"fields": list(fields), "templates": {}, "css": css}

    def add_fields(self, model_name: str, fields: list[str]) -> None:
        self.writes.append(("add_fields", (model_name, tuple(fields))))
        self.models[model_name]["fields"].extend(fields)

    def write_templates_and_css(self, model_name, templates, css) -> None:
        self.writes.append(("write_templates_and_css", (model_name,)))
        self.models[model_name]["templates"] = dict(templates)
        self.models[model_name]["css"] = css


@pytest.fixture
def store() -> FakeStore:
    return FakeStore()


def _ensure(store, ensured, cts=("vocab",)):
    return note_type_sync.ensure_language_models(
        store, ensured, LANG, "anki-defs", "bn-IN", list(cts)
    )


class TestEnsureLanguageModels:
    def test_creates_missing_model_once(self, store):
        ensured: dict = {}
        assert _ensure(store, ensured) == {"vocab": MODEL}
        assert store.writes == [("create_model", (MODEL,))]
        store.writes.clear()
        assert _ensure(store, ensured) == {"vocab": MODEL}  # cached: no store traffic
        assert store.writes == []

    def test_up_to_date_model_is_left_alone(self, store):
        store.add_current_vocab()
        _ensure(store, {})
        assert store.writes == []

    def test_existing_model_only_gains_missing_fields(self, store):
        store.add_current_vocab(drop_field="Word")
        before = store.models[MODEL]["templates"], store.models[MODEL]["css"]
        _ensure(store, {})
        assert store.writes == [("add_fields", (MODEL, ("Word",)))]
        assert (store.models[MODEL]["templates"], store.models[MODEL]["css"]) == before

    def test_no_card_types_means_all(self, store):
        result = note_type_sync.ensure_language_models(store, {}, LANG, "anki-defs", "bn-IN")
        assert set(result) == {"vocab", "cloze", "mcCloze"}


class TestPendingMigrations:
    def test_reports_missing_fields_without_modifying(self, store):
        store.add_current_vocab(drop_field="Word")
        pending = note_type_sync.check_pending_migrations(
            store, {}, LANG, "anki-defs", "bn-IN", ["vocab"]
        )
        assert pending == [{"modelName": MODEL, "newFields": ["Word"]}]
        assert store.writes == []

    def test_new_models_and_ensured_models_are_not_pending(self, store):
        assert (
            note_type_sync.check_pending_migrations(
                store, {}, LANG, "anki-defs", "bn-IN", ["vocab"]
            )
            == []
        )
        store.add_current_vocab(drop_field="Word")
        ensured = {("anki-defs", "bn-IN", "vocab"): MODEL}
        assert (
            note_type_sync.check_pending_migrations(
                store, ensured, LANG, "anki-defs", "bn-IN", ["vocab"]
            )
            == []
        )


class TestTemplateVersions:
    def test_up_to_date_has_no_issues(self, store):
        store.add_current_vocab()
        assert note_type_sync.check_template_versions(store, SETTINGS, "anki-defs") == []

    def test_older_template_version_is_reported_not_applied(self, store):
        store.add_current_vocab(version=_rendered()["version"] - 1)
        issues = note_type_sync.check_template_versions(store, SETTINGS, "anki-defs")
        assert len(issues) == 1
        issue = issues[0]
        assert issue["modelName"] == MODEL and issue["cardType"] == "vocab"
        assert issue["staleTemplates"]
        assert all(
            t["currentVersion"] == _rendered()["version"] - 1 for t in issue["staleTemplates"]
        )
        assert issue["missingFields"] == [] and not issue["cssOutdated"]
        assert store.writes == []

    def test_reports_missing_field_and_changed_css(self, store):
        store.add_current_vocab(drop_field="Word")
        store.models[MODEL]["css"] = ".custom {}"
        (issue,) = note_type_sync.check_template_versions(store, SETTINGS, "anki-defs")
        assert issue["missingFields"] == ["Word"]
        assert issue["cssOutdated"] and issue["currentCss"] == ".custom {}"

    def test_multiple_choice_cloze_is_checked(self, store):
        """``-mc-cloze`` also ends with ``-cloze``: the longer suffix decides the card type."""
        (model,) = _ensure(store, {}, ("mcCloze",)).values()
        store.models[model]["css"] = ".custom {}"
        (issue,) = note_type_sync.check_template_versions(store, SETTINGS, "anki-defs")
        assert issue["modelName"] == model and issue["cardType"] == "mcCloze"

    def test_ignores_other_prefixes_and_unknown_languages(self, store):
        store.models["other-bn-IN"] = {"fields": [], "templates": {}, "css": ""}
        store.models["anki-defs-xx-NOPE"] = {"fields": [], "templates": {}, "css": ""}
        assert note_type_sync.check_template_versions(store, SETTINGS, "anki-defs") == []


class TestUpdateModelTemplates:
    def test_applies_overrides_and_adds_missing_fields(self, store):
        store.add_current_vocab(drop_field="Word", version=0)
        name = _rendered()["templates"][0]["Name"]
        result = note_type_sync.update_model_templates(
            store,
            SETTINGS,
            MODEL,
            "anki-defs",
            {name: {"front": "FRONT"}},
            css_override="CSS",
        )
        assert result == {"modelName": MODEL, "version": _rendered()["version"], "updated": True}
        assert [w[0] for w in store.writes] == ["add_fields", "write_templates_and_css"]
        front, back = store.models[MODEL]["templates"][name]
        assert front == "FRONT"
        assert back == _rendered()["templates"][0]["Back"]  # not overridden: rendered default
        assert store.models[MODEL]["css"] == "CSS"

    def test_unknown_model_or_language_is_a_value_error(self, store):
        with pytest.raises(ValueError, match="Model not found"):
            note_type_sync.update_model_templates(store, SETTINGS, MODEL, "anki-defs")
        with pytest.raises(ValueError, match="Unknown language"):
            note_type_sync.update_model_templates(store, SETTINGS, "anki-defs-xx-NOPE", "anki-defs")

    def test_a_note_type_not_of_the_app_is_never_written(self, store):
        # Parses as the app's Bengali vocab type, but the user named it.
        lookalike = "my-cards: bn-IN"  # 10 characters, then the language
        store.models[lookalike] = {"fields": [], "templates": {}, "css": ""}
        with pytest.raises(ValueError, match="Not a note type of this app"):
            note_type_sync.update_model_templates(store, SETTINGS, lookalike, "anki-defs")
        assert store.writes == []
