"""The add-on's Bottle app: the shared ``web_app.build_app`` over the add-on's Anki engine."""

from pathlib import Path

from anki_defs._services.web_app import build_app
from anki_defs.services import anki_service

WEB_DIR = Path(__file__).resolve().parent.parent / "web"


def create_app(extra_routes=None):
    """A fresh app (``extra_routes``: the dev hot-reload endpoints, added before the SPA)."""
    engine = anki_service.engine
    return build_app(engine, engine.word_cache, "anki-addon", WEB_DIR, extra_routes)
