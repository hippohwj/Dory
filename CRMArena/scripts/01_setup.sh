#!/usr/bin/env bash
# Step 1 of TUTORIAL.md — create venv, install package, scaffold .env.
set -euo pipefail
cd "$(dirname "$0")/.."

# Resolve Python interpreter (first match wins):
#   1. $PYTHON_BIN if set (manual override always honored)
#   2. python3.11 / 3.10 / 3.9 / 3.12 / 3.13 if installed under those names
#   3. plain `python3` if its version is >= 3.9
# Hard-fail if nothing suitable is found.
if [ -z "${PYTHON_BIN:-}" ]; then
    for candidate in python3.11 python3.10 python3.9 python3.12 python3.13; do
        if command -v "$candidate" >/dev/null 2>&1; then
            PYTHON_BIN="$candidate"
            break
        fi
    done
fi
if [ -z "${PYTHON_BIN:-}" ] && command -v python3 >/dev/null 2>&1; then
    fallback_ver=$(python3 -c 'import sys; print(f"{sys.version_info[0]}.{sys.version_info[1]}")' 2>/dev/null || true)
    case "$fallback_ver" in 3.9|3.10|3.11|3.12|3.13) PYTHON_BIN=python3 ;; esac
fi
if [ -z "${PYTHON_BIN:-}" ]; then
    echo "Error: no Python >= 3.9 found on PATH." >&2
    echo "Install python3.10 or 3.11 (deadsnakes PPA / pyenv / conda)," >&2
    echo "or set PYTHON_BIN=/path/to/python3.x and rerun." >&2
    exit 1
fi
if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
    echo "Error: PYTHON_BIN='$PYTHON_BIN' not found in PATH." >&2
    exit 1
fi

PY_VERSION=$("$PYTHON_BIN" -c 'import sys; print(f"{sys.version_info[0]}.{sys.version_info[1]}")')
echo "Using $PYTHON_BIN (Python $PY_VERSION)"
case "$PY_VERSION" in
    3.9|3.10|3.11|3.12|3.13) ;;
    *)
        echo "Error: Python $PY_VERSION is unsupported; need >= 3.9." >&2
        exit 1
        ;;
esac

if [ ! -d .venv ]; then
    echo "Creating .venv ..."
    "$PYTHON_BIN" -m venv .venv
fi

# shellcheck disable=SC1091
source .venv/bin/activate

echo "Installing package (this can take a minute) ..."
pip install --upgrade pip
pip install -e .

if [ ! -f .env ]; then
    cp .env.example .env
    echo ""
    echo "Created .env from .env.example."
    echo ""
    echo "Now edit .env to:"
    echo "  1. Add your OPENAI_API_KEY=sk-..."
    echo "  2. If 02_verify_salesforce.py reports INVALID_LOGIN, replace the"
    echo "     Salesforce credentials with the (newer) set in README.md."
else
    echo ".env already exists — leaving it alone."
fi

chmod +x scripts/*.sh scripts/*.py 2>/dev/null || true

echo ""
echo "Setup complete."
echo "Activate the venv before the next steps:"
echo "  source .venv/bin/activate"
