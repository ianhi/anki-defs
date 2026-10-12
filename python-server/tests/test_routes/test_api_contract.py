"""shared/api-routes.json must match the routes the app really registers."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "scripts" / "export-api-contract.py"
COMMITTED = REPO / "shared" / "api-routes.json"


def _script():
    spec = importlib.util.spec_from_file_location("export_api_contract", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_committed_contract_matches_app_and_doctored_copy_fails(tmp_path: Path) -> None:
    export = _script()
    assert export.main(["--check"]) == 0, "run scripts/export-api-contract.py to regenerate"

    doctored = json.loads(COMMITTED.read_text())
    doctored["groups"]["platform"].pop()
    copy = tmp_path / "api-routes.json"
    copy.write_text(json.dumps(doctored, indent=2))
    assert export.main(["--check", "--file", str(copy)]) == 1
