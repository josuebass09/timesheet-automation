"""Shared configuration: config.env loading, paths, holidays and workday checks."""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path

MCP_DIR = Path(__file__).resolve().parent
ROOT = MCP_DIR.parent
CONFIG_DIR = Path(os.environ.get("TIMESHEET_HOME", Path.home() / ".config" / "timesheet"))

DEFAULTS = {
    "STANDUP_NOTE": "Daily Standup",
    "STANDUP_MINUTES": "30",
    "GENERAL_MINUTES": "450",
    "DAY_START": "09:00",
    "FB_REDIRECT_URI": "https://localhost/callback",
    "TIMESHEET_LANG": "English",
    "BACKFILL_DAYS": "3",
    "CONFIRM_TIMEOUT": "1800",
    "CLAUDE_BIN": "",
    "CLAUDE_MODEL": "",
}
ENV_PREFIXES = ("FB_", "STANDUP_", "GENERAL_", "DAY_", "TIMESHEET_", "CLAUDE_", "BACKFILL_", "CONFIRM_")


def config_path() -> Path:
    return Path(os.environ.get("TIMESHEET_CONFIG", CONFIG_DIR / "config.env"))


def load_config() -> dict:
    """Defaults < config.env < environment variables."""
    cfg = dict(DEFAULTS)
    path = config_path()
    if path.exists():
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            value = value.strip().strip('"').strip("'")
            if value or key.strip() not in cfg:
                cfg[key.strip()] = value
    for key, value in os.environ.items():
        if key.startswith(ENV_PREFIXES) and value:
            cfg[key] = value
    return cfg


def holidays_path(cfg: dict) -> Path:
    if cfg.get("TIMESHEET_HOLIDAYS"):
        return Path(cfg["TIMESHEET_HOLIDAYS"])
    user = CONFIG_DIR / "holidays.txt"
    return user if user.exists() else ROOT / "holidays.txt"


def holidays(cfg: dict) -> set:
    path = holidays_path(cfg)
    if not path.exists():
        return set()
    out = set()
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            try:
                out.add(date.fromisoformat(line))
            except ValueError:
                continue
    return out


def is_workday(day: date, cfg: dict) -> bool:
    return day.isoweekday() <= 5 and day not in holidays(cfg)


def expected_seconds(cfg: dict) -> int:
    return (int(cfg["STANDUP_MINUTES"]) + int(cfg["GENERAL_MINUTES"])) * 60
