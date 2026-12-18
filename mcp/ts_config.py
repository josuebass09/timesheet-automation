"""Shared configuration and platform helpers: paths, config.env, holidays, file locks."""
from __future__ import annotations

import contextlib
import os
import sys
from datetime import date
from pathlib import Path

IS_WINDOWS = sys.platform == "win32"
IS_MACOS = sys.platform == "darwin"

MCP_DIR = Path(__file__).resolve().parent
ROOT = MCP_DIR.parent


def default_config_dir() -> Path:
    if os.environ.get("TIMESHEET_HOME"):
        return Path(os.environ["TIMESHEET_HOME"])
    if IS_WINDOWS:
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "timesheet"
    return Path.home() / ".config" / "timesheet"


CONFIG_DIR = default_config_dir()

DEFAULTS = {
    "STANDUP_NOTE": "Daily Standup",
    "STANDUP_MINUTES": "30",
    "GENERAL_MINUTES": "450",
    "STANDUP_DAYS": "",  # weekdays with the meeting, e.g. "Tue,Thu"; empty = every workday
    "DAY_START": "09:00",
    "SCHEDULE_TIME": "17:30",
    "FB_REDIRECT_URI": "https://localhost/callback",
    # Sign-in relay (worker/) that holds the shared FreshBooks app's secret. To use your own FreshBooks
    # app instead, sign in with `freshbooks.py auth`: those tokens never go through the relay.
    "FB_AUTH_RELAY": "https://freshbooks-timesheet-auth.josuebass09.workers.dev",
    "TIMESHEET_LANG": "English",
    "BACKFILL_DAYS": "3",
    "CONFIRM_TIMEOUT": "1800",
    "TIMESHEET_LEARN": "true",
    "TIMESHEET_LEARN_EXAMPLES": "3",
    "CLAUDE_BIN": "",
    # Model for the daily note. The alias follows the newest Sonnet the installed Claude Code knows;
    # empty uses the user's default model.
    "CLAUDE_MODEL": "sonnet",
}
ENV_PREFIXES = ("FB_", "STANDUP_", "GENERAL_", "DAY_", "SCHEDULE_", "TIMESHEET_", "CLAUDE_", "BACKFILL_",
                "CONFIRM_")


class ConfigError(RuntimeError):
    """A value in config.env that can't be used. The message says what to fix."""


def read_text(path: Path) -> str:
    return Path(path).read_text(encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    Path(path).write_text(text, encoding="utf-8")


def config_path() -> Path:
    return Path(os.environ.get("TIMESHEET_CONFIG", CONFIG_DIR / "config.env"))


def load_config() -> dict:
    """Defaults < config.env < environment variables."""
    cfg = dict(DEFAULTS)
    path = config_path()
    if path.exists():
        for line in read_text(path).splitlines():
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


def update_config(values: dict) -> Path:
    """Set KEY=VALUE lines in config.env, keeping comments and every other line as they are."""
    for key, value in values.items():
        if not key.replace("_", "").isalnum() or any(c in str(value) for c in '"\n\r'):
            raise ValueError(f"invalid config value for {key}")
    path = config_path()
    lines = read_text(path).splitlines() if path.exists() else []
    pending = dict(values)
    for i, line in enumerate(lines):
        key = line.split("=", 1)[0].strip() if "=" in line and not line.lstrip().startswith("#") else None
        if key in pending:
            lines[i] = _config_line(key, pending.pop(key))
    lines += [_config_line(k, v) for k, v in pending.items()]
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text(path, "\n".join(lines) + "\n")
    return path


def _config_line(key: str, value) -> str:
    value = str(value)
    return f'{key}="{value}"' if any(c in value for c in " #'") else f"{key}={value}"


def claude_projects_dir() -> Path:
    base = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(base) if base else Path.home() / ".claude") / "projects"


def log_path(cfg: dict) -> Path:
    if cfg.get("TIMESHEET_LOG"):
        return Path(cfg["TIMESHEET_LOG"])
    if IS_MACOS:
        return Path.home() / "Library" / "Logs" / "timesheet.log"
    if IS_WINDOWS:
        return CONFIG_DIR / "timesheet.log"
    return Path.home() / ".local" / "state" / "timesheet.log"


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
    for line in read_text(path).splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            try:
                out.add(date.fromisoformat(line))
            except ValueError:
                continue
    return out


def is_workday(day: date, cfg: dict) -> bool:
    return day.isoweekday() <= 5 and day not in holidays(cfg)


WORKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday")


def parse_standup_days(text: str | None) -> tuple:
    """'Tue,Thu' -> (1, 3), numbered like date.weekday(). Empty -> (), which means every workday."""
    days = set()
    for part in str(text or "").replace(",", " ").replace(";", " ").split():
        found = [i for i, name in enumerate(WORKDAYS) if len(part) >= 3 and name.startswith(part.lower())]
        if not found:
            raise ConfigError(f"STANDUP_DAYS has '{part}', which is not a workday. Use names such as Tue,Thu "
                              "(Monday to Friday), or leave it empty for every workday.")
        days.update(found)
    return tuple(sorted(days))


def format_standup_days(days: tuple) -> str:
    """(1, 3) -> 'Tue,Thu'."""
    return ",".join(WORKDAYS[i][:3].title() for i in days)


def day_minutes(cfg: dict, day: date) -> tuple:
    """config.env's (Meetings, General) minutes for `day`.

    On a day outside STANDUP_DAYS there is no meeting and its minutes go to General, so every
    workday adds up to the same total.
    """
    meeting, general = int(cfg["STANDUP_MINUTES"]), int(cfg["GENERAL_MINUTES"])
    days = parse_standup_days(cfg.get("STANDUP_DAYS"))
    if days and day.weekday() not in days:
        return 0, meeting + general
    return meeting, general


def expected_seconds(cfg: dict) -> int:
    return (int(cfg["STANDUP_MINUTES"]) + int(cfg["GENERAL_MINUTES"])) * 60


# ── Cross-platform file locks ─────────────────────────────────────────────────

def _lock(fh, blocking: bool) -> bool:
    if IS_WINDOWS:
        import msvcrt

        fh.seek(0)
        try:
            msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK if blocking else msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            if blocking:
                raise
            return False
    import fcntl

    try:
        fcntl.flock(fh, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        return True
    except BlockingIOError:
        return False


def _unlock(fh) -> None:
    if IS_WINDOWS:
        import msvcrt

        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        fcntl.flock(fh, fcntl.LOCK_UN)


@contextlib.contextmanager
def file_lock(path: Path):
    """Exclusive lock held for the duration of the block (waits for other holders)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+") as fh:
        _lock(fh, blocking=True)
        try:
            yield
        finally:
            _unlock(fh)


def try_lock(path: Path):
    """Non-blocking lock for the whole process lifetime. Returns the open handle, or None if taken."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fh = open(path, "a+")
    if _lock(fh, blocking=False):
        return fh
    fh.close()
    return None
