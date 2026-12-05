"""The add-on's collection transport never removes anything from the user's collection."""

import ast
from pathlib import Path

SERVICE = Path(__file__).resolve().parent.parent / "services" / "anki_service.py"


def test_transport_has_no_delete_or_remove() -> None:
    names = []
    for node in ast.walk(ast.parse(SERVICE.read_text(encoding="utf-8"))):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            names.append(node.name)
        elif isinstance(node, ast.Attribute):
            names.append(node.attr)  # col.remove_notes, col.remove_cards, ...
    bad = [n for n in names if any(word in n.lower() for word in ("delete", "remove"))]
    assert bad == [], f"anki_service.py must never delete from the collection: {bad}"
