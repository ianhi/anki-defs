"""Route registration — wires shared routes to the addon's Anki backend."""

from anki_defs._services.routes import (
    anki,
    auth,
    chat,
    common,
    pdf,
    photo,
    prompts,
    session,
    settings,
    story,
    translate,
    usage,
)
from anki_defs._services.word_cache import WordCache
from anki_defs.server.app import app, register_spa
from anki_defs.services import anki_service

_registered = False


def register_routes():
    global _registered
    if _registered:
        return
    _registered = True

    common.register(app, "anki-addon")
    anki.register(app, anki_service, WordCache(anki_service.fetch_deck_notes))
    auth.register(app)
    chat.register(app, anki_service)
    pdf.register(app, anki_service)
    photo.register(app, anki_service)
    prompts.register(app)
    session.register(app)
    settings.register(app)
    story.register(app, anki_service)
    translate.register(app)
    usage.register(app)  # circuit status/reset: the breaker banner needs these
    register_spa()  # last: its catch-all must not shadow dynamic API routes
