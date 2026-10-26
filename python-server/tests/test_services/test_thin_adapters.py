"""Per-platform code is thin I/O; every rule has exactly one shared implementation.

Both servers once kept parallel copies that drifted: the duplicate-check query (the add-on
searched only the selected deck), the Bottle app (CORS/auth hooks, errors, SPA, route
list), and settings (merge order, secret handling). Now:

- Anki: ``anki_engine.AnkiEngine`` over a ``_Transport`` with exactly the ``AnkiTransport``
  methods, and no Anki search syntax in a transport.
- App: ``web_app.build_app``; no server entry module builds a ``Bottle`` or adds routes/hooks.
- Settings: ``settings_core.SettingsService`` over a private store class.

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
ADDON = REPO / "anki-addon"

ENGINES = (
    PKG_ROOT / "services" / "anki_connect.py",
    ADDON / "services" / "anki_service.py",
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


SERVER_MODULES = (
    PKG_ROOT / "main.py",
    ADDON / "__init__.py",
    ADDON / "server" / "app.py",
)
_FORBIDDEN_ATTRS = {"hook", "error", "register", "route", "get", "post", "delete", "put"}


def test_servers_only_call_build_app() -> None:
    for path in SERVER_MODULES:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if isinstance(func, ast.Name) and func.id == "Bottle":
                raise AssertionError(f"{path.name}:{node.lineno} builds a Bottle; use build_app")
            if (
                isinstance(func, ast.Attribute)
                and func.attr in _FORBIDDEN_ATTRS
                and isinstance(func.value, ast.Name)
                and func.value.id == "app"
            ):
                where = f"{path.name}:{node.lineno}"
                raise AssertionError(f"{where} adds app.{func.attr}; put it in web_app.py")


SETTINGS_ADAPTERS = (
    PKG_ROOT / "services" / "settings.py",
    ADDON / "services" / "settings_service.py",
)


def test_settings_adapters_define_only_a_private_store() -> None:
    for path in SETTINGS_ADAPTERS:
        defs = [
            node.name
            for node in _tree(path).body
            if isinstance(node, (ast.FunctionDef, ast.ClassDef))
        ]
        assert len(defs) == 1 and defs[0].startswith("_") and defs[0].endswith("Store"), (
            f"{path.name}: settings rules belong in settings_core.py, found {defs}"
        )
