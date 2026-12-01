"""Gateway behavior. Every provider is mocked: no network, no keys, no spend."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import pytest

from anki_defs.services import (
    ai,
    ai_circuit,
    gateway,
    models,
    providers,
    session,
    tts,
    tts_providers,
)
from anki_defs.services._utils import UsageAccumulator
from anki_defs.services.ai_circuit import AICircuitTripped
from anki_defs.services.tts_providers import TtsProvider, kurdishtts


@pytest.fixture(autouse=True)
def _fresh_breaker():
    ai_circuit.reset()
    yield
    ai_circuit.reset()


class FakeProviders:
    """Stands in for the OpenRouter transport; records calls and kwargs."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.kwargs: list[dict[str, Any]] = []
        self.usage: dict[str, Any] | None = {
            "inputTokens": 1000,
            "outputTokens": 500,
            "provider": "openrouter",
            "model": "google/gemini-2.5-flash-lite",
        }
        self.texts: list[str] = []

    def complete(self, model: str, system: str, user: str, **kw: Any) -> dict[str, Any]:
        self.calls.append(model)
        self.kwargs.append({"system": system, "user": user, **kw})
        text = self.texts.pop(0) if self.texts else "{}"
        return {"text": text, "usage": dict(self.usage) if self.usage else None}


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeProviders:
    f = FakeProviders()
    monkeypatch.setattr(providers.openrouter, "complete", f.complete)
    monkeypatch.setattr(gateway, "get_settings", lambda: {})
    return f


def _rows() -> list[Any]:
    return session._get_db().execute("SELECT * FROM usage_log ORDER BY id").fetchall()


def test_breaker_consulted_before_provider(
    fake: FakeProviders, monkeypatch: pytest.MonkeyPatch
) -> None:
    order: list[str] = []
    monkeypatch.setattr(ai_circuit, "record_and_check", lambda *a, **k: order.append("breaker"))
    monkeypatch.setattr(
        providers.openrouter,
        "complete",
        lambda *a, **k: order.append("provider") or {"text": "", "usage": None},
    )
    ai.get_json_completion("s", "u")
    assert order == ["breaker", "provider"]


def test_tripped_breaker_never_reaches_provider(
    fake: FakeProviders, monkeypatch: pytest.MonkeyPatch
) -> None:
    def trip(*_a: Any, **_k: Any) -> None:
        raise AICircuitTripped("short", 26, 25, 10, 60)

    monkeypatch.setattr(ai_circuit, "record_and_check", trip)
    with pytest.raises(AICircuitTripped):
        ai.get_json_completion("s", "u")
    assert fake.calls == []
    assert _rows() == []


def test_cancelled_spec_makes_no_call_and_skips_breaker(
    fake: FakeProviders, monkeypatch: pytest.MonkeyPatch
) -> None:
    breaker_calls: list[str] = []
    monkeypatch.setattr(ai_circuit, "record_and_check", lambda *a, **k: breaker_calls.append("x"))
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(gateway.AICancelled):
        ai.get_json_completion("s", "u", cancel=cancel)
    with pytest.raises(gateway.AICancelled):
        ai.get_vision_extraction("aGk=", "image/png", cancel=cancel)
    assert fake.calls == []
    assert breaker_calls == []
    assert _rows() == []


def test_primary_plus_heal_records_each_call_once_and_sums(fake: FakeProviders) -> None:
    from anki_defs.services._utils import parse_json_with_healing

    # First call returns malformed JSON; the heal call returns valid JSON.
    fake.texts = ["{not json", '{"ok": true}']
    fake.usage = {
        "inputTokens": 100,
        "outputTokens": 10,
        "provider": "openrouter",
        "model": "google/gemini-2.5-flash-lite",
    }
    acc = UsageAccumulator()
    first = ai.get_json_completion("s", "u")
    acc.add(first["usage"])
    parsed = parse_json_with_healing(first["text"], acc.add)
    assert parsed == {"ok": True}
    assert len(fake.calls) == 2
    rows = _rows()
    assert len(rows) == 2  # exactly one row per provider call
    total = acc.total()
    assert total is not None
    assert total["inputTokens"] == 200
    assert total["outputTokens"] == 20
    assert total["priced"] is True
    assert total["cost"] == pytest.approx(sum(r["cost"] for r in rows))


def test_heal_is_capped_at_one_retry(fake: FakeProviders) -> None:
    from anki_defs.services._utils import parse_json_with_healing

    fake.texts = ["{still broken", "{also broken"]
    with pytest.raises(ValueError):  # JSONDecodeError
        parse_json_with_healing("{not json")
    assert len(fake.calls) == 1  # one heal call, never a second attempt


def test_unknown_model_is_unpriced_not_zero(fake: FakeProviders) -> None:
    fake.usage = {
        "inputTokens": 5,
        "outputTokens": 5,
        "provider": "openrouter",
        "model": "mystery/model-x",
    }
    res = gateway.call(gateway.CallSpec("json", "s", "u", "test"))
    assert res.priced is False
    assert res.cost is None
    assert res.usage["priced"] is False
    (row,) = _rows()
    assert row["priced"] == 0
    assert session.get_usage_totals()["lifetime"]["unpricedCount"] == 1


def test_provider_reported_cost_is_authoritative(
    fake: FakeProviders,
) -> None:
    fake.usage = {
        "inputTokens": 5,
        "outputTokens": 5,
        "provider": "openrouter",
        "model": "mystery/model-x",
        "cost": 0.0123,
    }
    res = gateway.call(gateway.CallSpec("json", "s", "u", "test"))
    assert res.priced is True
    assert res.cost == pytest.approx(0.0123)
    (row,) = _rows()
    assert row["cost"] == pytest.approx(0.0123)
    assert row["priced"] == 1


def test_known_model_costed_from_table(fake: FakeProviders) -> None:
    res = gateway.call(gateway.CallSpec("json", "s", "u", "test"))
    assert res.priced is True
    assert res.cost is not None and res.cost > 0


def test_accumulator_adds_never_overwrites() -> None:
    acc = UsageAccumulator()
    assert acc.total() is None
    acc.add(
        {
            "inputTokens": 1,
            "outputTokens": 2,
            "provider": "p",
            "model": "m",
            "cost": 0.5,
            "priced": True,
        }
    )
    acc.add(
        {
            "inputTokens": 10,
            "outputTokens": 20,
            "provider": "p",
            "model": "m",
            "cost": None,
            "priced": False,
        }
    )
    t = acc.total()
    assert t is not None
    assert (t["inputTokens"], t["outputTokens"]) == (11, 22)
    assert t["priced"] is False and t["cost"] is None


class _FakeTts:
    PROVIDER_ID = "fake"
    AVAILABLE = True

    def supports_language(self, _code: str) -> bool:
        return True

    def __init__(self) -> None:
        self.calls = 0

    def synthesize(self, *_a: Any, **_k: Any) -> bytes:
        self.calls += 1
        return b"audio"

    def usage_for(self, text: str, settings: dict[str, Any], voice: str | None) -> dict[str, Any]:
        return TtsProvider.usage_for(self, text, settings, voice)  # type: ignore[arg-type]


def test_tts_is_metered_and_recorded() -> None:
    fake = _FakeTts()
    audio = gateway.synthesize_speech(fake, "hola", "es-US", {}, "voice-1")  # type: ignore[arg-type]
    assert audio == b"audio"
    (row,) = _rows()
    assert row["meter"] == "tts" and row["provider"] == "fake" and row["priced"] == 0
    # Counted by the TTS breaker window, not the AI one.
    assert ai_circuit._breakers["tts"].calls
    assert not ai_circuit._breakers["ai"].calls
    assert session.get_usage_totals()["lifetime"]["requestCount"] == 1  # header total includes TTS


def test_tts_tripped_breaker_blocks_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeTts()

    def trip(*_a: Any, **_k: Any) -> None:
        raise AICircuitTripped("tts_short", 61, 60, 10, 60)

    monkeypatch.setattr(ai_circuit, "record_and_check", trip)
    with pytest.raises(AICircuitTripped):
        gateway.synthesize_speech(fake, "x", "es-US", {})  # type: ignore[arg-type]
    assert fake.calls == 0


def test_tts_dispatcher_goes_through_gateway(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(tts, "CONFIG_DIR", tmp_path)
    fake = _FakeTts()
    fake.OUTPUT_EXT = "mp3"  # type: ignore[attr-defined]
    monkeypatch.setattr(tts, "_resolve_provider_id", lambda _pid: fake)
    monkeypatch.setattr(tts_providers, "PROVIDERS_BY_ID", {"fake": fake})
    settings = {"languages": [{"code": "es", "tts": {"provider": "fake", "voices": []}}]}
    _name, out = tts.synthesize_cached(fake, "fake", "hola", "es-US", settings, None)  # type: ignore[arg-type]
    assert out == b"audio"
    assert _rows()[0]["meter"] == "tts"


def test_kurdishtts_availability_makes_no_http_request(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_a: Any, **_k: Any) -> None:
        raise AssertionError("check_available must not touch the network")

    p = kurdishtts.KurdishTtsProvider()
    monkeypatch.setattr(p, "_get_client", boom)
    assert p.check_available({"kurdishttsApiKey": "k"}) == {"available": True}
    assert p.check_available({})["available"] is False


def test_lemma_fanout_stops_when_cancelled(fake: FakeProviders) -> None:
    from anki_defs.services import lemma_index

    lemma_index._index.clear()
    cancel = threading.Event()
    cancel.set()
    surfaces = {f"w{i}" for i in range(400)}  # 3 chunks of up to 150
    with pytest.raises(gateway.AICancelled):
        lemma_index.lemmatize_new_surfaces("CancelDeck", surfaces, None, cancel=cancel)
    assert fake.calls == []
    assert _rows() == []


def test_large_index_build_waits_for_confirmation_then_runs_in_a_plan(
    fake: FakeProviders, monkeypatch: pytest.MonkeyPatch
) -> None:
    from anki_defs.services import lemma_index

    lemma_index._index.clear()
    monkeypatch.setattr(lemma_index, "add_lemmas_to_db_cache", lambda *a, **k: None)
    fake.texts = ['{"lemmas": {}}'] * 20
    surfaces = {f"w{i}" for i in range(7 * 150)}  # 7 calls: above the confirm threshold

    assert lemma_index.lemmatize_new_surfaces("BigDeck", surfaces, None) == {}
    assert fake.calls == []  # estimated, not spent
    assert lemma_index.pending_calls("BigDeck") == 7

    lemma_index.lemmatize_new_surfaces("BigDeck", surfaces, None, confirmed=True)
    assert len(fake.calls) == 7
    assert lemma_index.pending_calls("BigDeck") == 0
    assert ai_circuit.status()["plan"]["used"] == 7  # type: ignore[index]


def test_gateway_seeds_breaker_from_usage_log_and_manual_reset_is_not_undone(
    fake: FakeProviders,
) -> None:
    for _ in range(ai_circuit.WINDOWS[-1].limit):
        session.record_usage({"provider": "openrouter", "model": "m"}, 0.001)
    ai_circuit.reset()  # a new process: breaker memory empty, usage_log still full
    with pytest.raises(AICircuitTripped):
        ai.get_json_completion("s", "u")
    assert fake.calls == []
    # Manual reset persists a marker, so pre-reset usage is not reseeded after a restart.
    session.mark_breaker_reset()
    ai_circuit.reset()
    ai.get_json_completion("s", "u")
    assert len(fake.calls) == 1


def test_model_override_must_be_a_registry_model(fake: FakeProviders) -> None:
    # A request may pick a model, but never one outside the registry (unknown price).
    ai.get_json_completion("s", "u", model="google/gemini-2.5-flash")
    assert fake.calls == ["google/gemini-2.5-flash"]
    with pytest.raises(models.ModelCapabilityError):
        ai.get_json_completion("s", "u", model="someone/expensive-model")
    assert fake.calls == ["google/gemini-2.5-flash"]
    assert len(_rows()) == 1
