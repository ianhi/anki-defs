"""Tests for card extraction service."""

from __future__ import annotations

import pytest

from anki_defs.services.card_extraction import (
    apply_spelling_correction,
    build_card_previews,
    validate_card_responses,
)


class TestValidateCardResponses:
    def test_array(self):
        cards = validate_card_responses(
            [
                {"word": "বাজার", "definition": "market"},
                {"word": "মাছ", "definition": "fish"},
            ]
        )
        assert len(cards) == 2

    @pytest.mark.parametrize(
        "card", [{"definition": "market"}, {"word": "  ", "definition": "market"}]
    )
    def test_missing_or_blank_word_raises(self, card):
        with pytest.raises(ValueError, match="missing"):
            validate_card_responses(card)

    def test_non_object_raises(self):
        with pytest.raises(ValueError, match="expected object"):
            validate_card_responses("not an object")

    @pytest.mark.parametrize(
        ("short", "kept"),
        [
            ("তার মনে এক গোপন **স্মৃতি** জেগে উঠল।", True),
            ("তার মনে এক গোপন স্মৃতি জেগে উঠল।", False),  # lost the bold word
            ("কিন্তু সেটি দেখে তার মনে ছেলেবেলার এক গোপন **স্মৃতি** জেগে উঠল।", False),  # not shorter
        ],
    )
    def test_shortened_sentence_needs_bold_word_and_fewer_words(self, short, kept):
        (card,) = validate_card_responses(
            {
                "word": "স্মৃতি",
                "exampleSentence": "কিন্তু সেটি দেখে তার মনে ছেলেবেলার এক গোপন **স্মৃতি** জেগে উঠল।",
                "shortenedSentence": short,
                "shortenedTranslation": "A secret memory awoke in his mind.",
            }
        )
        assert ("shortenedSentence" in card) is kept

    def test_missing_fields_default_to_empty(self):
        cards = validate_card_responses({"word": "test"})
        assert cards[0]["definition"] == ""
        assert cards[0]["nativeDefinition"] == ""
        assert cards[0]["exampleSentence"] == ""

    def test_spelling_correction_preserved(self):
        cards = validate_card_responses(
            {
                "word": "কাঁদা",
                "spellingCorrection": "কাদা → কাঁদা",
            }
        )
        assert cards[0]["spellingCorrection"] == "কাদা → কাঁদা"


@pytest.mark.parametrize(
    ("sentence", "correction", "expected"),
    [
        ("সে কাদছে।", "কাদছে → কাঁদছে", "সে কাঁদছে।"),
        ("সে **কাদছে**।", "কাদছে → কাঁদছে", "সে **কাঁদছে**।"),
        ("word **word** more word", "word → fixed", "fixed **fixed** more fixed"),
        ("hello", "no arrow here", "hello"),
        ("hello", "", "hello"),
    ],
    ids=["bare", "bold", "bare-and-bold", "no-arrow", "empty"],
)
def test_apply_spelling_correction(sentence: str, correction: str, expected: str) -> None:
    assert apply_spelling_correction(sentence, correction) == expected


class TestBuildCardPreviews:
    def test_new_word(self):
        cards = [
            {
                "word": "বাজার",
                "definition": "market",
                "nativeDefinition": "",
                "exampleSentence": "test",
                "sentenceTranslation": "test",
            }
        ]
        previews = build_card_previews(cards, "Bangla", {})
        assert len(previews) == 1
        assert previews[0]["alreadyExists"] is False

    def test_existing_word(self):
        cards = [
            {
                "word": "বাজার",
                "definition": "market",
                "nativeDefinition": "",
                "exampleSentence": "test",
                "sentenceTranslation": "test",
            }
        ]
        anki_results = {"বাজার": {"noteId": 42, "fields": {}, "tags": [], "modelName": ""}}
        previews = build_card_previews(cards, "Bangla", anki_results)
        assert previews[0]["alreadyExists"] is True

    def test_spelling_correction_applied(self):
        cards = [
            {
                "word": "কাঁদা",
                "definition": "to cry",
                "nativeDefinition": "",
                "exampleSentence": "সে **কাদছে**।",
                "sentenceTranslation": "She is crying.",
                "spellingCorrection": "কাদছে → কাঁদছে",
            }
        ]
        previews = build_card_previews(cards, "Bangla", {})
        assert "কাঁদছে" in previews[0]["exampleSentence"]
