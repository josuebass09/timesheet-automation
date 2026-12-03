#!/usr/bin/env python3
"""SessionStart hook for the timesheet plugin.

1. Keeps ~/.config/timesheet/app pointing at the installed plugin version, so the
   launchd job (which runs app/run.sh) follows plugin updates. Only touches the
   link when setup already created it.
2. Tells the user about drafts waiting for confirmation.

Silent in the scheduled flow's own `claude -p` run, and never fails the session.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def plugin_root() -> Path:
    return Path(os.environ.get("CLAUDE_PLUGIN_ROOT") or Path(__file__).resolve().parents[1]).resolve()


def refresh_link(link: Path, root: Path) -> bool:
    if not link.is_symlink() or link.resolve() == root:
        return False
    tmp = link.with_name(".app.tmp")
    if tmp.is_symlink() or tmp.exists():
        tmp.unlink()
    tmp.symlink_to(root)
    os.replace(tmp, link)
    return True


def main() -> int:
    if os.environ.get("TIMESHEET_HEADLESS"):
        return 0
    root = plugin_root()
    sys.path.insert(0, str(root / "mcp"))
    import timesheet
    import ts_config

    refresh_link(ts_config.CONFIG_DIR / "app", root)
    pending = timesheet.list_pending()
    if pending:
        days = ", ".join(d.isoformat() for d in pending)
        print(json.dumps({
            "systemMessage": f"Timesheet: {len(pending)} draft(s) waiting for confirmation ({days}). "
                             "Run /freshbooks-timesheet:confirm.",
            "hookSpecificOutput": {
                "hookEventName": "SessionStart",
                "additionalContext": f"The timesheet plugin has drafts waiting for confirmation for {days}. "
                                     "If the user brings up their timesheet or hours, offer /freshbooks-timesheet:confirm.",
            },
        }))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as err:  # never break the user's session
        print(f"timesheet hook: {err}", file=sys.stderr)
        sys.exit(0)
