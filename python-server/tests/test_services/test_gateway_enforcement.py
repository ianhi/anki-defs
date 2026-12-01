"""Enforcement: only ``services/gateway.py`` may reach billable network code.

The cost circuit breaker, usage recording and cancellation live in the
gateway. This test walks every module under ``anki_defs`` (pure AST, nothing
is imported or executed, no network) and fails if code outside the gateway
could bypass it. The rules, derived from how the provider modules are laid out:

1. **AI providers.** ``services/providers/openrouter.py``
   expose their network functions (``get_*_completion``) as module-level
   functions, so any import of the ``providers`` package or one of its
   modules (``from . import providers``, ``from .providers import openrouter``,
   ``from ..providers.openrouter import complete``, ``import
   anki_defs.services.providers``) outside ``gateway.py`` is a violation.
   Modules inside ``services/providers/`` itself are exempt.
2. **Paid TTS.** ``tts_providers/*`` expose billable synthesis as the
   ``synthesize`` method on provider instances, so any call to an attribute
   named ``synthesize`` outside ``gateway.py`` (and the ``tts_providers``
   package that defines it) is a violation. Use
   ``gateway.synthesize_speech``. (``list_voices`` / ``check_available`` /
   metadata are free and unrestricted.)
3. **Raw HTTP clients.** Constructing ``httpx.Client`` / ``httpx.AsyncClient``
   or calling ``httpx.post/get/put/request/stream`` is only allowed in
   ``services/providers/``, ``services/tts_providers/`` and
   ``services/anki_connect.py`` (local AnkiConnect, free). Anywhere else it
   would be an unmetered side channel to a paid API.
"""

from __future__ import annotations

import ast
from pathlib import Path

import anki_defs

PKG_ROOT = Path(anki_defs.__file__).parent
GATEWAY = PKG_ROOT / "services" / "gateway.py"
PROVIDERS_DIR = PKG_ROOT / "services" / "providers"
TTS_PROVIDERS_DIR = PKG_ROOT / "services" / "tts_providers"
HTTP_ALLOWED = (PROVIDERS_DIR, TTS_PROVIDERS_DIR, PKG_ROOT / "services" / "anki_connect.py")

_HTTPX_FUNCS = {
    "Client",
    "AsyncClient",
    "post",
    "get",
    "put",
    "patch",
    "delete",
    "request",
    "stream",
}
_FIX = (
    "Route paid calls through anki_defs/services/gateway.py "
    "(gateway.call / ai.get_json_completion / gateway.synthesize_speech) so the "
    "circuit breaker, usage recording and cancellation apply. See CLAUDE.md "
    "'Cost Safety'."
)


def _modules() -> list[Path]:
    return sorted(p for p in PKG_ROOT.rglob("*.py") if "__pycache__" not in p.parts)


def _under(path: Path, parent: Path) -> bool:
    return path == parent or parent in path.parents


def _imports_providers(tree: ast.AST) -> list[int]:
    lines: list[int] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            mod_parts = (node.module or "").split(".")
            names = [a.name for a in node.names]
            if "providers" in mod_parts or "providers" in names:
                lines.append(node.lineno)
        elif isinstance(node, ast.Import):
            if any("providers" in a.name.split(".") for a in node.names):
                lines.append(node.lineno)
    return lines


def _synthesize_calls(tree: ast.AST) -> list[int]:
    return [
        n.lineno
        for n in ast.walk(tree)
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Attribute)
        and n.func.attr == "synthesize"
    ]


def _raw_http_calls(tree: ast.AST) -> list[int]:
    return [
        n.lineno
        for n in ast.walk(tree)
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Attribute)
        and isinstance(n.func.value, ast.Name)
        and n.func.value.id == "httpx"
        and n.func.attr in _HTTPX_FUNCS
    ]


def _violations(modules: dict[Path, str]) -> list[str]:
    """Apply the three rules to ``{path: source}``; return readable messages."""
    out: list[str] = []
    for path, source in modules.items():
        if path == GATEWAY:
            continue
        tree = ast.parse(source, filename=str(path))
        rel = path.relative_to(PKG_ROOT) if PKG_ROOT in path.parents else path
        if not _under(path, PROVIDERS_DIR):
            out += [
                f"{rel}:{ln}: imports services.providers (AI network code)"
                for ln in _imports_providers(tree)
            ]
        if not _under(path, TTS_PROVIDERS_DIR):
            out += [f"{rel}:{ln}: calls .synthesize() (paid TTS)" for ln in _synthesize_calls(tree)]
        if not any(_under(path, allowed) for allowed in HTTP_ALLOWED):
            out += [f"{rel}:{ln}: creates/uses a raw httpx client" for ln in _raw_http_calls(tree)]
    return out


def test_only_the_gateway_reaches_billable_network_code() -> None:
    sources = {p: p.read_text(encoding="utf-8") for p in _modules()}
    assert GATEWAY in sources, "gateway.py must exist"
    bad = _violations(sources)
    assert not bad, (
        "Billable network access outside services/gateway.py bypasses the cost "
        "circuit breaker:\n  " + "\n  ".join(bad) + "\n" + _FIX
    )


def test_guard_detects_violations() -> None:
    """The checker itself must catch each bypass shape (guards against a vacuous pass)."""
    fake = PKG_ROOT / "services" / "routes" / "evil.py"
    cases = {
        "from .. import providers\n": "providers",
        "from ..providers import openrouter\n": "providers",
        "from ..providers.openrouter import complete\n": "providers",
        "import anki_defs.services.providers.openrouter\n": "providers",
        "def f(p):\n    return p.synthesize('x', 'en', {}, None)\n": "synthesize",
        "import httpx\nhttpx.post('https://x')\n": "httpx",
        "import httpx\nc = httpx.Client()\n": "httpx",
    }
    for src, needle in cases.items():
        found = _violations({fake: src})
        assert found and needle in found[0], f"not detected: {src!r}"
    assert _violations({fake: "import httpx\nx: httpx.Client\n"}) == []
