#!/bin/bash
# sync_all.sh
# -----------
# Runs all Instagram → Notion syncs in sequence.
# Called by launchd twice daily. Add new collections here as you create them.

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
LOG="${SCRIPT_DIR}/sync.log"

# Find Python
PYTHON=""
for candidate in python3 python3.12 python3.11 python3.10; do
  if command -v "$candidate" &>/dev/null; then
    PYTHON="$(command -v "$candidate")"
    break
  fi
done

if [[ -z "$PYTHON" ]]; then
  echo "$(date): ❌ Python 3 not found" >> "$LOG"
  exit 1
fi

SYNC="${SCRIPT_DIR}/instagram_sync.py"

echo "" >> "$LOG"
echo "$(date): ══════════════════════════════════════" >> "$LOG"
echo "$(date): sync_all.sh starting" >> "$LOG"

run_sync() {
  local label="$1"
  shift
  echo "$(date): ── $label ──" >> "$LOG"
  "$PYTHON" "$SYNC" "$@" >> "$LOG" 2>&1
  local exit_code=$?
  if [[ $exit_code -ne 0 ]]; then
    echo "$(date): ⚠️  $label exited with code $exit_code" >> "$LOG"
  fi
  # Pause between syncs so Instagram doesn't see rapid sequential requests
  sleep 5
}

# ── All Posts (main database) ─────────────────────────────────────────────────
run_sync "All Posts" --max-pages 5

# ── Named collections ─────────────────────────────────────────────────────────
# Add or remove collections here as needed.
# Collection names must match exactly what they're called on Instagram.

run_sync "Business"  --collection "Business"  --max-pages 5
run_sync "Skills ai" --collection "Skills ai" --max-pages 5
run_sync "Design"    --collection "Design"    --max-pages 5

# ── Done ─────────────────────────────────────────────────────────────────────
echo "$(date): sync_all.sh complete" >> "$LOG"
echo "$(date): ══════════════════════════════════════" >> "$LOG"
