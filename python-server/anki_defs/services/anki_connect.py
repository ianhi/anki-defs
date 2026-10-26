"""AnkiConnect transport for the standalone server.

Talks to Anki Desktop through the AnkiConnect add-on API (localhost:8765). Only I/O lives
here; every decision is in ``anki_engine.AnkiEngine``, which the add-on shares.
"""

from __future__ import annotations

import base64
import logging
from typing import Any

import httpx

from .anki_engine import AnkiEngine
from .note_type_sync import ModelSnapshot, TemplateTexts
from .settings import get_settings

log = logging.getLogger(__name__)

_client: httpx.Client | None = None
_client_url: str | None = None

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


class _Transport:
    """``AnkiTransport`` over AnkiConnect actions."""

    def deck_names(self) -> list[str]:
        return _invoke("deckNames") or []

    def model_names(self) -> list[str]:
        return _invoke("modelNames") or []

    def field_names(self, model_name: str) -> list[str]:
        return _invoke("modelFieldNames", modelName=model_name) or []

    def find_notes(self, query: str) -> list[int]:
        return _invoke("findNotes", query=query) or []

    def notes_info(self, note_ids: list[int]) -> list[dict[str, Any]]:
        if not note_ids:
            return []
        return [
            {
                "noteId": n["noteId"],
                "modelName": n["modelName"],
                "tags": n["tags"],
                "fields": n["fields"],
            }
            for n in _invoke("notesInfo", notes=note_ids) or []
            if n  # AnkiConnect returns {} (or null) for a missing id
        ]

    def add_note(
        self, deck: str, model_name: str, fields: dict[str, str], tags: list[str]
    ) -> int:
        note_id = _invoke(
            "addNote",
            note={
                "deckName": deck,
                "modelName": model_name,
                "fields": fields,
                "tags": tags,
                "options": {"allowDuplicate": True},
            },
        )
        if note_id is None:
            raise RuntimeError(
                f"Cannot create note. The first field of note type '{model_name}' may be empty."
            )
        return note_id

    def delete_notes(self, note_ids: list[int]) -> None:
        _invoke("deleteNotes", notes=note_ids)

    def store_media(self, filename: str, data: bytes) -> None:
        _invoke("storeMediaFile", filename=filename, data=base64.b64encode(data).decode())

    def sync(self) -> None:
        _invoke("sync")

    def is_connected(self) -> bool:
        _invoke("version")
        return True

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
        _invoke(
            "createModel",
            modelName=model_name,
            inOrderFields=fields,
            css=css,
            isCloze=is_cloze,
            cardTemplates=templates,
        )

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


# The standalone server's engine; main.py hands it (and its word cache) to the routes.
engine = AnkiEngine(_Transport(), get_settings)
