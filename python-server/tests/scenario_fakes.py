"""Fakes for route scenarios (``shared/conformance/routes/``, see ``shared/DOCS/conformance.md``).

Only I/O is faked: the collection under the real ``AnkiEngine`` (:class:`FakeTransport`) and
the one provider call the gateway makes (:class:`ScriptedProvider`). The breaker, usage
recording, prompt building and every route stay real.
"""

from __future__ import annotations

import base64
import re
from dataclasses import dataclass
from typing import Any

import httpx
import pytest

from anki_defs.services import ai_circuit, gateway
from anki_defs.services.note_type_sync import ModelSnapshot, TemplateTexts
from anki_defs.services.tts_providers import TtsProvider

# The first note added to the fake collection gets max(this, highest seeded id) + 1.
FIRST_NOTE_ID_AFTER = 1000

_QUOTED = re.compile(r'"((?:[^"\\]|\\.)*)"')
_UNESCAPE = re.compile(r"\\(.)")
# Query text outside quoted terms: boolean glue plus the one status filter the engine uses.
_ALLOWED_GLUE = {"OR", "(", ")", "-is:new"}


def _unescape(term: str) -> str:
    return _UNESCAPE.sub(r"\1", term)


class FakeTransport:
    """An in-memory collection behind ``AnkiTransport`` (and ``NoteTypeStore``).

    ``find_notes`` understands exactly what the engine's query builders emit: quoted
    ``deck:NAME`` / ``deck:NAME::*`` terms (any match), quoted ``Field:value`` terms (any
    match, case-insensitive whole-field), ``-is:new`` (the note's ``studied`` flag) and
    ``rated:N`` (ignored). Anything else raises, so a new kind of query cannot pass silently.
    """

    def __init__(self, spec: dict[str, Any]) -> None:
        self.decks: list[str] = list(spec.get("decks", []))
        self.models: dict[str, dict[str, Any]] = {}
        for m in spec.get("models", []):
            self.models[m["name"]] = {
                "fields": list(m["fields"]),
                "templates": {t["name"]: (t["front"], t["back"]) for t in m["templates"]},
                "css": m.get("css", ""),
                "isCloze": bool(m.get("isCloze", False)),
            }
        self.notes: dict[int, dict[str, Any]] = {
            n["noteId"]: dict(n) for n in spec.get("notes", [])
        }
        self._next_id = max([FIRST_NOTE_ID_AFTER, *self.notes]) + 1
        self.media: list[str] = []

    # --- AnkiTransport ---

    def deck_names(self) -> list[str]:
        return list(self.decks)

    def is_connected(self) -> bool:
        return True

    def sync(self) -> None:
        return None

    def store_media(self, filename: str, data: bytes) -> str:
        self.media.append(filename)
        return filename

    def find_notes(self, query: str) -> list[int]:
        terms = [_unescape(t) for t in _QUOTED.findall(query)]
        glue = _QUOTED.sub(" ", query).replace("(", " ( ").replace(")", " ) ").split()
        unknown = [g for g in glue if g not in _ALLOWED_GLUE and not g.startswith("rated:")]
        if unknown:
            raise AssertionError(f"FakeTransport cannot evaluate {unknown} in {query!r}")
        decks = [t[len("deck:") :] for t in terms if t.startswith("deck:")]
        fields = [t.split(":", 1) for t in terms if not t.startswith("deck:")]
        return [
            nid
            for nid, note in self.notes.items()
            if (not decks or any(_in_deck(note["deck"], d) for d in decks))
            and (not fields or any(_field_is(note, name, value) for name, value in fields))
            and ("-is:new" not in glue or note.get("studied", False))
        ]

    def notes_info(self, note_ids: list[int]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for nid in note_ids:
            note = self.notes.get(nid)
            if note is None:
                continue
            names = self.models[note["model"]]["fields"]
            out.append(
                {
                    "noteId": nid,
                    "modelName": note["model"],
                    "tags": list(note.get("tags", [])),
                    "fields": {
                        name: {"value": note["fields"].get(name, ""), "order": i}
                        for i, name in enumerate(names)
                    },
                }
            )
        return out

    def add_note(self, deck: str, model_name: str, fields: dict[str, str], tags: list[str]) -> int:
        if deck not in self.decks:
            raise RuntimeError(f"deck was not found: {deck}")
        if model_name not in self.models:
            raise RuntimeError(f"model was not found: {model_name}")
        nid = self._next_id
        self._next_id += 1
        self.notes[nid] = {
            "noteId": nid,
            "deck": deck,
            "model": model_name,
            "tags": list(tags),
            "fields": dict(fields),
        }
        return nid

    # --- NoteTypeStore ---

    def model_names(self) -> list[str]:
        return list(self.models)

    def field_names(self, model_name: str) -> list[str]:
        return list(self.models[model_name]["fields"])

    def read_model(self, model_name: str) -> ModelSnapshot:
        model = self.models[model_name]
        return ModelSnapshot(templates=dict(model["templates"]), css=model["css"])

    def create_model(
        self,
        model_name: str,
        fields: list[str],
        css: str,
        is_cloze: bool,
        templates: list[dict[str, str]],
    ) -> None:
        self.models[model_name] = {
            "fields": list(fields),
            "templates": {t["Name"]: (t["Front"], t["Back"]) for t in templates},
            "css": css,
            "isCloze": is_cloze,
        }

    def add_fields(self, model_name: str, fields: list[str]) -> None:
        self.models[model_name]["fields"].extend(fields)

    def write_templates_and_css(self, model_name: str, templates: TemplateTexts, css: str) -> None:
        self.models[model_name]["templates"] = dict(templates)
        self.models[model_name]["css"] = css


def _in_deck(note_deck: str, term: str) -> bool:
    if term.endswith("::*"):
        return note_deck.startswith(term[:-1])
    return note_deck == term


def _field_is(note: dict[str, Any], name: str, value: str) -> bool:
    return note["fields"].get(name, "").strip().casefold() == value.strip().casefold()


class ScriptExhausted(Exception):
    """The scenario scripted fewer provider replies than the app asked for."""


@dataclass(frozen=True)
class RecordedRequest:
    purpose: str
    capability: str
    system: str
    user: str


class ScriptedProvider:
    """Stands in for the gateway's transport seam (``gateway._invoke``).

    Replies come from the scenario's ``ai`` list in order. Everything above the seam runs for
    real: the capability guard, the breaker, usage normalization and recording. A request is
    recorded before its reply is chosen, so a call beyond the script still shows up in
    ``requests`` (and fails the scenario) rather than disappearing into an error.
    """

    def __init__(self, replies: list[dict[str, Any]]) -> None:
        self._replies = list(replies)
        self.requests: list[RecordedRequest] = []

    def __call__(self, spec: gateway.CallSpec, model: str) -> dict[str, Any]:
        self.requests.append(RecordedRequest(spec.purpose, spec.capability, spec.system, spec.user))
        if not self._replies:
            raise ScriptExhausted(f"no scripted reply left for {spec.purpose!r}")
        reply = self._replies.pop(0)
        if "error" in reply:
            raise _provider_error(reply["error"])
        return {"text": reply["text"], "usage": dict(reply["usage"])}


def _provider_error(kind: str) -> httpx.HTTPStatusError:
    assert kind == "http_500", kind
    request = httpx.Request("POST", "https://provider.invalid/chat/completions")
    return httpx.HTTPStatusError(
        "Server error '500 Internal Server Error'",
        request=request,
        response=httpx.Response(500, request=request, text="upstream failure"),
    )


@dataclass(frozen=True)
class RecordedSpeech:
    provider: str
    text: str
    locale: str
    voice: str | None


class ScriptedSpeech:
    """Stands in for the TTS providers' one paid call (``TtsProvider.synthesize``).

    Replies come from the scenario's ``tts`` list in order. Everything above the provider runs
    for real: ``gateway.synthesize_speech`` (breaker, costing, usage recording), the dispatcher
    and its clip cache. A request is recorded before its reply is chosen, so a call beyond the
    script still shows up in ``requests`` (and fails the scenario).
    """

    def __init__(self, replies: list[dict[str, Any]]) -> None:
        self._replies = list(replies)
        self.requests: list[RecordedSpeech] = []

    def patch(self, monkeypatch: pytest.MonkeyPatch, providers: list[TtsProvider]) -> None:
        for provider in providers:
            monkeypatch.setattr(provider, "synthesize", self._synthesize_for(provider))

    def _synthesize_for(self, provider: TtsProvider) -> Any:
        def synthesize(
            text: str, locale: str, settings: dict[str, Any], voice: str | None = None
        ) -> bytes:
            self.requests.append(RecordedSpeech(provider.PROVIDER_ID, text, locale, voice))
            if not self._replies:
                raise ScriptExhausted(f"no scripted TTS reply left for {text!r}")
            reply = self._replies.pop(0)
            if "error" in reply:
                raise _provider_error(reply["error"])
            return base64.b64decode(reply["audioBase64"])

        return synthesize


def trip_breaker(window: str, meter: str = "ai") -> None:
    """Drive the real breaker of ``meter`` past ``window`` so it is open for the next request.

    Records accepted calls until the trip happens (so the window's limit and cooldown come
    from ``shared/data/limits.json``, never from this file). No provider is involved. The
    window is named as in the ``ai`` meter (``short``); the ``tts`` meter's is ``tts_short``.
    """
    windows = ai_circuit.TTS_WINDOWS if meter == "tts" else ai_circuit.WINDOWS
    name = f"tts_{window}" if meter == "tts" else window
    limit = next(w.limit for w in windows if w.name == name)
    for _ in range(limit + 1):
        try:
            ai_circuit.record_and_check(meter=meter)
        except ai_circuit.AICircuitTripped as tripped:
            assert tripped.window == name, f"breaker tripped on {tripped.window}, not {name}"
            return
    raise AssertionError(f"the {name} window did not trip after {limit + 1} calls")
