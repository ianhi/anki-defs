"""Both Anki engines run ``anki_engine.AnkiEngine``; their transports hold no decisions.

The add-on once searched only the selected deck while the standalone server searched the
root deck, because each engine built its own duplicate-check query. Every decision now
lives in ``anki_engine`` (and the modules it calls), so this test fails if a transport grows
logic again: each engine module may define only its ``_Transport`` (with exactly the
``AnkiTransport`` methods) plus private I/O helpers, and may not build Anki search syntax.
Pure AST over the source files; nothing is imported from the add-on.
"""

from __future__ import annotations

import ast
import inspect
from pathlib import Path

import anki_defs
from anki_defs.services import anki_engine, note_type_sync

PKG_ROOT = Path(anki_defs.__file__).parent
REPO = PKG_ROOT.parent.parent
ENGINES = (
    PKG_ROOT / "services" / "anki_connect.py",
    REPO / "anki-addon" / "services" / "anki_service.py",
)

# Anki search syntax belongs in headwords.py (word_search_query, deck_scope, known_query).
_SEARCH_SYNTAX = ("deck:", "is:new", "rated:", "note:", "tag:")


def _protocol_methods() -> set[str]:
    names: set[str] = set()
    for proto in (anki_engine.AnkiTransport, note_type_sync.NoteTypeStore):
        names |= {n for n, _ in inspect.getmembers(proto, inspect.isfunction)}
    return {n for n in names if not n.startswith("_")}


def _tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def test_each_engine_module_is_a_transport_and_an_engine_instance() -> None:
    for path in ENGINES:
        tree = _tree(path)
        public_defs = [
            node.name
            for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and not node.name.startswith("_")
        ]
        assert public_defs == [], f"{path.name}: logic belongs in anki_engine.py: {public_defs}"
        assigned = {
            t.id
            for node in tree.body
            if isinstance(node, ast.Assign)
            for t in node.targets
            if isinstance(t, ast.Name)
        }
        assert "engine" in assigned, f"{path.name} must expose `engine = AnkiEngine(...)`"


def test_transport_methods_are_exactly_the_protocol() -> None:
    wanted = _protocol_methods()
    for path in ENGINES:
        transport = next(
            n for n in _tree(path).body if isinstance(n, ast.ClassDef) and n.name == "_Transport"
        )
        methods = {
            n.name
            for n in transport.body
            if isinstance(n, ast.FunctionDef) and not n.name.startswith("_")
        }
        assert methods == wanted, (
            f"{path.name}: extra {sorted(methods - wanted)}, missing {sorted(wanted - methods)}"
        )


def test_engines_build_no_anki_search_syntax() -> None:
    for path in ENGINES:
        for node in ast.walk(_tree(path)):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                hits = [s for s in _SEARCH_SYNTAX if s in node.value]
                where = f"{path.name}:{node.lineno}"
                assert not hits, f"{where} builds a search ({hits}); use headwords"
