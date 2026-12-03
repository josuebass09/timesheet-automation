#!/bin/bash
# Installs the timesheet skill, config and (on macOS) the launchd agent.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd -P)"
CONF_DIR="$HOME/.config/timesheet"
SKILL_LINK="$HOME/.claude/skills/timesheet"
LABEL="com.timesheet-automation"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"

case "$ROOT" in
  "$HOME/Documents"*|"$HOME/Desktop"*|"$HOME/Downloads"*)
    echo "✗ Move the repo outside Documents/Desktop/Downloads: macOS privacy (TCC) blocks launchd from running scripts there." >&2
    exit 1 ;;
esac

# 1. Skill
mkdir -p "$HOME/.claude/skills"
if [ -e "$SKILL_LINK" ] && [ ! -L "$SKILL_LINK" ]; then
  echo "✗ $SKILL_LINK exists and is not a symlink; move it away first." >&2
  exit 1
fi
ln -sfn "$ROOT/skill" "$SKILL_LINK"
echo "✓ skill → $SKILL_LINK"

# 2. Config
mkdir -p "$CONF_DIR"
chmod 700 "$CONF_DIR"
if [ ! -f "$CONF_DIR/config.env" ]; then
  cp "$ROOT/config.example.env" "$CONF_DIR/config.env"
  chmod 600 "$CONF_DIR/config.env"
  CLAUDE_PATH="$(command -v claude || true)"
  if [ -n "$CLAUDE_PATH" ]; then
    sed -i.bak "s|^CLAUDE_BIN=.*|CLAUDE_BIN=$CLAUDE_PATH|" "$CONF_DIR/config.env" && rm -f "$CONF_DIR/config.env.bak"
  fi
  NOTE="${STANDUP_NOTE:-}"
  if [ -z "$NOTE" ] && [ -t 0 ]; then
    read -r -p "Name of the daily standup entry [Daily Standup]: " NOTE || true
  fi
  if [ -n "$NOTE" ]; then
    STANDUP_VALUE="$NOTE" python3 - "$CONF_DIR/config.env" <<'PY'
import os, pathlib, re, sys
path = pathlib.Path(sys.argv[1])
value = os.environ["STANDUP_VALUE"].replace('"', "")
path.write_text(re.sub(r"(?m)^STANDUP_NOTE=.*$", lambda _: f'STANDUP_NOTE="{value}"', path.read_text()))
PY
  fi
  echo "✓ config → $CONF_DIR/config.env (standup: ${NOTE:-Daily Standup}; fill the FB_* ids)"
else
  echo "• config already exists: $CONF_DIR/config.env"
fi
chmod +x "$ROOT/run.sh" "$ROOT"/mcp/*.py
if [ ! -f "$CONF_DIR/style.md" ]; then
  cp "$ROOT/mcp/style.example.md" "$CONF_DIR/style.md"
  echo "✓ note style examples → $CONF_DIR/style.md (replace with your own notes)"
fi

# 3. MCP server for Claude Code (hours per day, pending drafts, submit with confirmation)
if command -v claude >/dev/null 2>&1; then
  claude mcp remove -s user timesheet >/dev/null 2>&1 || true
  claude mcp add -s user timesheet -- python3 "$ROOT/mcp/server.py" >/dev/null
  echo "✓ MCP server 'timesheet' registered (user scope)"
else
  echo "• claude CLI not found: register later with"
  echo "  claude mcp add -s user timesheet -- python3 $ROOT/mcp/server.py"
fi

# 4. launchd (macOS only)
if [ "$(uname)" = "Darwin" ]; then
  mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
  sed -e "s|__ROOT__|$ROOT|g" -e "s|__HOME__|$HOME|g" -e "s|__PATH__|$PATH|g" \
    "$ROOT/launchd/$LABEL.plist" >"$PLIST"
  plutil -lint "$PLIST" >/dev/null
  launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
  launchctl bootstrap "gui/$(id -u)" "$PLIST"
  echo "✓ launchd agent loaded: Mon–Fri 17:30, asks before posting ($PLIST)"
  echo "  Run now:  launchctl kickstart -k gui/$(id -u)/$LABEL"
else
  echo "• not macOS: skipped launchd (use cron/systemd to call $ROOT/run.sh)"
fi

cat <<EOF

Next steps:
  1. python3 $ROOT/mcp/freshbooks.py auth
  2. python3 $ROOT/mcp/freshbooks.py discover   → fill $CONF_DIR/config.env
  3. $ROOT/run.sh draft                                    → check the note and payload
  3b. $ROOT/run.sh hours                                   → hours logged this week
  4. Optional: alias timesheet='$ROOT/run.sh'
EOF
