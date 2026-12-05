"""Every paid call in a bulk PDF extract, JSON-heal retries included, carries the work plan."""

from __future__ import annotations

import threading
from typing import Any

import pytest

from anki_defs.services import ai, ai_circuit, gateway, providers
from anki_defs.services.routes import pdf


class _Anki:
    def search_word(self, word: str, deck_name: str) -> None:
        return None


def test_batched_passage_heal_retries_are_attributed_to_the_plan(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan = object()
    seen: list[Any] = []

    def fake_json(*_a: Any, **kw: Any) -> dict[str, Any]:
        seen.append(kw.get("plan"))
        # Malformed on the primary call, valid on the heal retry.
        text = "not json" if len(seen) % 2 else "[]"
        return {"text": text, "usage": None}

    monkeypatch.setattr(ai, "get_json_completion", fake_json)
    ctx = pdf._ExtractCtx(
        q=type("Q", (), {"put": lambda self, x: None})(),
        target_deck="d",
        language={},
        transliteration=False,
        tags=[],
        anki=_Anki(),  # type: ignore[arg-type]
        cancel=threading.Event(),
        plan=plan,  # type: ignore[arg-type]
    )
    glossary = "\n".join(f"w{i} - d{i}" for i in range(pdf._BATCH_LINES + 1))

    pdf._run_passage(ctx, "passage text", glossary)

    assert len(seen) == 4  # two batches, each primary + one heal
    assert all(p is plan for p in seen)


def test_job_whose_replies_all_need_a_repair_stops_at_its_declared_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ai_circuit.reset()
    provider_calls: list[str] = []

    def scripted(model: str, *_a: Any, **_k: Any) -> dict[str, Any]:
        provider_calls.append(model)
        # Malformed on each batch's own call, valid on its repair.
        return {"text": "not json" if len(provider_calls) % 2 else "[]", "usage": None}

    monkeypatch.setattr(providers.openrouter, "complete", scripted)
    monkeypatch.setattr(gateway, "get_settings", lambda: {})
    glossary = "\n".join(f"w{i} - d{i}" for i in range(pdf._BATCH_LINES * 4))
    planned = pdf.planned_calls("passage", "passage text", glossary)
    declared = ai_circuit.padded(planned)
    assert 2 * planned > declared  # the repairs alone would pass the declared count
    ctx = pdf._ExtractCtx(
        q=type("Q", (), {"put": lambda self, x: None})(),
        target_deck="d",
        language={},
        transliteration=False,
        tags=[],
        anki=_Anki(),  # type: ignore[arg-type]
        cancel=threading.Event(),
    )

    try:
        with pytest.raises(ai_circuit.PlanExhausted):
            with ai_circuit.work_plan(declared, "PDF extraction") as plan:
                ctx.plan = plan
                pdf._run_passage(ctx, "passage text", glossary)
        assert len(provider_calls) == declared
        assert ai_circuit.status()["open"] is False
    finally:
        ai_circuit.reset()
