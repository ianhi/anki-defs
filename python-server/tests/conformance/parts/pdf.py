"""PDF extract fixtures: the call estimate the confirmation gate compares."""

from __future__ import annotations

from anki_defs.services.routes import pdf

from ..runner import Function

FUNCTIONS: dict[str, Function] = {
    "pdf.planned_calls": lambda i: pdf.planned_calls(
        i["contentType"], i["primaryText"], i["glossaryText"]
    ),
}
