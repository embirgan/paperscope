#!/usr/bin/env bash
# PaperScope one-time setup for macOS (also works on Linux, minus the app shortcut).
#
#   Double-click in Finder (first time: right-click > Open > Open), or run:
#     bash setup.command               install everything
#     bash setup.command --no-shortcut install without the Desktop app
#     bash setup.command --uninstall   remove .venv and the Desktop app
#
# What it does:
#   1. Finds Python 3.9+; if missing, installs Python 3.12 (Homebrew if present,
#      otherwise the official python.org installer, which asks for your password).
#   2. Removes the macOS "downloaded from the internet" quarantine flag from this folder.
#   3. Creates a private virtual environment in .venv and installs all dependencies.
#   4. Runs the offline test suite to confirm everything works.
#   5. Puts a "PaperScope" app on your Desktop that starts the dashboard.
set -euo pipefail
cd "$(dirname "$0")"
APP_DIR="$(pwd)"
PY_VERSION="3.12.8"
PY_PKG_URL="https://www.python.org/ftp/python/${PY_VERSION}/python-${PY_VERSION}-macos11.pkg"
SHORTCUT="$HOME/Desktop/PaperScope.app"
MAKE_SHORTCUT=1

bold() { printf '\n\033[1m%s\033[0m\n' "$*"; }
ok()   { printf '  \033[32m✓\033[0m %s\n' "$*"; }
warn() { printf '  \033[33m!\033[0m %s\n' "$*"; }
fail() { printf '\n  \033[31m✗ %s\033[0m\n' "$*"; read -r -p "Press Enter to close..." _ || true; exit 1; }

for arg in "$@"; do
  case "$arg" in
    --no-shortcut) MAKE_SHORTCUT=0 ;;
    --uninstall)
      bold "Uninstalling PaperScope environment"
      rm -rf .venv && ok "Removed .venv"
      [ -d "$SHORTCUT" ] && rm -rf "$SHORTCUT" && ok "Removed $SHORTCUT"
      echo "  The project folder itself was left in place; delete it to remove PaperScope completely."
      exit 0 ;;
    -h|--help) sed -n '2,17p' "$0"; exit 0 ;;
    *) fail "Unknown option: $arg" ;;
  esac
done

find_python() {
  for c in python3.13 python3.12 python3.11 python3.10 python3 \
           /Library/Frameworks/Python.framework/Versions/3.12/bin/python3 \
           /opt/homebrew/bin/python3 /usr/local/bin/python3; do
    if command -v "$c" >/dev/null 2>&1 &&
       "$c" -c 'import sys, venv; sys.exit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1; then
      echo "$c"; return 0
    fi
  done
  return 1
}

bold "1/5  Python"
if PY="$(find_python)"; then
  ok "Found $("$PY" --version) ($(command -v "$PY" || echo "$PY"))"
else
  warn "Python 3.9+ not found. Installing Python ${PY_VERSION}..."
  if [ "$(uname)" = "Darwin" ]; then
    if command -v brew >/dev/null 2>&1; then
      brew install python@3.12 || fail "Homebrew could not install Python."
    else
      TMP_PKG="$(mktemp -d)/python.pkg"
      echo "  Downloading the official installer from python.org..."
      curl -fL --progress-bar "$PY_PKG_URL" -o "$TMP_PKG" || fail "Download failed. Are you online?"
      echo "  Installing (macOS will ask for your password)..."
      sudo installer -pkg "$TMP_PKG" -target / || fail "The Python installer failed."
      rm -f "$TMP_PKG"
      # Install root certificates so HTTPS works for python.org builds.
      CERTS="/Applications/Python 3.12/Install Certificates.command"
      [ -f "$CERTS" ] && bash "$CERTS" >/dev/null 2>&1 || true
    fi
  else
    fail "Install Python 3.9+ with your package manager (e.g. sudo apt install python3 python3-venv) and run this again."
  fi
  PY="$(find_python)" || fail "Python was installed but cannot be found. Open a new Terminal window and run setup again."
  ok "Installed $("$PY" --version)"
fi

bold "2/5  macOS security"
if [ "$(uname)" = "Darwin" ]; then
  xattr -dr com.apple.quarantine "$APP_DIR" 2>/dev/null || true
  chmod +x run.command run.sh setup.command 2>/dev/null || true
  ok "Cleared the download quarantine and made the launchers executable"
else
  chmod +x run.sh run.command setup.command 2>/dev/null || true
  ok "Launchers are executable"
fi

bold "3/5  Virtual environment and dependencies"
if [ -x .venv/bin/python ] && ! .venv/bin/python -c 'import sys' >/dev/null 2>&1; then
  warn "Existing .venv is broken (Python moved or upgraded); rebuilding it"
  rm -rf .venv
fi
[ -x .venv/bin/python ] || "$PY" -m venv .venv || fail "Could not create .venv (Linux: sudo apt install python3-venv)."
.venv/bin/python -m pip install -q --disable-pip-version-check --upgrade pip
.venv/bin/python -m pip install -q --disable-pip-version-check -r requirements.txt \
  || fail "Installing dependencies failed. Check your internet connection and run setup again."
ok "Installed $(.venv/bin/python -m pip list --format=freeze 2>/dev/null | wc -l | tr -d ' ') packages into .venv"

bold "4/5  Self-test"
if .venv/bin/python -m pytest -q tests 2>&1 | tail -1 | grep -q "passed"; then
  ok "$(.venv/bin/python -m pytest -q tests 2>&1 | tail -1)"
else
  .venv/bin/python -m pytest -q tests || true
  fail "Some tests failed (see above). Please report this."
fi

bold "5/5  Shortcut"
if [ "$MAKE_SHORTCUT" = 1 ] && [ "$(uname)" = "Darwin" ] && command -v osacompile >/dev/null 2>&1; then
  rm -rf "$SHORTCUT"
  ESCAPED="${APP_DIR//\"/\\\"}"
  osacompile -o "$SHORTCUT" \
    -e "tell application \"Terminal\"" \
    -e "  activate" \
    -e "  do script \"cd \" & quoted form of \"$ESCAPED\" & \" && ./run.command\"" \
    -e "end tell" >/dev/null 2>&1 \
    && ok "Created PaperScope on your Desktop (double-click it to start)" \
    || warn "Could not create the Desktop app; use run.command instead"
else
  ok "Skipped (start PaperScope with ./run.command)"
fi

bold "PaperScope is ready."
echo "  Start it any time by double-clicking PaperScope on your Desktop or run.command here."
echo "  It opens in your browser at http://localhost:8501."
echo
read -r -p "Start PaperScope now? [Y/n] " answer || answer="n"
case "${answer:-y}" in
  [Nn]*) echo "  OK. Bye!" ;;
  *) exec ./run.command ;;
esac
