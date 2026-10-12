"""Entry point for `python -m anki_defs [token [--rotate]]`."""

from __future__ import annotations

import sys


def _token_command(rotate: bool) -> None:
    from .services import api_token

    if rotate:
        token = api_token.generate_token()
        api_token.set_token(token)
    else:
        token, _ = api_token.ensure_token()
    print(token)


def main(argv: list[str]) -> int:
    if not argv:
        from .main import run

        run()
        return 0
    if argv[0] == "token" and set(argv[1:]) <= {"--rotate"}:
        _token_command(rotate="--rotate" in argv)
        return 0
    print("usage: python -m anki_defs [token [--rotate]]", file=sys.stderr)
    return 2


sys.exit(main(sys.argv[1:]))
