"""TTS synthesis must run off Anki's main thread; collection writes must run on it."""

import types

import pytest
from anki_defs._services import language_resolver, note_type_sync, tts, tts_providers
from anki_defs.server import bridge
from anki_defs.services import anki_service, settings_service


@pytest.fixture
def events(monkeypatch):
    log: list[tuple[str, bool]] = []  # (what happened, on_main?)
    depth = [0]

    def fake_on_main(fn, *args, **kwargs):
        depth[0] += 1
        try:
            return fn(*args, **kwargs)
        finally:
            depth[0] -= 1

    def note(name):
        log.append((name, depth[0] > 0))

    monkeypatch.setattr(bridge, "on_main", fake_on_main)
    monkeypatch.setattr(settings_service, "get_settings", lambda: {"ttsEnabled": True})
    monkeypatch.setattr(language_resolver, "get_language_for_deck", lambda deck: {"code": "es"})
    monkeypatch.setattr(tts, "resolve_locale", lambda settings, code: "es-US")
    monkeypatch.setattr(tts, "is_enabled", lambda settings=None: True)
    monkeypatch.setattr(tts, "select_provider_id", lambda settings, code: "fake")
    monkeypatch.setattr(tts_providers, "get_provider", lambda pid: object())
    monkeypatch.setattr(tts, "note_voice", lambda settings, code, text: "voice")

    def fake_synth(provider, pid, text, locale, settings, voice):
        note("synthesize")
        return "a.mp3", b"bytes"

    monkeypatch.setattr(tts, "synthesize_cached", fake_synth)

    media = types.SimpleNamespace(write_data=lambda name, data: note("write_media"))
    models = types.SimpleNamespace(all_names_and_ids=lambda: (note("model_names"), [])[1])
    col = types.SimpleNamespace(media=media, models=models)
    monkeypatch.setattr(anki_service, "_col", lambda: col)

    def fake_ensure(store, *args, **kwargs):
        store.model_names()  # the engine reaches the collection only through the transport
        return {"vocab": "model"}

    monkeypatch.setattr(note_type_sync, "ensure_language_models", fake_ensure)
    monkeypatch.setattr(
        anki_service._Transport,
        "add_note",
        bridge.main_thread(lambda *a, **k: (note("add_note"), 42)[1]),
    )
    return log


def test_tts_runs_off_main_and_collection_work_on_main(events):
    note_id, model = anki_service.engine.create_card(
        "Deck", "vocab", "hola", "def", "", "ejemplo", "tr"
    )

    assert (note_id, model) == (42, "model")
    on_main = {name for name, main in events if main}
    off_main = {name for name, main in events if not main}
    assert off_main == {"synthesize"}
    assert {"model_names", "write_media", "add_note"} <= on_main
    assert "synthesize" not in on_main
