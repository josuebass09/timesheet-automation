#!/bin/bash
# Daily timesheet: Claude Code sessions → note → your confirmation → FreshBooks.
#
#   run.sh                 today + missed workdays (asks before posting)
#   run.sh 2026-11-28      one specific day
#   run.sh confirm [DATE]  re-open the dialog for pending drafts
#   run.sh regen DATE      discard the pending draft and generate a new one
#   run.sh draft [DATE]    preview the note and payload, post nothing
#   run.sh hours [FROM] [TO]  hours per day (default: this week)
#   run.sh undo [DATE]     delete the entries this tool created that day
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd -P)"
CONFIG="${TIMESHEET_CONFIG:-$HOME/.config/timesheet/config.env}"
export TIMESHEET_CONFIG="$CONFIG"

case "${1:-}" in
  "")                                   exec python3 "$ROOT/skill/scripts/timesheet.py" run ;;
  [0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]) exec python3 "$ROOT/skill/scripts/timesheet.py" run "$1" ;;
  *)                                    exec python3 "$ROOT/skill/scripts/timesheet.py" "$@" ;;
esac
