#!/usr/bin/env python3
"""Export the HTTP route contract (shared/api-routes.json) from the real Bottle app.

Builds a Bottle app the way the backends do (every shared route module's
``register(app, ...)``) with a stub Anki backend, then walks ``app.routes``.
No server is started, no socket opened, and no settings/keyring are read: the
route modules only declare handlers at registration time.

Hand-written descriptions and group placement already in the JSON are kept
(merged on method + path). New routes take their description from the handler
docstring and their group from the path. Routes present on only one side are
reported.

Usage (needs the python-server deps, so run through uv):

    uv run --project python-server python scripts/export-api-contract.py          # rewrite
    uv run --project python-server python scripts/export-api-contract.py --check  # fail on drift
"""

from __future__ import annotations

import argparse
import inspect
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, cast

ROOT = Path(__file__).resolve().parent.parent
CONTRACT_FILE = ROOT / "shared" / "api-routes.json"
PRINT_WIDTH = 100  # matches .prettierrc so the file passes `prettier --check`

# Second path segment -> group, where it is not simply the segment itself.
_GROUP_OVERRIDES = {"health": "platform", "platform": "platform", "ai": "usage"}
_METHOD_ORDER = ["GET", "POST", "PUT", "PATCH", "DELETE"]

DEFAULT_DESCRIPTION = (
    "Canonical list of API routes shared by all backends. Generated from the Bottle app by "
    "scripts/export-api-contract.py (do not hand-edit routes; descriptions are preserved). "
    "The python-server registers every route; the Anki add-on registers every route module "
    "(including /api/anki/comprehensibility and /api/reader/*). Grouped by feature for readability."
)


def build_app() -> Any:
    """A Bottle app with every shared route module registered on a stub backend."""
    # Some modules register dev-only routes (e.g. /api/photo/examples) behind this flag;
    # force it so the export is the same on every machine.
    sys.path.insert(0, str(ROOT / "python-server"))
    try:
        from bottle import Bottle

        from anki_defs.services.routes import (  # noqa: E402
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
    except ImportError as e:  # pragma: no cover - environment hint
        raise SystemExit(
            f"Cannot import the server ({e}). Run via: "
            "uv run --project python-server python scripts/export-api-contract.py"
        ) from e

    stub = cast(Any, object())  # handlers are only declared, never called
    app = Bottle()
    previous = os.environ.get("ANKI_DEFS_DEV")
    os.environ["ANKI_DEFS_DEV"] = "1"
    try:
        common.register(app, "web")
        for module in (anki, chat, pdf, photo, story):
            module.register(app, stub)
        for module in (auth, prompts, session, settings, translate, usage):
            module.register(app)
    finally:
        if previous is None:
            del os.environ["ANKI_DEFS_DEV"]
        else:
            os.environ["ANKI_DEFS_DEV"] = previous
    return app


def _contract_path(rule: str) -> str:
    """Bottle ``/a/<name>`` or ``/a/<name:path>`` -> contract style ``/a/:name``."""
    return re.sub(r"<([^:>]+)(?::[^>]*)?>", r":\1", rule)


def _shape(path: str) -> str:
    """Path with parameter names erased (the file may say ``:id`` where Bottle says ``<note_id>``)."""
    return re.sub(r":\w+", ":*", path)


def _group_for(path: str) -> str:
    segment = path.split("/")[2]
    return _GROUP_OVERRIDES.get(segment, segment)


def collect_routes(app: Any) -> dict[tuple[str, str], dict[str, str]]:
    """``{(method, path): {"group": ..., "description": <docstring first line>}}``."""
    found: dict[tuple[str, str], dict[str, str]] = {}
    for route in app.routes:
        if not route.rule.startswith("/api/"):
            continue  # SPA/static catch-alls are not API contract
        path = _contract_path(route.rule)
        doc = (inspect.unwrap(route.callback).__doc__ or "").strip().split("\n")[0].strip()
        found[(route.method, path)] = {"group": _group_for(path), "description": doc}
    return found


def merge(
    found: dict[tuple[str, str], dict[str, str]], existing: dict[str, Any]
) -> tuple[dict[str, Any], list[tuple[str, str]], list[tuple[str, str]]]:
    """Return (contract, missing_from_file, extra_in_file)."""
    # Keyed by method + parameter-erased path; the file's own spelling of the path wins.
    old: dict[tuple[str, str], tuple[str, str, str]] = {}
    for group, routes in existing.get("groups", {}).items():
        for r in routes:
            old[(r["method"], _shape(r["path"]))] = (group, r["path"], r.get("description", ""))

    groups: dict[str, list[dict[str, str]]] = {}
    seen: set[tuple[str, str]] = set()
    for (method, path), meta in found.items():
        key = (method, _shape(path))
        seen.add(key)
        group, out_path, desc = old.get(key, (meta["group"], path, meta["description"]))
        groups.setdefault(group, []).append(
            {"method": method, "path": out_path, "description": desc}
        )

    def sort_key(r: dict[str, str]) -> tuple[str, int]:
        m = r["method"]
        return (r["path"], _METHOD_ORDER.index(m) if m in _METHOD_ORDER else len(_METHOD_ORDER))

    contract = {
        "description": DEFAULT_DESCRIPTION,
        "groups": {g: sorted(groups[g], key=sort_key) for g in sorted(groups)},
    }
    missing = sorted((m, p) for (m, p) in found if (m, _shape(p)) not in old)
    extra = sorted((m, old[(m, p)][1]) for (m, p) in set(old) - seen)
    return contract, missing, extra


def render(contract: dict[str, Any]) -> str:
    """Serialise like prettier would: short route objects stay on one line."""
    lines = ["{", f'  "description": {json.dumps(contract["description"])},', '  "groups": {']
    group_blocks = []
    for group, routes in contract["groups"].items():
        entries = []
        for r in routes:
            inline = "      " + json.dumps(r).replace('{"', '{ "').replace('"}', '" }')
            if len(inline) + 1 <= PRINT_WIDTH:
                entries.append(inline)
            else:
                body = ",\n".join(f"        {json.dumps(k)}: {json.dumps(v)}" for k, v in r.items())
                entries.append(f"      {{\n{body}\n      }}")
        single = f"    {json.dumps(group)}: [{entries[0].strip()}]"
        if len(entries) == 1 and entries[0].lstrip().startswith("{ ") and len(single) < PRINT_WIDTH:
            group_blocks.append(single)  # prettier collapses a one-element array that fits
        else:
            group_blocks.append(f"    {json.dumps(group)}: [\n" + ",\n".join(entries) + "\n    ]")
    lines.append(",\n".join(group_blocks))
    lines += ["  }", "}", ""]
    return "\n".join(lines)


def generate(existing_text: str | None = None) -> tuple[str, list[tuple[str, str]], list[tuple[str, str]]]:
    existing = json.loads(existing_text) if existing_text else {}
    contract, missing, extra = merge(collect_routes(build_app()), existing)
    return render(contract), missing, extra


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--check", action="store_true", help="exit 1 if the file has drifted")
    parser.add_argument("--file", type=Path, default=CONTRACT_FILE, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    current = args.file.read_text() if args.file.exists() else None
    text, missing, extra = generate(current)

    for method, path in missing:
        print(f"route in app but not in {args.file.name}: {method} {path}")
    for method, path in extra:
        print(f"route in {args.file.name} but not in app: {method} {path}")

    if args.check:
        if text != current:
            print(
                f"{args.file.name} is out of date. Regenerate with: "
                "uv run --project python-server python scripts/export-api-contract.py",
                file=sys.stderr,
            )
            return 1
        return 0

    args.file.write_text(text)
    undescribed = [
        f"{r['method']} {r['path']}"
        for routes in json.loads(text)["groups"].values()
        for r in routes
        if not r["description"]
    ]
    for item in undescribed:
        print(f"no description (add a handler docstring or edit the JSON): {item}")
    print(f"wrote {args.file} ({len(missing)} added, {len(extra)} removed)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
