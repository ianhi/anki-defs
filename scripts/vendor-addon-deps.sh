#!/usr/bin/env bash
# Install the add-on's runtime dependencies into a _vendor/ directory, built for
# Anki's Python, not the shell's.
#
# Some wheels are compiled per Python version (cffi, which the Linux keyring
# needs via secretstorage -> cryptography). Built for the wrong version they
# fail to import inside Anki and keyring silently picks its "fail" backend:
# the add-on then reports "No system keyring" and keeps secrets in its config.
#
# Usage: scripts/vendor-addon-deps.sh <target-dir>
#   ANKI_PYTHON          Anki's interpreter (default: the launcher's venv, if present)
#   ANKI_PYTHON_VERSION  version to build for when that interpreter is absent (default 3.13)

set -euo pipefail

TARGET="$1"
DEPS=(httpx keyring bottle)
ANKI_PYTHON="${ANKI_PYTHON:-$HOME/.local/share/AnkiProgramFiles/.venv/bin/python}"

if [ -x "$ANKI_PYTHON" ]; then
    echo "    for $("$ANKI_PYTHON" -c 'import sys; print("Python %d.%d" % sys.version_info[:2])') ($ANKI_PYTHON)"
    uv pip install --python "$ANKI_PYTHON" --target "$TARGET" --quiet "${DEPS[@]}"
else
    echo "    for Python ${ANKI_PYTHON_VERSION:-3.13} (Anki's interpreter not found; set ANKI_PYTHON)"
    uv pip install --python-version "${ANKI_PYTHON_VERSION:-3.13}" --target "$TARGET" --quiet "${DEPS[@]}"
fi
