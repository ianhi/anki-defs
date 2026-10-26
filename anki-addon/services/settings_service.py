"""Add-on settings: the shared ``SettingsService`` over Anki's add-on config (meta.json).

Secrets live in the system keyring (or, with the user's consent, in the add-on config).
Only the config I/O is here; every rule is in ``settings_core``, which the standalone
server shares. Defaults come from ``shared/defaults/settings.json``.
"""

import os

from anki_defs._services.settings_base import keyring_available, mask_key
from anki_defs._services.settings_core import SettingsService, json_defaults
from aqt import mw

__all__ = [
    "get_settings",
    "save_settings",
    "run_startup_migrations",
    "has_insecure_consent",
    "set_insecure_consent",
    "keyring_available",
    "mask_key",
]

# Packaged addon has _shared/ inside the addon dir; dev install uses repo-relative path.
# Resolve symlinks so dev installs (symlinked into Anki addons dir) find the repo.
_ADDON_DIR = os.path.realpath(os.path.dirname(os.path.dirname(__file__)))
_PACKAGED_PATH = os.path.join(_ADDON_DIR, "_shared", "defaults", "settings.json")
_REPO_PATH = os.path.join(os.path.dirname(_ADDON_DIR), "shared", "defaults", "settings.json")
_SHARED_DEFAULTS_PATH = _PACKAGED_PATH if os.path.isfile(_PACKAGED_PATH) else _REPO_PATH

# __name__ resolves to the add-on package name when loaded by Anki
_addon_name = __name__.split(".")[0]


class _ConfigStore:
    """``SettingsStore`` over ``mw.addonManager``'s config for this add-on."""

    defaults = staticmethod(json_defaults(_SHARED_DEFAULTS_PATH, {"port": 28735}))

    def read(self):
        return dict(mw.addonManager.getConfig(_addon_name) or {})

    def write(self, data):
        mw.addonManager.writeConfig(_addon_name, data)


_service = SettingsService(_ConfigStore())

get_settings = _service.get_settings
save_settings = _service.save_settings
run_startup_migrations = _service.run_startup_migrations
has_insecure_consent = _service.has_insecure_consent
set_insecure_consent = _service.set_insecure_consent
