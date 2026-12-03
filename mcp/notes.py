"""Note instructions shared by the MCP server, the skill and the scheduled flow.

note_format.md holds the rules; the style examples come from
~/.config/timesheet/style.md when present, else style.example.md.
"""
from __future__ import annotations

import json

import ts_config

MARKER = "[timesheet-automation]"


def note_format() -> str:
    return ts_config.read_text(ts_config.MCP_DIR / "note_format.md")


def style_path():
    user = ts_config.CONFIG_DIR / "style.md"
    return user if user.exists() else ts_config.MCP_DIR / "style.example.md"


def instructions() -> str:
    return note_format().rstrip() + "\n\n## Style examples\n\n" + ts_config.read_text(style_path()).strip() + "\n"


def headless_prompt(activity: dict) -> str:
    """Prompt for `claude -p`. Starts with MARKER so digest.py ignores the run itself."""
    return (
        f"{MARKER} Write the timesheet note for {activity['date']} from the activity digest below. "
        "Do not use any tools.\n\n"
        f"{instructions()}\n"
        "## Output\n\n"
        "Return only this JSON object, with no code fence and no other text. Separate lines with \\n:\n\n"
        '{"note": "Tickets: ...\\nPR reviews: ...", "skip": false, "reason": ""}\n\n'
        'With no work activity return {"note": "", "skip": true, "reason": "<short reason>"}.\n\n'
        "## Activity digest\n\n"
        + json.dumps(activity, ensure_ascii=False, indent=1)
    )
