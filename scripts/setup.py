#!/usr/bin/env python3
"""One-time setup for the daily timesheet (macOS, Linux, Windows). Safe to run again.

    <python> scripts/setup.py [--standup NAME] [--no-schedule] [--with-mcp]
    <python> scripts/setup.py --uninstall

Creates the config directory (config.env, style.md, holidays.txt), the stable
launcher run.py and the daily schedule. --with-mcp also registers the MCP server
in Claude Code, for installs without the plugin.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

if sys.version_info < (3, 9):
    sys.exit(f"✗ Python 3.9 or later is required; this is {sys.version.split()[0]}.")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mcp"))

import confirm  # noqa: E402
import launcher  # noqa: E402
import scheduler  # noqa: E402
import ts_config  # noqa: E402

DEFAULT_STANDUP = 'STANDUP_NOTE="Daily Standup"'


def say(msg: str) -> None:
    print(msg, flush=True)


def set_config_value(path: Path, key: str, value: str) -> None:
    value = value.replace('"', "")
    text = ts_config.read_text(path)
    line = f'{key}="{value}"' if " " in value else f"{key}={value}"
    if re.search(rf"(?m)^{key}=", text):
        text = re.sub(rf"(?m)^{key}=.*$", lambda _: line, text)
    else:
        text = text.rstrip("\n") + f"\n{line}\n"
    ts_config.write_text(path, text)


def protected_mac_folder(path: Path) -> bool:
    home = Path.home()
    return any(str(path).startswith(str(home / d)) for d in ("Documents", "Desktop", "Downloads"))


def linux_warnings() -> list:
    """What the daily run on Linux needs to show its dialog and notifications."""
    if not sys.platform.startswith("linux"):
        return []
    warnings = []
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        warnings.append("no graphical session in this shell (DISPLAY/WAYLAND_DISPLAY unset). Run setup from "
                        "a terminal on your desktop so the daily run can open the dialog.")
    if not (confirm.gtk_python(need_display=False) or shutil.which("zenity")):
        warnings.append("no dialog found: neither GTK for Python nor zenity can open the confirmation window, so "
                        "the daily run leaves drafts pending for /freshbooks-timesheet:confirm. Install one, e.g. "
                        "sudo apt install python3-gi gir1.2-gtk-3.0")
    if not shutil.which("notify-send"):
        warnings.append("notify-send not found: no desktop notifications. Install it, e.g. "
                        "sudo apt install libnotify-bin")
    return warnings


def windows_warnings() -> list:
    """The Microsoft Store Python keeps what it writes to %APPDATA% in a folder of its own."""
    if not ts_config.IS_WINDOWS or "windowsapps" not in sys.base_prefix.lower():
        return []
    return ["this is the Microsoft Store Python. It saves the config in a different folder than the guide "
            "says. Install Python from python.org or with: winget install Python.Python.3.12. Then set the "
            "plugin's Python command to py, restart Claude Code and run the setup again."]


def setup(args) -> int:
    conf = ts_config.CONFIG_DIR
    if ts_config.IS_MACOS and protected_mac_folder(ROOT):
        say("✗ Move the code outside Documents/Desktop/Downloads: macOS privacy (TCC) blocks scheduled "
            "jobs from reading those folders.")
        return 1

    conf.mkdir(parents=True, exist_ok=True)
    if not ts_config.IS_WINDOWS:
        conf.chmod(0o700)

    config = conf / "config.env"
    if not config.exists():
        shutil.copyfile(ROOT / "config.example.env", config)
        if not ts_config.IS_WINDOWS:
            config.chmod(0o600)
        say(f"✓ config → {config}")
    else:
        say(f"• config already exists: {config}")
    claude = shutil.which("claude")
    if claude and not ts_config.load_config().get("CLAUDE_BIN"):
        set_config_value(config, "CLAUDE_BIN", claude)

    standup = args.standup or os.environ.get("STANDUP_NOTE", "")
    if not standup and sys.stdin and sys.stdin.isatty() and DEFAULT_STANDUP in ts_config.read_text(config):
        standup = input("Name of the daily standup entry [Daily Standup]: ").strip()
    if standup:
        set_config_value(config, "STANDUP_NOTE", standup)
        say(f"✓ standup entry name: {standup}")

    for src, dst in ((ROOT / "mcp" / "style.example.md", conf / "style.md"),
                     (ROOT / "holidays.txt", conf / "holidays.txt")):
        if not dst.exists():
            shutil.copyfile(src, dst)
            say(f"✓ {dst} (edit it to your needs)")

    run_py = launcher.install(ROOT, conf)
    say(f"✓ launcher → {run_py} (points at {ROOT})")

    if args.with_mcp:
        if claude:
            subprocess.run([claude, "mcp", "remove", "-s", "user", "timesheet"], capture_output=True)
            subprocess.run([claude, "mcp", "add", "-s", "user", "timesheet", "--", sys.executable,
                            str(ROOT / "mcp" / "server.py")], check=True, capture_output=True)
            say("✓ MCP server 'timesheet' registered in Claude Code (user scope)")
        else:
            say(f"• claude not found; register later: claude mcp add -s user timesheet -- "
                f'"{sys.executable}" "{ROOT / "mcp" / "server.py"}"')

    if args.no_schedule:
        say("• schedule skipped (--no-schedule)")
    else:
        at = ts_config.load_config().get("SCHEDULE_TIME") or "17:30"
        try:
            say(f"✓ daily schedule, Monday–Friday {at}: {scheduler.install(run_py, at=at)}")
        except Exception as err:
            say(f"✗ could not install the schedule: {err}")

    for warning in linux_warnings() + windows_warnings():
        say(f"• {warning}")

    # PowerShell needs the call operator to run a quoted executable path.
    py = ("& " if ts_config.IS_WINDOWS else "") + f'"{sys.executable}"'
    say(f"""
Next steps:
  1. {py} "{ROOT / 'mcp' / 'freshbooks.py'}" login       → sign in to FreshBooks in your browser
  2. In Claude Code, ask Claude to configure the timesheet: it lists your businesses, projects and
     services and saves your picks (or run freshbooks.py discover and fill {config} by hand)
  3. {py} "{run_py}" draft                               → preview, posts nothing""")
    return 0


def uninstall() -> int:
    try:
        say(f"✓ {scheduler.uninstall()}")
    except Exception as err:
        say(f"✗ could not remove the schedule: {err}")
    for path in launcher.paths():
        if path.exists():
            path.unlink()
    say(f"✓ launcher removed. Your config and drafts are still in {ts_config.CONFIG_DIR}; delete that "
        "folder to remove them.")
    return 0


def main(argv: list | None = None) -> int:
    ts_config.utf8_output()
    ap = argparse.ArgumentParser(description="Timesheet setup")
    ap.add_argument("--standup", help="name of the daily standup entry")
    ap.add_argument("--no-schedule", action="store_true", help="do not install the daily schedule")
    ap.add_argument("--with-mcp", action="store_true", help="register the MCP server in Claude Code")
    ap.add_argument("--uninstall", action="store_true", help="remove the schedule and the launcher")
    args = ap.parse_args(argv)
    return uninstall() if args.uninstall else setup(args)


if __name__ == "__main__":
    sys.exit(main())
