"""Shared state under concurrent requests (the server answers each on its own thread)."""

import json
import os
import shutil
import threading

from anki_defs import config
from anki_defs.services import session, settings, shared_files, texts_store


def test_concurrent_writes_from_threads_never_break_each_others_transactions():
    text = texts_store.create_text(
        {"language": "bn", "title": "t", "titleAuto": False, "kind": "notes"}, []
    )
    errors: list[BaseException] = []

    def run(work):
        try:
            for i in range(300):
                work(i)
        except BaseException as err:  # noqa: BLE001 -- the test reports any failure
            errors.append(err)

    def marks(i: int) -> None:
        texts_store.put_mark(text["id"], f"w{i}", "lookedUp")

    def cards(i: int) -> None:
        session.add_pending(
            {
                "id": f"p{i}",
                "word": "w",
                "definition": "d",
                "nativeDefinition": "",
                "exampleSentence": "",
                "sentenceTranslation": "",
                "createdAt": i,
                "deckName": "D",
                "modelName": "M",
            }
        )

    threads = [threading.Thread(target=run, args=(w,)) for w in (marks, cards)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    saved = texts_store.get_text(text["id"])
    assert saved is not None and len(saved["marks"]) == 300


def test_settings_saved_at_once_from_threads_all_persist():
    errors: list[BaseException] = []

    def save(prefix: str) -> None:
        try:
            for i in range(40):
                settings.save_settings({f"{prefix}{i}": i})
                assert settings.get_settings().get(f"{prefix}{i}") == i
        except BaseException as err:  # noqa: BLE001 -- the test reports any failure
            errors.append(err)

    threads = [threading.Thread(target=save, args=(p,)) for p in ("a", "b")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    stored = settings.get_settings()
    assert all(stored.get(f"{p}{i}") == i for p in "ab" for i in range(40))


def test_a_prompt_edit_never_reaches_a_request_already_running(tmp_path, monkeypatch):
    prompts = tmp_path / "prompts"
    shutil.copytree(config.PROMPTS_DIR, prompts)
    (tmp_path / "languages").mkdir()
    monkeypatch.setattr(shared_files, "PROMPTS_DIR", prompts)
    monkeypatch.setattr(shared_files, "LANGUAGES_DIR", tmp_path / "languages")
    monkeypatch.setenv("ANKI_DEFS_DEV", "1")
    monkeypatch.setattr(shared_files, "_latest", shared_files._load())
    variables = prompts / "variables.json"
    data = json.loads(variables.read_text())

    def edit(rules: str, ns: int) -> None:
        variables.write_text(json.dumps({**data, "outputRules": rules}))
        os.utime(variables, ns=(ns, ns))

    def rules() -> str:
        return shared_files.current().variables["outputRules"]

    edit("old", 10**18)
    seen: list[str] = []
    with shared_files.pinned():
        assert rules() == "old"
        edit("new", 2 * 10**18)

        def later_request() -> None:
            with shared_files.pinned():
                seen.append(rules())

        worker = threading.Thread(target=later_request)
        worker.start()
        worker.join()
        assert rules() == "old"  # this request keeps its prompts
        handed_off: list[str] = []
        worker = threading.Thread(target=shared_files.bind(lambda: handed_off.append(rules())))
        worker.start()
        worker.join()
        assert handed_off == ["old"]  # and so does work it hands to another thread
    assert seen == ["new"]  # a request that starts after the edit gets it

