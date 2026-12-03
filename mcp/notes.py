"""Note instructions shared by the MCP server, the skill and the scheduled flow.

note_format.md holds the rules; the style examples come from
~/.config/timesheet/style.md when present, else style.example.md. When the user
publishes a note they edited, the drafted and published versions are kept in
adjustments.jsonl and the most recent pairs are added to the instructions, so new
notes follow the user's corrections.
"""
from __future__ import annotations

import json
from pathlib import Path

import confirm
import ts_config

MARKER = "[timesheet-automation]"


def note_format() -> str:
    return ts_config.read_text(ts_config.MCP_DIR / "note_format.md")


def style_path():
    user = ts_config.CONFIG_DIR / "style.md"
    return user if user.exists() else ts_config.MCP_DIR / "style.example.md"


ADJUSTMENTS_KEEP = 50


def adjustments_path() -> Path:
    return ts_config.CONFIG_DIR / "adjustments.jsonl"


def learning_on(cfg: dict) -> bool:
    return str(cfg.get("TIMESHEET_LEARN", "true")).strip().lower() not in ("0", "false", "no", "off")


def load_adjustments() -> list:
    path = adjustments_path()
    if not path.exists():
        return []
    items = []
    for line in ts_config.read_text(path).splitlines():
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict) and item.get("ai") and item.get("final"):
            items.append(item)
    return items


def record_adjustment(cfg: dict, day, drafted: str | None, published: str) -> bool:
    """Keep a drafted -> published pair when the user changed the note. Returns True if kept."""
    if not learning_on(cfg) or not drafted or not published:
        return False
    drafted, published = confirm.normalize(drafted), confirm.normalize(published)
    if drafted == published:
        return False
    lines = [json.dumps(i, ensure_ascii=False) for i in load_adjustments()]
    lines.append(json.dumps({"date": str(day), "ai": drafted, "final": published}, ensure_ascii=False))
    path = adjustments_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    ts_config.write_text(path, "\n".join(lines[-ADJUSTMENTS_KEEP:]) + "\n")
    return True


def recent_adjustments(cfg: dict) -> list:
    if not learning_on(cfg):
        return []
    try:
        limit = max(0, int(cfg.get("TIMESHEET_LEARN_EXAMPLES") or 3))
    except ValueError:
        limit = 3
    return list(reversed(load_adjustments()[-limit:])) if limit else []


def instructions(cfg: dict | None = None) -> str:
    cfg = ts_config.load_config() if cfg is None else cfg
    text = note_format().rstrip() + "\n\n## Style examples\n\n" + ts_config.read_text(style_path()).strip() + "\n"
    pairs = recent_adjustments(cfg)
    if pairs:
        text += ("\n## The user's recent corrections\n\n"
                 "Notes drafted for the user and the version they published after editing, most recent first. "
                 "Apply the same kind of changes to the new note (wording, level of detail, what to leave out, "
                 "order, format). Do not copy their content: only the work in today's activity counts.\n")
        for pair in pairs:
            text += f"\n### {pair.get('date', '')}\n\nDrafted:\n{pair['ai']}\n\nPublished:\n{pair['final']}\n"
    return text


def headless_prompt(activity: dict, cfg: dict | None = None) -> str:
    """Prompt for `claude -p`. Starts with MARKER so digest.py ignores the run itself."""
    return (
        f"{MARKER} Write the timesheet note for {activity['date']} from the activity digest below. "
        "Do not use any tools.\n\n"
        f"{instructions(cfg)}\n"
        "## Output\n\n"
        "Return only this JSON object, with no code fence and no other text. Separate lines with \\n:\n\n"
        '{"note": "Tickets: ...\\nPR reviews: ...", "skip": false, "reason": ""}\n\n'
        'With no work activity return {"note": "", "skip": true, "reason": "<short reason>"}.\n\n'
        "## Activity digest\n\n"
        + json.dumps(activity, ensure_ascii=False, indent=1)
    )
