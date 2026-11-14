"""Known/new is decided by code: studied set, suffix rules, the language lemma cache."""

from __future__ import annotations

import json
from typing import Any

import pytest
from webtest import TestApp

from anki_defs.main import app
from anki_defs.services import ai, anki_connect, headwords, known_check, lemma_index

SUFFIXES = ["গুলো", "ে", "ের", "র", "টি"]  # inflection: -gulo, -e, -er, -r, -ti
DERIVED = ["তা"]  # derivation: -ta (সতর্ক <-> সতর্কতা)


def _matcher(*studied: str) -> known_check.Matcher:
    return known_check.Matcher(studied, SUFFIXES, DERIVED)


def test_suffix_match_works_in_both_directions_with_a_two_grapheme_stem() -> None:
    m = _matcher("বাদাম", "সতর্কতা", "আতা")

    assert m.match("বাদামগুলো") == ("suffix", "বাদাম")  # token = studied + suffix
    assert m.match("সতর্ক") == ("stem", "সতর্কতা")  # studied = token + suffix
    assert m.match("আ") is None  # near miss: stem "আ" is one grapheme, not two
    assert m.match("বাদামপত্র") is None  # not a listed suffix


def test_stem_direction_is_derived_only_and_never_cuts_a_conjunct_or_a_phrase() -> None:
    m = _matcher("অক্ষর", "মিষ্টি", "অনুবাদ করা", "চিন্তা")

    assert m.match("অক্ষ") is None  # র is inflectional: forward only, no stem from অক্ষর
    assert m.match("মিষ্") is None  # টি is forward only, and would leave a virama
    assert m.match("চিন্") is None  # derived তা, but the stem would end in a virama
    assert m.match("অনুবাদ ক") is None  # multi-word entries never produce stems
    assert m.match("অক্ষরগুলো") == ("suffix", "অক্ষর")  # forward still works
    assert m.match("মিষ্টিটি") == ("suffix", "মিষ্টি")


def test_definition_field_words_are_not_known() -> None:
    notes = [
        {"fields": {"Word": {"value": "ঝাঁক"}, "bangla-def": {"value": "ভিড় জনতা"}}},
        {"fields": {"Word": {"value": "জনতা"}, "bangla-def": {"value": "ভিড় মানুষ"}}},
    ]

    forms = headwords.sentence_forms(notes)  # ভিড় is in 2 notes, but only as a definition

    assert "ভিড়" not in forms


def test_comparison_is_nfc_so_both_spellings_of_a_nukta_letter_match() -> None:
    precomposed, decomposed = "বাড়", "বাড়"  # ড় as U+09DC, or ড + nukta

    assert _matcher(precomposed).match(decomposed) is not None
    assert _matcher(decomposed).match(precomposed + "গুলো") is not None
    first, second = headwords.tokenize(precomposed + " " + decomposed)
    assert first == second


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


def test_names_and_ignored_words_are_neither_known_nor_new_nor_sent_to_the_ai() -> None:
    m = _matcher("বাদাম")
    cached = {"বাজার": "বাজার"}

    result = known_check.classify(
        ["বাদাম", "ফটিকদা", "বাজার", "অজানা"],
        m,
        cached.get,
        lambda s: s == "ফটিকদা",  # never lemmatized, yet not pending
    )

    assert result.names == ["ফটিকদা"]
    assert result.pending == ["অজানা"]
    assert set(result.known) == {"বাদাম"}
    assert set(result.unknown) == {"বাজার"}


def test_lemmatize_reply_keeps_names_that_were_asked_about() -> None:
    reply = json.loads(
        '{"lemmas": {"ফটিকদা": "ফটিকদা", "বাজারে": "বাজার"},'
        ' "names": ["ফটিকদা", "ঢাকা", 7]}'
    )

    assert ai.parse_names(reply, ["ফটিকদা", "বাজারে"]) == {"ফটিকদা"}
    assert ai.parse_names({"lemmas": {}}, ["ফটিকদা"]) == set()
