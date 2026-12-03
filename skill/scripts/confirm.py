"""Ask the user to approve (and optionally edit) a timesheet note before it is posted.

macOS: native dialog with the note in an editable field and Publish / Later / Skip.
Elsewhere: terminal prompt when attached to a TTY, otherwise "later".
TIMESHEET_CONFIRM=publish|later|skip bypasses the prompt (tests only).

All text reaches AppleScript through argv, never by string interpolation.
"""
from __future__ import annotations

import os
import platform
import subprocess
import sys
import tempfile

PUBLISH, LATER, SKIP = "publish", "later", "skip"

DIALOG_SCRIPT = [
    "on askUser(promptText, theNote, secs)",
    "  activate",
    '  return display dialog promptText default answer theNote buttons {"Skip", "Later", "Publish"} '
    'default button "Publish" cancel button "Later" with title "Timesheet" giving up after secs',
    "end askUser",
    "on run argv",
    "  set promptText to item 1 of argv",
    "  set theNote to item 2 of argv",
    "  set secs to (item 3 of argv) as integer",
    "  try",
    "    set r to askUser(promptText, theNote, secs)",
    "  on error errMsg number errNum",
    '    if errNum is -128 then return "LATER"',
    "    if errNum is not -1713 then error errMsg number errNum",
    "    try",
    '      tell application "System Events"',
    "        activate",
    '        set r to display dialog promptText default answer theNote buttons {"Skip", "Later", "Publish"} '
    'default button "Publish" cancel button "Later" with title "Timesheet" giving up after secs',
    "      end tell",
    "    on error errMsg2 number errNum2",
    '      if errNum2 is -128 then return "LATER"',
    "      error errMsg2 number errNum2",
    "    end try",
    "  end try",
    '  if gave up of r then return "LATER"',
    '  if button returned of r is "Skip" then return "SKIP"',
    '  return "PUBLISH" & linefeed & (text returned of r)',
    "end run",
]

NOTIFY_SCRIPT = [
    "on run argv",
    "  display notification (item 2 of argv) with title (item 1 of argv)",
    "end run",
]


def _osascript(lines: list, args: list, timeout: int) -> subprocess.CompletedProcess:
    cmd = ["osascript"]
    for line in lines:
        cmd += ["-e", line]
    return subprocess.run(cmd + args, capture_output=True, text=True, timeout=timeout,
                          stdin=subprocess.DEVNULL)


def normalize(note: str) -> str:
    lines = (" ".join(l.split()) for l in note.replace("\r\n", "\n").replace("\r", "\n").split("\n"))
    return "\n".join(l for l in lines if l)


def prompt_text(day: str, cfg: dict) -> str:
    standup_h = int(cfg["STANDUP_MINUTES"]) / 60
    general_h = int(cfg["GENERAL_MINUTES"]) / 60
    return (f"FreshBooks · {day}\n"
            f"{cfg['STANDUP_NOTE']} {standup_h:g} h + General {general_h:g} h\n\n"
            "Review or edit the General note, then Publish. "
            "Later keeps it pending; Skip means no entries for this day.")


def ask(day: str, note: str, cfg: dict) -> tuple:
    """Return (action, note) where action is publish / later / skip."""
    forced = os.environ.get("TIMESHEET_CONFIRM", "").lower()
    if forced in (PUBLISH, LATER, SKIP):
        return forced, note
    if platform.system() == "Darwin":
        return _ask_macos(day, note, cfg)
    if sys.stdin.isatty() and sys.stdout.isatty():
        return _ask_terminal(day, note, cfg)
    return LATER, note


def _ask_macos(day: str, note: str, cfg: dict) -> tuple:
    secs = int(cfg.get("CONFIRM_TIMEOUT") or 1800)
    res = _osascript(DIALOG_SCRIPT, [prompt_text(day, cfg), note, str(secs)], timeout=secs + 120)
    if res.returncode != 0:
        raise RuntimeError(f"confirmation dialog failed: {res.stderr.strip()}")
    out = res.stdout.rstrip("\n")
    if out.startswith("PUBLISH"):
        edited = normalize(out[len("PUBLISH"):])
        return (PUBLISH, edited) if edited else (LATER, note)
    return (SKIP if out == "SKIP" else LATER), note


def _ask_terminal(day: str, note: str, cfg: dict) -> tuple:
    while True:
        print(f"\n{prompt_text(day, cfg)}\n\n{note}\n")
        choice = input("[p]ublish / [e]dit / [l]ater / [s]kip: ").strip().lower()[:1]
        if choice == "p":
            return PUBLISH, note
        if choice == "s":
            return SKIP, note
        if choice == "l":
            return LATER, note
        if choice == "e":
            with tempfile.NamedTemporaryFile("w+", suffix=".txt", delete=False) as fh:
                fh.write(note)
                path = fh.name
            subprocess.run([os.environ.get("EDITOR", "nano"), path])
            with open(path) as fh:
                note = normalize(fh.read()) or note
            os.unlink(path)


def notify(message: str, title: str = "Timesheet") -> None:
    try:
        if platform.system() == "Darwin":
            _osascript(NOTIFY_SCRIPT, [title, message[:230]], timeout=15)
        elif os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
            subprocess.run(["notify-send", title, message[:230]], timeout=15, capture_output=True)
    except (OSError, subprocess.SubprocessError):
        pass
