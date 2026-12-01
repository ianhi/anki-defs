"""Path configuration and environment loading."""

from __future__ import annotations

import os
from pathlib import Path


def _env_path(name: str, default: Path) -> Path:
    """Return the path in env var ``name``, or ``default`` when it is unset or blank."""
    value = os.environ.get(name, "").strip()
    return Path(value).expanduser() if value else default


# Project root is two levels up from this file (python-server/anki_defs/config.py)
_THIS_DIR = Path(__file__).parent
PROJECT_ROOT = _THIS_DIR.parent.parent

# Shared resources (ANKI_DEFS_SHARED_DIR relocates the prompts, languages, defaults and data)
SHARED_DIR = _env_path("ANKI_DEFS_SHARED_DIR", PROJECT_ROOT / "shared")
PROMPTS_DIR = SHARED_DIR / "prompts"
LANGUAGES_DIR = SHARED_DIR / "languages"
DEFAULTS_DIR = SHARED_DIR / "defaults"
DATA_DIR = SHARED_DIR / "data"

# User config (ANKI_DEFS_DATA_DIR relocates the settings file and the session database)
CONFIG_DIR = _env_path("ANKI_DEFS_DATA_DIR", Path.home() / ".config" / "anki-defs")
# Pre-rename config dir; never read, only permission-swept at startup (secure_files).
OLD_CONFIG_DIR = Path.home() / ".config" / "bangla-anki"
SETTINGS_FILE = CONFIG_DIR / "settings.json"
DB_FILE = CONFIG_DIR / "session.db"

# Client dist for static serving (ANKI_DEFS_WEB_DIR overrides it)
CLIENT_DIST = _env_path("ANKI_DEFS_WEB_DIR", PROJECT_ROOT / "client" / "dist")


def load_dotenv() -> None:
    """Load .env.local and .env from project root (simple key=value parsing)."""
    for name in (".env.local", ".env"):
        env_file = PROJECT_ROOT / name
        if not env_file.exists():
            continue
        with open(env_file, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                key = key.strip()
                value = value.strip().strip("'\"")
                if key and key not in os.environ:
                    os.environ[key] = value
