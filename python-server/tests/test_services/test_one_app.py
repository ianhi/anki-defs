"""Both servers serve ``web_app.build_app``; neither builds request handling of its own.

The two servers once each had their own CORS/auth hooks, error handlers, SPA fallback and
route list, and they drifted (cache headers and the ``api/`` 404 only in the add-on; token
enforcement depending on a setup call there). Pure AST: fails if a server entry module
constructs a ``Bottle``, installs a hook or error handler, or registers a route module.
"""

from __future__ import annotations

import ast
from pathlib import Path

import anki_defs

PKG_ROOT = Path(anki_defs.__file__).parent
REPO = PKG_ROOT.parent.parent
SERVER_MODULES = (
    PKG_ROOT / "main.py",
    REPO / "anki-addon" / "__init__.py",
    REPO / "anki-addon" / "server" / "app.py",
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
