"""Session routes — CRUD for cards, pending, usage, history.

A storage failure is the shared plugin's to report (``common.py``: a logged 500)."""

from __future__ import annotations

from typing import Any

from bottle import request

from .. import session as session_service
from ..http_errors import ClientError


def _card_body() -> dict[str, Any]:
    card = request.json or {}
    if not card.get("id") or not card.get("word"):
        raise ClientError(400, "id and word are required")
    return card


def register(app: Any) -> None:
    @app.get("/api/session")
    def get_session() -> dict:
        return session_service.get_state()

    @app.post("/api/session/cards")
    def add_card() -> dict:
        session_service.add_card(_card_body())
        return {"success": True}

    @app.delete("/api/session/cards/<card_id>")
    def remove_card(card_id: str) -> dict:
        return {"success": session_service.remove_card(card_id)}

    @app.post("/api/session/pending")
    def add_pending() -> dict:
        session_service.add_pending(_card_body())
        return {"success": True}

    @app.delete("/api/session/pending/<card_id>")
    def remove_pending(card_id: str) -> dict:
        return {"success": session_service.remove_pending(card_id)}

    @app.post("/api/session/pending/<pending_id>/promote")
    def promote_pending(pending_id: str) -> dict:
        note_id = (request.json or {}).get("noteId")
        if not note_id:
            raise ClientError(400, "noteId is required")
        card = session_service.promote_pending(pending_id, note_id)
        if card is None:
            raise ClientError(404, "Pending card not found")
        return {"success": True, "card": card}

    @app.post("/api/session/clear")
    def clear_session() -> dict:
        session_service.clear_all()
        return {"success": True}

    @app.get("/api/session/usage")
    def get_usage() -> dict:
        return session_service.get_usage_totals()

    @app.post("/api/session/usage/reset")
    def reset_usage() -> dict:
        session_service.clear_usage()
        return {"success": True}

    @app.get("/api/session/history")
    def search_history() -> dict:
        q = request.query.get("q")  # type: ignore[attr-defined]
        try:
            limit = min(max(int(request.query.get("limit", "50")), 1), 200)  # type: ignore[attr-defined]
            offset = max(int(request.query.get("offset", "0")), 0)  # type: ignore[attr-defined]
        except ValueError:
            limit = 50
            offset = 0
        return session_service.search_history(q, limit, offset)
