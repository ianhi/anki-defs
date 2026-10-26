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
from anki_defs.server.app import app, register_spa
from anki_defs.services import anki_service

_registered = False


def register_routes():
    global _registered
    if _registered:
        return
    _registered = True

    common.register(app, "anki-addon")
    anki.register(app, anki_service.engine, anki_service.engine.word_cache)
    auth.register(app)
    chat.register(app, anki_service.engine)
    pdf.register(app, anki_service.engine)
    photo.register(app, anki_service.engine)
    prompts.register(app)
    session.register(app)
    settings.register(app)
    story.register(app, anki_service.engine)
    translate.register(app)
    usage.register(app)  # circuit status/reset: the breaker banner needs these
    register_spa()  # last: its catch-all must not shadow dynamic API routes
