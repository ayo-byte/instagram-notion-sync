#!/bin/bash
# install.sh
# ----------
# Sets up the Instagram → Notion sync as a twice-daily macOS launchd job.
# Run this after completing setup_notion.py and extract_cookies.py.
#
# Usage:
#   bash install.sh          # install / update
#   bash install.sh uninstall  # remove the launchd job

set -euo pipefail

LABEL="com.jo.instagram-notion-sync"
PLIST_TEMPLATE="$(cd "$(dirname "$0")" && pwd)/com.jo.instagram-notion-sync.plist"
PLIST_DEST="$HOME/Library/LaunchAgents/${LABEL}.plist"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SCRIPT_PATH="${SCRIPT_DIR}/instagram_sync.py"
SYNC_ALL_PATH="${SCRIPT_DIR}/sync_all.sh"

# ── Uninstall ────────────────────────────────────────────────────────────────
if [[ "${1:-}" == "uninstall" ]]; then
  echo "Uninstalling ${LABEL}..."
  launchctl unload "$PLIST_DEST" 2>/dev/null || true
  rm -f "$PLIST_DEST"
  echo "✅ Removed. The sync will no longer run automatically."
  exit 0
fi

# ── Prereq checks ────────────────────────────────────────────────────────────
echo "="
echo "  Instagram → Notion Sync — launchd Installer"
echo "="
echo

# Find Python 3
PYTHON=""
for candidate in python3 python3.12 python3.11 python3.10; do
  if command -v "$candidate" &>/dev/null; then
    PYTHON="$(command -v "$candidate")"
    break
  fi
done

if [[ -z "$PYTHON" ]]; then
  echo "❌ Python 3 not found. Install it from https://www.python.org/downloads/"
  exit 1
fi

PYTHON_VERSION=$("$PYTHON" --version 2>&1)
echo "✓ Python: $PYTHON_VERSION at $PYTHON"

# Check required packages
echo "Checking Python packages..."
MISSING_PKGS=()
for pkg in requests pycryptodome; do
  if ! "$PYTHON" -c "import ${pkg/pycryptodome/Crypto.Cipher}" 2>/dev/null; then
    MISSING_PKGS+=("$pkg")
  fi
done

if [[ ${#MISSING_PKGS[@]} -gt 0 ]]; then
  echo "Installing missing packages: ${MISSING_PKGS[*]}"
  "$PYTHON" -m pip install "${MISSING_PKGS[@]}" --quiet
fi
echo "✓ Python packages OK"

# Check config and cookies exist
if [[ ! -f "${SCRIPT_DIR}/config.json" ]]; then
  echo
  echo "❌ config.json not found."
  echo "   Run first: python setup_notion.py"
  exit 1
fi

if [[ ! -f "${SCRIPT_DIR}/cookies.json" ]]; then
  echo
  echo "❌ cookies.json not found."
  echo "   Run first: python extract_cookies.py"
  exit 1
fi

echo "✓ config.json found"
echo "✓ cookies.json found"
echo

# ── Generate plist ───────────────────────────────────────────────────────────
echo "Generating launchd plist..."

PYTHON_BIN_DIR="$(dirname "$PYTHON")"

# Substitute placeholders in the template
chmod +x "$SYNC_ALL_PATH"

sed \
  -e "s|PYTHON_PATH|${PYTHON}|g" \
  -e "s|SCRIPT_PATH|${SCRIPT_PATH}|g" \
  -e "s|SYNC_ALL_PATH|${SYNC_ALL_PATH}|g" \
  -e "s|LOG_DIR|${SCRIPT_DIR}|g" \
  -e "s|PYTHON_BIN_DIR|${PYTHON_BIN_DIR}|g" \
  -e "s|HOME_DIR|${HOME}|g" \
  "$PLIST_TEMPLATE" > "$PLIST_DEST"

echo "✓ Plist written to: $PLIST_DEST"

# ── Load the job ─────────────────────────────────────────────────────────────
# Unload first in case it was already loaded (for updates)
launchctl unload "$PLIST_DEST" 2>/dev/null || true
launchctl load "$PLIST_DEST"

echo "✓ launchd job loaded"
echo

# ── Verify ───────────────────────────────────────────────────────────────────
if launchctl list | grep -q "$LABEL"; then
  echo "="
  echo "  ✅ Installation Complete!"
  echo "="
  echo
  echo "  All syncs will run automatically at 8:00 AM and 8:00 PM daily:"
  echo "    • All Posts, Business, Skills ai, Design"
  echo "  To add a new collection: edit sync_all.sh and re-run install.sh"
  echo
  echo "  Useful commands:"
  echo "    Run now:    launchctl start ${LABEL}"
  echo "    Check logs: tail -f ${SCRIPT_DIR}/sync.log"
  echo "    Uninstall:  bash ${SCRIPT_DIR}/install.sh uninstall"
  echo "    Status:     launchctl list | grep instagram"
  echo
  # Offer to run now
  read -p "  Run a sync right now to test? (y/n): " -r
  echo
  if [[ $REPLY =~ ^[Yy]$ ]]; then
    echo "Running sync..."
    launchctl start "$LABEL"
    sleep 3
    echo
    echo "Last 20 log lines:"
    echo "---"
    tail -n 20 "${SCRIPT_DIR}/sync.log" 2>/dev/null || echo "(no log output yet — check back in a moment)"
  fi
else
  echo "⚠️  Job may not have loaded correctly. Check:"
  echo "    launchctl list | grep instagram"
  echo "    cat $PLIST_DEST"
fi
