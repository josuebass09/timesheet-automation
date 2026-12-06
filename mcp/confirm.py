"""Ask the user to approve (and optionally edit) a timesheet note before it is posted.

Each platform gets a native dialog with the note in an editable field and
Publish / Later / Skip buttons:

    macOS    osascript (AppleScript `display dialog`)
    Windows  PowerShell + Windows Forms
    Linux    zenity (GNOME/Cinnamon/most desktops)

Without a dialog it falls back to a terminal prompt when attached to a TTY, and
otherwise answers "later" so nothing is posted. TIMESHEET_CONFIRM=publish|later|skip
bypasses the prompt (tests only).

User text never becomes part of a script: it travels through argv (macOS),
environment variables (Windows) or a temporary file (Linux).
"""
from __future__ import annotations

import base64
import os
import shutil
import subprocess
import sys
import tempfile

PUBLISH, LATER, SKIP = "publish", "later", "skip"

MAC_DIALOG = [
    "on askUser(promptText, theNote, secs)",
    "  activate",
    '  return display dialog promptText default answer theNote buttons {"Skip", "Later", "Publish"} '
    'default button "Publish" with title "Timesheet" giving up after secs',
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
    'default button "Publish" with title "Timesheet" giving up after secs',
    "      end tell",
    "    on error errMsg2 number errNum2",
    '      if errNum2 is -128 then return "LATER"',
    "      error errMsg2 number errNum2",
    "    end try",
    "  end try",
    '  set theText to ""',
    '  try',
    '    set theText to text returned of r',
    '  end try',
    '  if gave up of r then return "LATER" & linefeed & theText',
    '  if button returned of r is "Skip" then return "SKIP"',
    '  if button returned of r is "Later" then return "LATER" & linefeed & theText',
    '  return "PUBLISH" & linefeed & theText',
    "end run",
]

MAC_NOTIFY = [
    "on run argv",
    "  display notification (item 2 of argv) with title (item 1 of argv)",
    "end run",
]

WINDOWS_DIALOG = r"""
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$form = New-Object System.Windows.Forms.Form
$form.Text = 'Timesheet'
$form.ClientSize = New-Object System.Drawing.Size(640, 440)
$form.StartPosition = 'CenterScreen'
$form.TopMost = $true
$form.FormBorderStyle = 'FixedDialog'
$form.MaximizeBox = $false
$label = New-Object System.Windows.Forms.Label
$label.Text = $env:TS_PROMPT
$label.SetBounds(12, 10, 616, 64)
$box = New-Object System.Windows.Forms.TextBox
$box.Multiline = $true
$box.ScrollBars = 'Vertical'
$box.WordWrap = $true
$box.AcceptsReturn = $true
$box.Text = ($env:TS_NOTE -replace "`r?`n", "`r`n")
$box.SetBounds(12, 80, 616, 300)
$form.Controls.AddRange(@($label, $box))
$buttons = @(@('Skip', 'Abort', 12), @('Later', 'Cancel', 422), @('Publish', 'OK', 528))
foreach ($b in $buttons) {
  $btn = New-Object System.Windows.Forms.Button
  $btn.Text = $b[0]
  $btn.DialogResult = [System.Windows.Forms.DialogResult]$b[1]
  $btn.SetBounds($b[2], 396, 100, 30)
  $form.Controls.Add($btn)
  if ($b[0] -eq 'Publish') { $form.AcceptButton = $btn }
  if ($b[0] -eq 'Later') { $form.CancelButton = $btn }
}
$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = [int]$env:TS_TIMEOUT * 1000
$timer.Add_Tick({ $timer.Stop(); $form.DialogResult = [System.Windows.Forms.DialogResult]::Cancel; $form.Close() })
$timer.Start()
$result = $form.ShowDialog()
$timer.Stop()
if ($result -eq [System.Windows.Forms.DialogResult]::OK) { [Console]::Out.Write("PUBLISH`n" + $box.Text) }
elseif ($result -eq [System.Windows.Forms.DialogResult]::Abort) { [Console]::Out.Write('SKIP') }
else { [Console]::Out.Write("LATER`n" + $box.Text) }
"""

WINDOWS_NOTIFY = r"""
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$n = New-Object System.Windows.Forms.NotifyIcon
$n.Icon = [System.Drawing.SystemIcons]::Information
$n.Visible = $true
$n.ShowBalloonTip(10000, $env:TS_TITLE, $env:TS_MESSAGE, 'Info')
Start-Sleep -Seconds 8
$n.Dispose()
"""


def normalize(note: str) -> str:
    """Trim lines and collapse inner spaces; keep single blank lines between sections."""
    out = []
    for line in note.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = " ".join(line.split())
        if line or (out and out[-1]):
            out.append(line)
    while out and not out[-1]:
        out.pop()
    return "\n".join(out)


def prompt_text(day: str, cfg: dict) -> str:
    standup_h = int(cfg["STANDUP_MINUTES"]) / 60
    general_h = int(cfg["GENERAL_MINUTES"]) / 60
    return (f"FreshBooks · {day}\n"
            f"{cfg['STANDUP_NOTE']} {standup_h:g} h + General {general_h:g} h\n\n"
            "Review or edit the General note, then Publish. "
            "Later keeps it pending; Skip means no entries for this day.")


def has_display() -> bool:
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def ask(day: str, note: str, cfg: dict) -> tuple:
    """Return (action, note) where action is publish / later / skip."""
    forced = os.environ.get("TIMESHEET_CONFIRM", "").lower()
    if forced in (PUBLISH, LATER, SKIP):
        return forced, note
    secs = int(cfg.get("CONFIRM_TIMEOUT") or 1800)
    if sys.platform == "darwin":
        return _ask_macos(day, note, cfg, secs)
    if sys.platform == "win32":
        return _ask_windows(day, note, cfg, secs)
    if has_display() and shutil.which("zenity"):
        return _ask_zenity(day, note, cfg, secs)
    if sys.stdin and sys.stdin.isatty() and sys.stdout and sys.stdout.isatty():
        return _ask_terminal(day, note, cfg)
    return LATER, note


def _parse(out: str, note: str) -> tuple:
    """Dialog output -> (action, note). PUBLISH and LATER carry the (possibly edited) text."""
    out = out.replace("\r\n", "\n").rstrip("\n")
    if out.startswith("PUBLISH"):
        edited = normalize(out[len("PUBLISH"):])
        return (PUBLISH, edited) if edited else (LATER, note)
    if out.startswith("LATER"):
        return LATER, normalize(out[len("LATER"):]) or note
    return (SKIP if out.strip() == "SKIP" else LATER), note


def _osascript(lines: list, args: list, timeout: int) -> subprocess.CompletedProcess:
    cmd = ["osascript"]
    for line in lines:
        cmd += ["-e", line]
    return subprocess.run(cmd + args, capture_output=True, text=True, encoding="utf-8", timeout=timeout,
                          stdin=subprocess.DEVNULL)


def _powershell(script: str, env: dict, timeout: int, wait: bool = True):
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    cmd = ["powershell.exe", "-NoProfile", "-NonInteractive", "-STA", "-ExecutionPolicy", "Bypass",
           "-EncodedCommand", encoded]
    full_env = dict(os.environ, **env)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if not wait:
        return subprocess.Popen(cmd, env=full_env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, creationflags=flags)
    return subprocess.run(cmd, env=full_env, capture_output=True, text=True, encoding="utf-8",
                          timeout=timeout, stdin=subprocess.DEVNULL, creationflags=flags)


def _ask_macos(day: str, note: str, cfg: dict, secs: int) -> tuple:
    res = _osascript(MAC_DIALOG, [prompt_text(day, cfg), note, str(secs)], timeout=secs + 120)
    if res.returncode != 0:
        raise RuntimeError(f"confirmation dialog failed: {res.stderr.strip()}")
    return _parse(res.stdout, note)


def _ask_windows(day: str, note: str, cfg: dict, secs: int) -> tuple:
    env = {"TS_PROMPT": prompt_text(day, cfg), "TS_NOTE": note, "TS_TIMEOUT": str(secs)}
    res = _powershell(WINDOWS_DIALOG, env, timeout=secs + 120)
    if res.returncode != 0:
        raise RuntimeError(f"confirmation dialog failed: {res.stderr.strip()[:300]}")
    return _parse(res.stdout, note)


def _zenity(args: list, secs: int) -> subprocess.CompletedProcess:
    return subprocess.run(["zenity", *args, f"--timeout={secs}"], capture_output=True, text=True,
                          encoding="utf-8", timeout=secs + 120, stdin=subprocess.DEVNULL)


def _ask_zenity(day: str, note: str, cfg: dict, secs: int) -> tuple:
    """Two steps: zenity --text-info only returns the edited text on its OK button.

    1. Edit the note: Continue / Later / Skip.
    2. After Continue: Publish / Save for later. Both keep the edits.
    """
    standup_h = int(cfg["STANDUP_MINUTES"]) / 60
    general_h = int(cfg["GENERAL_MINUTES"]) / 60
    title = f"Timesheet {day}: {cfg['STANDUP_NOTE']} {standup_h:g} h + General {general_h:g} h"
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as fh:
        fh.write(note)
        path = fh.name
    try:
        res = _zenity(["--text-info", "--editable", f"--filename={path}", f"--title={title}",
                       "--width=680", "--height=460", "--ok-label=Continue", "--cancel-label=Later",
                       "--extra-button=Skip"], secs)
    finally:
        os.unlink(path)
    if res.returncode == 1 and res.stdout.strip() == "Skip":
        return SKIP, note
    edited = normalize(res.stdout) if res.returncode == 0 else ""
    if not edited:
        return LATER, note  # Later, closed, or timed out (zenity's timeout output is unreliable)
    question = _zenity(["--question", f"--title={title}", f"--text=Publish the note for {day} now?",
                        "--ok-label=Publish", "--cancel-label=Save for later"], secs)
    return (PUBLISH if question.returncode == 0 else LATER), edited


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
            with tempfile.NamedTemporaryFile("w+", suffix=".txt", delete=False, encoding="utf-8") as fh:
                fh.write(note)
                path = fh.name
            default_editor = "notepad" if sys.platform == "win32" else "nano"
            subprocess.run([os.environ.get("EDITOR", default_editor), path])
            with open(path, encoding="utf-8") as fh:
                note = normalize(fh.read()) or note
            os.unlink(path)


def notify(message: str, title: str = "Timesheet") -> None:
    message = message[:230]
    try:
        if sys.platform == "darwin":
            _osascript(MAC_NOTIFY, [title, message], timeout=15)
        elif sys.platform == "win32":
            _powershell(WINDOWS_NOTIFY, {"TS_TITLE": title, "TS_MESSAGE": message}, timeout=30, wait=False)
        elif has_display() and shutil.which("notify-send"):
            subprocess.run(["notify-send", title, message], timeout=15, capture_output=True)
    except (OSError, subprocess.SubprocessError):
        pass
