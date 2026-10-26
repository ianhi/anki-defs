
"""Tests for session service."""

from __future__ import annotations

import time

import pytest

from anki_defs.services import gateway
from anki_defs.services.providers import openrouter
from anki_defs.services.session import (
    add_card,
    add_pending,
    add_word_to_db_cache,
    clear_all,
    clear_usage,
    get_state,
    get_usage_totals,
    load_word_cache,
    promote_pending,
    record_usage,
    remove_card,
    remove_pending,
    replace_deck_cache,
    search_history,
)


def _make_card(**overrides):
    base = {
        "id": "card-1",
        "word": "বাজার",
        "definition": "market",
        "nativeDefinition": "হাট",
        "exampleSentence": "সে **বাজারে** গেল।",
        "sentenceTranslation": "He went to the market.",
        "createdAt": 1000,
        "noteId": 42,
        "deckName": "Bangla",
        "modelName": "Bangla (and reversed)",
    }
    base.update(overrides)
    return base


def _make_pending(**overrides):
    base = {
        "id": "pending-1",
        "word": "কাঁদা",
        "definition": "to cry",
        "nativeDefinition": "চোখ থেকে জল পড়া",
        "exampleSentence": "মেয়েটা **কাঁদছে**।",
        "sentenceTranslation": "The girl is crying.",
        "createdAt": 2000,
        "deckName": "Bangla",
        "modelName": "Bangla (and reversed)",
    }
    base.update(overrides)
    return base


def test_empty_state():
    state = get_state()
    assert state["cards"] == []
    assert state["pendingQueue"] == []


def test_remove_card():
    add_card(_make_card())
    assert remove_card("card-1") is True
    assert remove_card("card-1") is False
    assert get_state()["cards"] == []


def test_remove_pending():
    add_pending(_make_pending())
    assert remove_pending("pending-1") is True
    assert remove_pending("pending-1") is False


def test_promote_pending():
    add_pending(_make_pending())
    card = promote_pending("pending-1", note_id=99)
    assert card is not None
    assert card["noteId"] == 99
    assert card["word"] == "কাঁদা"
    state = get_state()
    assert len(state["cards"]) == 1
    assert len(state["pendingQueue"]) == 0


def test_promote_missing_pending():
    result = promote_pending("nonexistent", note_id=99)
    assert result is None


def test_clear_all():
    add_card(_make_card())
    add_pending(_make_pending())
    clear_all()
    state = get_state()
    assert state["cards"] == []
    assert state["pendingQueue"] == []


def test_usage_tracking():
    record_usage(
        {
            "inputTokens": 100,
            "outputTokens": 50,
            "provider": "openrouter",
            "model": "google/gemini-2.5-flash",
        },
        0.001,
    )
    # TTS spend counts toward the header total too (it has no tokens).
    record_usage(
        {"inputTokens": 0, "outputTokens": 0, "provider": "openrouter", "model": "tts-m"},
        0.0002,
        meter="tts",
    )
    totals = get_usage_totals()["lifetime"]
    assert totals["totalInputTokens"] == 100
    assert totals["totalOutputTokens"] == 50
    assert totals["requestCount"] == 2
    assert totals["totalCost"] == pytest.approx(0.0012)


def test_cached_input_tokens_reach_the_totals():
    """OpenRouter's cached-token count survives parsing, costing and the usage log."""
    raw = {
        "choices": [{"message": {"content": "{}"}}],
        "usage": {
            "prompt_tokens": 1500,
            "completion_tokens": 40,
            "prompt_tokens_details": {"cached_tokens": 1200},
            "cost": 0.0003,
        },
    }
    parsed = openrouter.parse_response(raw, "google/gemini-3.8-flash")
    usage, cost, _ = gateway.normalize_usage(parsed["usage"])
    record_usage(usage, cost)
    totals = get_usage_totals()["lifetime"]
    assert totals["totalInputTokens"] == 1500
    assert totals["totalCachedInputTokens"] == 1200


def test_clear_usage():
    record_usage(
        {"inputTokens": 100, "outputTokens": 50, "provider": "openrouter", "model": "test"}, 0.0
    )
    clear_usage()
    totals = get_usage_totals()
    assert totals["lifetime"]["requestCount"] == 0
    assert totals["today"]["requestCount"] == 0


def test_today_excludes_yesterday_but_lifetime_keeps_it(monkeypatch: pytest.MonkeyPatch):
    clear_usage()
    usage = {"inputTokens": 10, "outputTokens": 5, "provider": "openrouter", "model": "m"}
    yesterday = time.time() - 36 * 3600  # always before local midnight today
    with monkeypatch.context() as m:
        m.setattr(time, "time", lambda: yesterday)
        record_usage(usage, 2.0)
    record_usage(usage, 0.5)
    record_usage(usage, None, meter="tts")  # unpriced, today
    totals = get_usage_totals()
    assert totals["today"]["totalCost"] == pytest.approx(0.5)
    assert totals["today"]["requestCount"] == 2
    assert totals["today"]["unpricedCount"] == 1
    assert totals["lifetime"]["totalCost"] == pytest.approx(2.5)
    assert totals["lifetime"]["requestCount"] == 3


def test_history_search():
    add_card(_make_card(id="c1", word="বাজার", createdAt=1))
    add_card(_make_card(id="c2", word="মাছ", definition="fish", createdAt=2))

    result = search_history()
    assert result["total"] == 2

    result = search_history(query="fish")
    assert result["total"] == 1
    assert result["items"][0]["word"] == "মাছ"


def test_history_pagination():
    for i in range(5):
        add_card(_make_card(id=f"c{i}", word=f"word{i}", createdAt=i))
    result = search_history(limit=2, offset=0)
    assert len(result["items"]) == 2
    assert result["total"] == 5


def test_word_cache():
    add_word_to_db_cache("বাজার", "Bangla")
    add_word_to_db_cache("মাছ", "Bangla")
    cache = load_word_cache()
    assert "বাজার" in cache["Bangla"]
    assert "মাছ" in cache["Bangla"]


def test_replace_deck_cache():
    add_word_to_db_cache("old", "Bangla")
    replace_deck_cache("Bangla", {"new1", "new2"})
    cache = load_word_cache()
    assert "old" not in cache.get("Bangla", set())
    assert "new1" in cache["Bangla"]
    assert "new2" in cache["Bangla"]


def test_stories_table_migrates_old_rows_to_level_a2():
    import json
    import sqlite3

    from anki_defs.services import session

    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute(
        """CREATE TABLE stories (id TEXT PRIMARY KEY, deck TEXT NOT NULL, title TEXT NOT NULL,
        titleTranslation TEXT NOT NULL DEFAULT '', paragraphs TEXT NOT NULL,
        newWords TEXT NOT NULL, lengthWords INTEGER NOT NULL, targetKnownPct INTEGER NOT NULL,
        topic TEXT NOT NULL DEFAULT '', createdAt INTEGER NOT NULL)"""
    )
    db.execute(
        "INSERT INTO stories VALUES ('old', 'Bangla', 't', '', ?, '[]', 150, 90, '', 1)",
        (json.dumps(["p"]),),
    )

    session._init_tables(db)
    session._init_tables(db)  # idempotent

    row = db.execute("SELECT * FROM stories WHERE id = 'old'").fetchone()
    assert session._story_from_row(row)["level"] == "A2"
    assert "targetWords" not in session._story_from_row(row)
