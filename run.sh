#!/usr/bin/env bash
# PaperScope launcher for macOS and Linux.
#   macOS: double-click this file in Finder (first time: right-click > Open).
#   Terminal: ./run.command   (or: bash run.command)
# First run creates a private virtual environment in .venv and installs dependencies.
set -euo pipefail
cd "$(dirname "$0")"

PORT="${PAPERSCOPE_PORT:-8501}"
URL="http://localhost:${PORT}"

pause_and_exit() { echo; read -r -p "Press Enter to close..." _ || true; exit "${1:-1}"; }

# Find Python 3.9 or newer.
PY=""
for c in python3.13 python3.12 python3.11 python3.10 python3 python; do
  if command -v "$c" >/dev/null 2>&1 &&
     "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' 2>/dev/null; then
    PY="$c"; break
  fi
done
if [ -z "$PY" ]; then
  echo "PaperScope needs Python 3.9 or newer."
  echo "Install it from https://www.python.org/downloads/  (or: brew install python)"
  pause_and_exit 1
fi

if [ ! -x .venv/bin/python ]; then
  echo "First run: creating virtual environment with $($PY --version)..."
  "$PY" -m venv .venv || { echo "Could not create .venv (on Debian/Ubuntu: sudo apt install python3-venv)"; pause_and_exit 1; }
fi

echo "Checking dependencies..."
.venv/bin/python -m pip install -q --disable-pip-version-check -r requirements.txt \
  || { echo "Dependency install failed (are you online?)"; pause_and_exit 1; }

# Open the browser once the server has had a moment to start.
( sleep 4
  if command -v open >/dev/null 2>&1; then open "$URL"
  elif command -v xdg-open >/dev/null 2>&1; then xdg-open "$URL" >/dev/null 2>&1
  fi ) &

echo "PaperScope is running at $URL  (close this window or press Ctrl+C to stop)"
exec .venv/bin/python -m streamlit run app.py --server.port "$PORT"
