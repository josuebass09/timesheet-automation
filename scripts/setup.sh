#!/bin/bash
# One-time setup for the scheduled flow. Safe to run again.
#
#   scripts/setup.sh              plugin installs (/freshbooks-timesheet:setup runs this)
#   scripts/setup.sh --with-mcp   git-clone installs: also registers the MCP server in Claude Code
#
# STANDUP_NOTE="Acme Standup" scripts/setup.sh   sets the standup entry name without a prompt.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd -P)"
CONF_DIR="${TIMESHEET_HOME:-$HOME/.config/timesheet}"
APP_LINK="$CONF_DIR/app"
LABEL="com.timesheet-automation"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
WITH_MCP=0
[ "${1:-}" = "--with-mcp" ] && WITH_MCP=1

if [ "$(uname)" = "Darwin" ]; then
  case "$ROOT" in
    "$HOME/Documents"*|"$HOME/Desktop"*|"$HOME/Downloads"*)
      echo "✗ Move the repo outside Documents/Desktop/Downloads: macOS privacy (TCC) blocks launchd from running scripts there." >&2
      exit 1 ;;
  esac
fi

# 1. Config (kept outside the repo/plugin so updates never touch it)
mkdir -p "$CONF_DIR"
chmod 700 "$CONF_DIR"
if [ ! -f "$CONF_DIR/config.env" ]; then
  cp "$ROOT/config.example.env" "$CONF_DIR/config.env"
  chmod 600 "$CONF_DIR/config.env"
  CLAUDE_PATH="$(command -v claude || true)"
  if [ -n "$CLAUDE_PATH" ]; then
    sed -i.bak "s|^CLAUDE_BIN=.*|CLAUDE_BIN=$CLAUDE_PATH|" "$CONF_DIR/config.env" && rm -f "$CONF_DIR/config.env.bak"
  fi
  echo "✓ config → $CONF_DIR/config.env"
else
  echo "• config already exists: $CONF_DIR/config.env"
fi

NOTE="${STANDUP_NOTE:-}"
if [ -z "$NOTE" ] && [ -t 0 ] && grep -q '^STANDUP_NOTE="Daily Standup"' "$CONF_DIR/config.env"; then
  read -r -p "Name of the daily standup entry [Daily Standup]: " NOTE || true
fi
if [ -n "$NOTE" ]; then
  STANDUP_VALUE="$NOTE" python3 - "$CONF_DIR/config.env" <<'PY'
import os, pathlib, re, sys
path = pathlib.Path(sys.argv[1])
value = os.environ["STANDUP_VALUE"].replace('"', "")
path.write_text(re.sub(r"(?m)^STANDUP_NOTE=.*$", lambda _: f'STANDUP_NOTE="{value}"', path.read_text()))
PY
  echo "✓ standup entry name: $NOTE"
fi

for pair in "mcp/style.example.md:style.md" "holidays.txt:holidays.txt"; do
  src="${pair%%:*}"; dst="${pair##*:}"
  if [ ! -f "$CONF_DIR/$dst" ]; then
    cp "$ROOT/$src" "$CONF_DIR/$dst"
    echo "✓ $CONF_DIR/$dst (edit it to your needs)"
  fi
done

# 2. Stable path for launchd; the plugin's SessionStart hook re-points it after updates
ln -sfn "$ROOT" "$APP_LINK"
chmod +x "$ROOT/run.sh" "$ROOT/mcp/server.py" "$ROOT/mcp/freshbooks.py" "$ROOT/mcp/timesheet.py" "$ROOT/hooks/session_start.py"
echo "✓ $APP_LINK → $ROOT"

# 3. MCP server for git-clone installs (the plugin brings its own)
if [ "$WITH_MCP" = 1 ]; then
  if command -v claude >/dev/null 2>&1; then
    claude mcp remove -s user timesheet >/dev/null 2>&1 || true
    claude mcp add -s user timesheet -- python3 "$ROOT/mcp/server.py" >/dev/null
    echo "✓ MCP server 'timesheet' registered (user scope)"
  else
    echo "• claude CLI not found: claude mcp add -s user timesheet -- python3 $ROOT/mcp/server.py"
  fi
fi

# 4. Daily schedule (macOS)
if [ "$(uname)" = "Darwin" ]; then
  mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
  sed -e "s|__APP__|$APP_LINK|g" -e "s|__HOME__|$HOME|g" -e "s|__PATH__|$PATH|g" \
    "$ROOT/launchd/$LABEL.plist" >"$PLIST"
  plutil -lint "$PLIST" >/dev/null
  launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
  launchctl bootstrap "gui/$(id -u)" "$PLIST"
  echo "✓ launchd job loaded: Mon–Fri 17:30, asks before posting"
else
  echo "• not macOS: no schedule installed (cron example: 30 17 * * 1-5 $APP_LINK/run.sh)"
fi

cat <<EOF

Next steps:
  1. python3 $ROOT/mcp/freshbooks.py auth       (once, in a terminal)
  2. python3 $ROOT/mcp/freshbooks.py discover   → ids for $CONF_DIR/config.env
  3. $ROOT/run.sh draft                          → preview, posts nothing
EOF
