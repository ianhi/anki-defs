"""Known/new with I/O: the language lemma cache and the comprehensibility route.

The pure rules (matching, classify, new_words) are conformance fixtures:
``shared/conformance/known_check/``.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from webtest import TestApp

from anki_defs.main import app
from anki_defs.services import ai, anki_connect, lemma_index


def test_lemma_is_paid_for_once_then_read_from_the_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []

    def fake_batch(forms, language, cancel=None, plan=None):  # noqa: ANN001, ANN202
        calls.append(len(forms))
        return {f["surface"]: f["surface"] + "_l" for f in forms}, set(), {"inputTokens": 1}

    monkeypatch.setattr(ai, "lemmatize_batch", fake_batch)
    forms = [{"surface": "বাজারে", "sentence": ""}, {"surface": "যাচ্ছি", "sentence": ""}]

    first, usage = lemma_index.lemmatize(forms, None)
    # A fresh process: the in-memory cache is gone, the SQLite table is not.
    lemma_index._index.clear()
    lemma_index._loaded = False
    second, second_usage = lemma_index.lemmatize(forms, None)

    assert calls == [2]  # one AI call in total
    assert first == second == {"বাজারে": "বাজারে_l", "যাচ্ছি": "যাচ্ছি_l"}
    assert usage is not None and second_usage is None


def test_a_long_passage_is_lemmatized_in_chunks_under_one_plan(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 199 new words once failed with "too many forms (got 199, max 150)".
    calls: list[tuple[int, object]] = []

    def fake_batch(forms, language, cancel=None, plan=None):  # noqa: ANN001, ANN202
        calls.append((len(forms), plan))
        return {f["surface"]: f["surface"] + "_l" for f in forms}, set(), {"inputTokens": 1}

    monkeypatch.setattr(ai, "lemmatize_batch", fake_batch)
    forms = [{"surface": f"w{i}", "sentence": ""} for i in range(199)]

    lemmas, usage = lemma_index.lemmatize(forms, None)

    assert sorted(n for n, _ in calls) == [49, 150]
    assert all(plan is not None for _, plan in calls)  # admitted as one declared plan
    assert len(lemmas) == 199 and usage is not None and usage["inputTokens"] == 2


def test_more_new_words_than_one_check_allows_is_refused_before_any_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def forbidden(*args, **kwargs):  # noqa: ANN002, ANN003, ANN202
        raise AssertionError("no AI call for an over-limit passage")

    monkeypatch.setattr(ai, "lemmatize_batch", forbidden)
    forms = [{"surface": f"w{i}", "sentence": ""} for i in range(751)]

    with pytest.raises(lemma_index.PassageTooLarge, match="751 words"):
        lemma_index.lemmatize(forms, None)


def test_a_form_the_ai_drops_falls_back_to_its_surface(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        ai,
        "get_json_completion",
        lambda system, user, **_kw: {"text": '{"lemmas": {"বাজারে": "বাজার"}}', "usage": None},
    )
    forms = [{"surface": "বাজারে", "sentence": ""}, {"surface": "যাচ্ছি", "sentence": ""}]

    lemmas, _ = lemma_index.lemmatize(forms, None)

    assert lemmas == {"বাজারে": "বাজার", "যাচ্ছি": "যাচ্ছি"}


class TestComprehensibilityRoute:
    @pytest.fixture
    def client(self, monkeypatch: pytest.MonkeyPatch) -> TestApp:
        cache = anki_connect.engine.word_cache
        monkeypatch.setattr(cache, "refresh_for", lambda *a, **k: None)
        # The deck holds চা and ভিড় but only চা (+ বাজার) was ever studied.
        monkeypatch.setattr(cache, "cached_words", lambda deck: {"বাজার", "চা", "ভিড়"})
        monkeypatch.setattr(
            cache, "studied_words", lambda deck, force=False: frozenset({"বাজার", "চা"})
        )
        return TestApp(app, extra_environ={"REMOTE_ADDR": "127.0.0.1"})

    def test_a_deck_word_that_was_never_studied_is_new_and_costs_no_ai_call(
        self, client: TestApp, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def boom(*_a: Any, **_k: Any) -> None:
            raise AssertionError("an AI call was attempted")

        monkeypatch.setattr(ai, "get_json_completion", boom)
        body: Any = {
            "forms": [{"surface": "বাজার"}, {"surface": "ভিড়"}],
            "deck": "Bangla",
            "glosses": [{"word": "ভিড়", "gloss": "crowd"}],
        }

        done = [
            json.loads(line[6:])
            for line in client.post_json("/api/anki/comprehensibility", body).text.splitlines()
            if line.startswith("data: ")
        ][-1]["data"]

        assert done["unknownSurfaces"] == ["ভিড়"]
        assert done["newWords"] == [{"word": "ভিড়", "gloss": "crowd"}]
        assert done["knownCount"] == 1


def test_lemmatize_reply_keeps_names_that_were_asked_about() -> None:
    reply = json.loads('{"lemmas": {"ফটিকদা": "ফটিকদা", "বাজারে": "বাজার"}, "names": ["ফটিকদা", "ঢাকা", 7]}')

    assert ai.parse_names(reply, ["ফটিকদা", "বাজারে"]) == {"ফটিকদা"}
    assert ai.parse_names({"lemmas": {}}, ["ফটিকদা"]) == set()
