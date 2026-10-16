#!/usr/bin/env bash
# Install the anki-defs add-on for development by symlinking into Anki's addons dir.
#
# Steps:
#   1. Build the React frontend
#   2. Copy client/dist/* into anki-addon/web/
#   3. Copy shared services from python-server into anki-addon/_services/
#   4. Install httpx into anki-addon/_vendor/
#   5. Symlink anki-addon/ into ~/.local/share/Anki2/addons21/anki_defs
#
# After running, restart Anki to load the add-on. Python file edits in
# anki-addon/ AND python-server/anki_defs/services/ take effect on Anki
# restart (no reinstall needed) thanks to per-file symlinks in _services/.
# Frontend changes require re-running this script or manually copying
# client/dist/ to anki-addon/web/.
#
# Usage: ./scripts/install-dev.sh

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ADDON_DIR="$ROOT/anki-addon"
ADDONS_DIR="${ANKI_ADDONS_DIR:-$HOME/.local/share/Anki2/addons21}"
LINK_NAME="anki_defs"
LINK_PATH="$ADDONS_DIR/$LINK_NAME"

# Detect repo owner so files stay owned by the dev user, not the runner
REPO_OWNER="$(stat -c '%U:%G' "$ROOT")"

if [ ! -d "$ADDONS_DIR" ]; then
    echo "Error: Anki addons directory not found: $ADDONS_DIR"
    echo "Set ANKI_ADDONS_DIR if your Anki data is in a non-standard location."
    exit 1
fi

echo "==> Building React frontend..."
cd "$ROOT"
npm run build:client

# Helper: remove a path, falling back to sudo if Anki (running as another
# user) has written __pycache__ files we can't delete directly.
force_rm() {
    local target="$1"
    [ -e "$target" ] || return 0
    rm -rf "$target" 2>/dev/null && return 0
    echo "   (needs sudo to remove $target -- owned by another user)"
    sudo rm -rf "$target"
}

echo "==> Copying frontend build to anki-addon/web/..."
force_rm "$ADDON_DIR/web"
cp -r "$ROOT/client/dist" "$ADDON_DIR/web"

echo "==> Removing _shared/ (dev install reads directly from shared/)..."
force_rm "$ADDON_DIR/_shared"

echo "==> Symlinking shared services from python-server..."
# Per-file symlinks so edits in python-server/anki_defs/services/ propagate
# without re-running this script. Skipped: settings.py (overridden by addon
# wrapper) and anki_connect.py (addon uses direct mw.col, not AnkiConnect).
SERVICES_SRC="$ROOT/python-server/anki_defs/services"
force_rm "$ADDON_DIR/_services"
mkdir -p "$ADDON_DIR/_services"

# Symlink each .py file so edits in python-server propagate without rerun.
# Top-level settings.py/anki_connect.py are skipped; same-named files in
# subdirectories (e.g. routes/settings.py) are real modules and must be linked.
link_py_files() {
    local src_dir="$1" dst_dir="$2" top_level="${3:-}"
    for src in "$src_dir"/*.py; do
        [ -e "$src" ] || continue
        local name
        name=$(basename "$src")
        if [ -n "$top_level" ]; then
            case "$name" in
                settings.py|anki_connect.py) continue ;;
            esac
        fi
        ln -sf "$src" "$dst_dir/$name"
    done
}

# Top level + every subdirectory (auto-discovers new packages like
# tts_providers/ without needing to update the script).
link_py_files "$SERVICES_SRC" "$ADDON_DIR/_services" top
for src_subdir in "$SERVICES_SRC"/*/; do
    [ -d "$src_subdir" ] || continue
    sub_name=$(basename "$src_subdir")
    [ "$sub_name" = "__pycache__" ] && continue
    mkdir -p "$ADDON_DIR/_services/$sub_name"
    link_py_files "$src_subdir" "$ADDON_DIR/_services/$sub_name"
done

# settings.py is the addon-specific wrapper (real file, not a symlink)
cp "$ADDON_DIR/_services_settings_wrapper.py" "$ADDON_DIR/_services/settings.py"
# Relative imports like `from ..config` resolve to anki_defs.config in both
# python-server and addon contexts, so no sed rewrite needed for symlinks.

echo "==> Installing httpx, keyring, and bottle into _vendor/..."
force_rm "$ADDON_DIR/_vendor"
pip install httpx keyring bottle --target "$ADDON_DIR/_vendor" --quiet --no-cache-dir 2>/dev/null || \
    uv pip install httpx keyring bottle --target "$ADDON_DIR/_vendor" --quiet 2>/dev/null || \
    python3 -m pip install httpx keyring bottle --target "$ADDON_DIR/_vendor" --quiet --no-cache-dir
find "$ADDON_DIR/_vendor" -type d -name '__pycache__' -exec rm -rf {} + 2>/dev/null || true

# Fix ownership: generated dirs should be owned by the repo owner so the dev
# user can manage them (e.g. git stash, vite rebuild). Needs sudo when running
# as another user.
if [ "$(whoami)" != "$(stat -c '%U' "$ROOT")" ]; then
    echo "==> Fixing ownership of generated files..."
    sudo chown -R "$REPO_OWNER" \
        "$ROOT/client/dist" \
        "$ADDON_DIR/web" \
        "$ADDON_DIR/_vendor"
    # _services/ is mostly symlinks; chown -h the dir itself
    sudo chown -h "$REPO_OWNER" "$ADDON_DIR/_services" 2>/dev/null || true
fi

# Marker that enables the dev-only POST /api/dev/reload (see anki-addon/dev_reload.py).
# Gitignored; build-addon.sh excludes it and check-addon-package.py refuses it.
# Created before the Anki symlink is touched, and only if missing (it may be
# owned by the other dev user), so a failure here never leaves Anki without
# the add-on.
[ -e "$ADDON_DIR/.dev-install" ] || touch "$ADDON_DIR/.dev-install"

echo "==> Symlinking addon into Anki..."
if [ -L "$LINK_PATH" ]; then
    echo "   Removing existing symlink: $LINK_PATH"
    rm "$LINK_PATH"
elif [ -d "$LINK_PATH" ]; then
    echo "   Warning: $LINK_PATH is a directory, not a symlink."
    echo "   Remove it manually if you want to replace it with a dev symlink."
    exit 1
fi

ln -s "$ADDON_DIR" "$LINK_PATH"
echo "==> Installed: $LINK_PATH -> $ADDON_DIR"
echo "   Restart Anki to load the add-on. After that, Python edits reload with"
echo "   scripts/addon-reload.sh (top-level __init__.py edits still need a restart)."
