#!/usr/bin/env python3
"""Generate (or check) the Unicode text table the Kotlin backend reads.

The text rules (case folding, whitespace, marks, HTML named references; see "Text rules" in
``shared/DOCS/conformance.md``) must give one answer on every device, but the JVM and Android carry
their own Unicode data. ``android/core`` therefore reads this table: every code point whose full
case folding differs from itself, every whitespace code point, the code points whose general
category is a mark (``M*``), those with canonical combining class 9 (virama), and the HTML5 named
character references. ``TextRules.kt`` and ``HtmlEntities.kt`` use it. The data source is the
``unicodedata`` and ``html.entities`` modules of the Python that runs python-server; the table, not
that Python, is the spec.

    uv run --project python-server python scripts/unicode-text-table.py --check  # check:py
    uv run --project python-server python scripts/unicode-text-table.py --write

``--check`` fails when the committed table differs from this Python's data (e.g. after a Python
upgrade with new Unicode data): regenerate, and the Kotlin side follows. The add-on runs on Anki's
Python, whose Unicode data may differ slightly; the table follows python-server's.
"""

from __future__ import annotations

import argparse
import json
import sys
import unicodedata
from html.entities import html5
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TABLE = ROOT / "android/core/src/main/resources/defs/unicode-text.json"


def _ranges(code_points: list[int]) -> list[str]:
    """Sorted code points as hex ``"START-END"`` ranges (a single one as ``"START"``)."""
    out: list[str] = []
    start = prev = None
    for cp in [*code_points, None]:
        if start is not None and (cp is None or cp != prev + 1):
            out.append(f"{start:X}" if start == prev else f"{start:X}-{prev:X}")
            start = None
        if cp is not None:
            start = cp if start is None else start
            prev = cp
    return out


def build() -> dict[str, object]:
    chars = [chr(cp) for cp in range(0x110000) if not 0xD800 <= cp <= 0xDFFF]
    return {
        "generatedBy": "scripts/unicode-text-table.py",
        "unicodeVersion": unicodedata.unidata_version,
        "casefold": {f"{ord(c):X}": c.casefold() for c in chars if c.casefold() != c},
        "space": [f"{ord(c):X}" for c in chars if c.isspace()],
        "marks": _ranges([ord(c) for c in chars if unicodedata.category(c)[0] == "M"]),
        "viramas": [f"{ord(c):X}" for c in chars if unicodedata.combining(c) == 9],
        "htmlEntities": dict(html5),
    }


def render(table: dict[str, object]) -> str:
    return json.dumps(table, ensure_ascii=True, indent=0, sort_keys=False) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write", action="store_true")
    args = parser.parse_args()

    expected = render(build())
    if args.write:
        TABLE.parent.mkdir(parents=True, exist_ok=True)
        TABLE.write_text(expected, encoding="ascii")
        print(f"wrote {TABLE.relative_to(ROOT)}")
        return 0
    if not TABLE.is_file() or TABLE.read_text(encoding="ascii") != expected:
        print(f"{TABLE.relative_to(ROOT)} is stale for this Python: run with --write")
        return 1
    print("unicode-text table: current")
    return 0


if __name__ == "__main__":
    sys.exit(main())
