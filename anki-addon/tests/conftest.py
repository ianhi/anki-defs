"""Test configuration.

Sets up imports so test files can import add-on submodules (server/, services/)
without triggering __init__.py (which imports aqt and requires a running Anki).
"""

import os
import shutil
import sys
import types
from pathlib import Path


def _ensure_services_dir(addon: Path) -> None:
    """Bring ``_services/`` in line with python-server, as scripts/install-dev.sh does.

    Per-file symlinks to python-server/anki_defs/services (skipping settings.py and
    anki_connect.py) plus a copy of the add-on settings wrapper. ``_services`` is
    gitignored and generated, so a fresh checkout has none, and an old one goes
    stale when services are added, renamed or removed. Modules that no longer
    exist upstream are removed here, otherwise they import fine and hide the drift.
    """
    dest = addon / "_services"
    src = addon.parent / "python-server" / "anki_defs" / "services"
    skip = {"settings.py", "anki_connect.py"}
    wanted: dict[Path, Path] = {}
    for py in sorted(src.rglob("*.py")):
        rel = py.relative_to(src)
        if "__pycache__" in rel.parts or rel.name in skip and len(rel.parts) == 1:
            continue
        wanted[rel] = py

    if dest.is_dir():
        for existing in sorted(dest.rglob("*.py")):
            rel = existing.relative_to(dest)
            if "__pycache__" in rel.parts or rel == Path("settings.py"):
                continue
            if rel not in wanted:
                existing.unlink()

    for rel, py in wanted.items():
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_symlink() and not target.exists():
            target.unlink()  # dangling link from a moved checkout
        if not target.exists():
            target.symlink_to(py)
    wrapper, copy = addon / "_services_settings_wrapper.py", dest / "settings.py"
    # install-dev.sh hands the copy to the Anki user; rewrite it only when it changed.
    if not copy.exists() or copy.read_bytes() != wrapper.read_bytes():
        shutil.copyfile(wrapper, copy)


# Add the anki-addon dir to sys.path so `server`, `handlers`, `services`
# can be imported as top-level packages in tests.
addon_dir = os.path.dirname(os.path.dirname(__file__))
_ensure_services_dir(Path(addon_dir))
if addon_dir not in sys.path:
    sys.path.insert(0, addon_dir)

# Also add vendor dir for httpx
vendor_dir = os.path.join(addon_dir, "_vendor")
if os.path.isdir(vendor_dir) and vendor_dir not in sys.path:
    sys.path.insert(0, vendor_dir)

# Register addon dir as `anki_defs` package so absolute imports like
# `from anki_defs.config import ...` and `from anki_defs._services.ai import ...` work.
# This is the same package name Anki uses when loading the addon.
if "anki_defs" not in sys.modules:
    _pkg = types.ModuleType("anki_defs")
    _pkg.__path__ = [addon_dir]  # type: ignore[attr-defined]
    _pkg.__package__ = "anki_defs"
    sys.modules["anki_defs"] = _pkg

# Point the add-on's data dir at a temp dir before any test module imports services:
# ``anki_service`` builds its WordCache at import, which opens the session DB, and the
# per-test fixture below runs too late for that. Never touch the real user_files/.
import importlib  # noqa: E402
import tempfile  # noqa: E402

_addon_config = importlib.import_module("anki_defs.config")
_addon_config.CONFIG_DIR = Path(tempfile.mkdtemp(prefix="anki-defs-addon-tests-"))
_addon_config.DB_FILE = _addon_config.CONFIG_DIR / "session.db"

# Mock aqt before anything tries to import it (prevents segfault from Qt init)

_mock_mw = types.SimpleNamespace(
    col=None,
    addonManager=types.SimpleNamespace(
        getConfig=lambda name: {},
        writeConfig=lambda name, config: None,
    ),
    taskman=types.SimpleNamespace(
        run_on_main=lambda fn: fn(),
    ),
    form=types.SimpleNamespace(
        menuTools=types.SimpleNamespace(addAction=lambda action: None),
    ),
    on_sync_button_clicked=lambda: None,
)

_mock_aqt = types.ModuleType("aqt")
_mock_aqt.mw = _mock_mw  # type: ignore[attr-defined]

_mock_gui_hooks = types.ModuleType("aqt.gui_hooks")
_mock_gui_hooks.profile_did_open = types.SimpleNamespace(append=lambda fn: None)  # type: ignore[attr-defined]
_mock_gui_hooks.profile_will_close = types.SimpleNamespace(append=lambda fn: None)  # type: ignore[attr-defined]

_mock_qt = types.ModuleType("aqt.qt")
_mock_qt.QAction = lambda *a, **kw: types.SimpleNamespace(
    triggered=types.SimpleNamespace(connect=lambda fn: None)
)  # type: ignore[attr-defined]
_mock_qt.QTimer = type(
    "QTimer",
    (),
    {
        "timeout": property(lambda s: types.SimpleNamespace(connect=lambda fn: None)),
        "start": lambda s, ms: None,
        "stop": lambda s: None,
    },
)  # type: ignore[attr-defined]
_mock_qt.qconnect = lambda *a: None  # type: ignore[attr-defined]

_mock_utils = types.ModuleType("aqt.utils")
_mock_utils.showWarning = lambda msg: None  # type: ignore[attr-defined]

sys.modules["aqt"] = _mock_aqt
sys.modules["aqt.gui_hooks"] = _mock_gui_hooks
sys.modules["aqt.qt"] = _mock_qt
sys.modules["aqt.utils"] = _mock_utils

# Also mock anki if not already available
if "anki" not in sys.modules:
    sys.modules["anki"] = types.ModuleType("anki")
    sys.modules["anki.cards"] = types.ModuleType("anki.cards")
    _anki_errors = types.ModuleType("anki.errors")
    _anki_errors.NotFoundError = type("NotFoundError", (Exception,), {})  # type: ignore[attr-defined]
    sys.modules["anki.errors"] = _anki_errors


# Same guard as python-server's tests: no real provider keys, no real outbound HTTP.
import importlib.util  # noqa: E402

import pytest  # noqa: E402,F401

_spec = importlib.util.spec_from_file_location(
    "_no_network", Path(addon_dir).parent / "python-server" / "tests" / "no_network.py"
)
assert _spec and _spec.loader
_no_network = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_no_network)
_no_real_network = _no_network._no_real_network


@pytest.fixture(autouse=True)
def _isolated_session_db(tmp_path, monkeypatch):
    """Keep the session DB (word cache, story library) out of the real user_files dir."""
    from anki_defs._services import session

    monkeypatch.setattr(session, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(session, "DB_FILE", tmp_path / "session.db")
    session._db = None
    yield
    session.close()
