"""Ask the user to approve (and optionally edit) a timesheet before it is posted.

Each platform gets one native window with the day's two entries, each with its
length in hours on the right, and Publish / Later / Skip buttons:

    Meetings  [editable note           ]  Hours [0.5]
    General   [editable note, the draft]  Hours [7.5]

Both notes take several lines.

    macOS    osascript (AppleScript with AppKit: an alert with those fields)
    Windows  PowerShell + Windows Forms
    Linux    GTK 3 through PyGObject (python3-gi, on most desktops), run by the
             system Python; without it, zenity in two steps: the note, then a
             form with the Meetings note (one line there) and the hours

Without a dialog it falls back to a terminal prompt when attached to a TTY, and
otherwise answers "later" so nothing is posted. TIMESHEET_CONFIRM=publish|later|skip
bypasses the prompt (tests only).

User text never becomes part of a script: it travels through argv (macOS),
environment variables (Windows), stdin (GTK) or a temporary file and argv (zenity).
"""
from __future__ import annotations

import base64
import html
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import date

import ts_config

PUBLISH, LATER, SKIP = "publish", "later", "skip"

# The dialogs return their fields joined by this character (ASCII record separator),
# which nobody types into a timesheet.
SEP = "\x1e"
FIELDS = (("meeting_note", "Meetings note"), ("meeting_hours", "Meetings hours"),
          ("general_hours", "General hours"))
MAX_DAY_MINUTES = 24 * 60

MAC_DIALOG = [
    'use AppleScript version "2.4"',
    'use framework "Foundation"',
    'use framework "AppKit"',
    "use scripting additions",
    "on addLabel(theView, theText, x, y, w)",
    "  set theLabel to current application's NSTextField's labelWithString:theText",
    "  theLabel's setFrame:{{x, y}, {w, 20}}",
    "  theView's addSubview:theLabel",
    "end addLabel",
    "on addField(theView, theText, x, y, w)",
    "  set theField to current application's NSTextField's textFieldWithString:theText",
    "  theField's setFrame:{{x, y}, {w, 24}}",
    "  theView's addSubview:theField",
    "  return theField",
    "end addField",
    "on addTextArea(theView, theText, x, y, w, h)",
    "  set ca to current application",
    "  set theScroll to ca's NSTextView's scrollableTextView()",
    "  theScroll's setFrame:{{x, y}, {w, h}}",
    "  theScroll's setBorderType:(ca's NSBezelBorder)",
    "  set theTextView to theScroll's documentView()",
    "  theTextView's setRichText:false",
    "  theTextView's setAllowsUndo:true",
    "  theTextView's setAutomaticQuoteSubstitutionEnabled:false",
    "  theTextView's setAutomaticDashSubstitutionEnabled:false",
    "  theTextView's setAutomaticTextReplacementEnabled:false",
    "  theTextView's setFont:(ca's NSFont's systemFontOfSize:13)",
    "  theTextView's setString:theText",
    "  theView's addSubview:theScroll",
    "  return theTextView",
    "end addTextArea",
    "on addEditMenu(theApp)",
    "  set ca to current application",
    '  set mainMenu to ca\'s NSMenu\'s alloc()\'s initWithTitle:"Timesheet"',
    '  mainMenu\'s addItemWithTitle:"Timesheet" action:(missing value) keyEquivalent:""',
    '  set editItem to mainMenu\'s addItemWithTitle:"Edit" action:(missing value) keyEquivalent:""',
    '  set editMenu to ca\'s NSMenu\'s alloc()\'s initWithTitle:"Edit"',
    '  editMenu\'s addItemWithTitle:"Undo" action:"undo:" keyEquivalent:"z"',
    '  editMenu\'s addItemWithTitle:"Redo" action:"redo:" keyEquivalent:"Z"',
    '  editMenu\'s addItemWithTitle:"Cut" action:"cut:" keyEquivalent:"x"',
    '  editMenu\'s addItemWithTitle:"Copy" action:"copy:" keyEquivalent:"c"',
    '  editMenu\'s addItemWithTitle:"Paste" action:"paste:" keyEquivalent:"v"',
    '  editMenu\'s addItemWithTitle:"Select All" action:"selectAll:" keyEquivalent:"a"',
    "  mainMenu's setSubmenu:editMenu forItem:editItem",
    "  theApp's setMainMenu:mainMenu",
    "end addEditMenu",
    "on run argv",
    "  set ca to current application",
    "  set promptText to item 1 of argv",
    "  set theNote to item 2 of argv",
    "  set secs to (item 6 of argv) as integer",
    "  set theApp to ca's NSApplication's sharedApplication()",
    "  theApp's setActivationPolicy:(ca's NSApplicationActivationPolicyAccessory)",
    "  my addEditMenu(theApp)",
    "  set theAlert to ca's NSAlert's alloc()'s init()",
    '  theAlert\'s setMessageText:"Timesheet"',
    "  theAlert's setInformativeText:promptText",
    '  theAlert\'s addButtonWithTitle:"Publish"',
    '  set laterButton to theAlert\'s addButtonWithTitle:"Later"',
    "  laterButton's setKeyEquivalent:(character id 27)",
    '  theAlert\'s addButtonWithTitle:"Skip"',
    "  set theView to ca's NSView's alloc()'s initWithFrame:{{0, 0}, {640, 360}}",
    '  my addLabel(theView, "Meetings", 0, 338, 70)',
    "  set meetingView to my addTextArea(theView, item 3 of argv, 74, 290, 440, 70)",
    '  my addLabel(theView, "Hours", 524, 338, 44)',
    "  set meetingHoursField to my addField(theView, item 4 of argv, 572, 336, 68)",
    '  my addLabel(theView, "General", 0, 256, 70)',
    '  my addLabel(theView, "Hours", 524, 256, 44)',
    "  set generalHoursField to my addField(theView, item 5 of argv, 572, 254, 68)",
    "  set noteView to my addTextArea(theView, theNote, 74, 0, 440, 278)",
    "  theAlert's setAccessoryView:theView",
    "  theAlert's layout()",
    "  theAlert's |window|()'s setInitialFirstResponder:noteView",
    "  theApp's activateIgnoringOtherApps:true",
    # The timer fires inside the alert's modal loop and ends it like "giving up after".
    '  theApp\'s performSelector:"abortModal" withObject:(missing value) afterDelay:secs '
    "inModes:{ca's NSModalPanelRunLoopMode}",
    "  set buttonCode to (theAlert's runModal()) as integer",
    "  if buttonCode is 1002 then return \"SKIP\"",
    "  set fieldSep to character id 30",
    "  set theFields to fieldSep & ((meetingView's |string|()) as text) & fieldSep & "
    "((meetingHoursField's stringValue()) as text) & fieldSep & "
    "((generalHoursField's stringValue()) as text) & fieldSep & ((noteView's |string|()) as text)",
    '  if buttonCode is 1000 then return "PUBLISH" & theFields',
    '  return "LATER" & theFields',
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
$form.ClientSize = New-Object System.Drawing.Size(760, 502)
$form.StartPosition = 'CenterScreen'
$form.TopMost = $true
$form.FormBorderStyle = 'FixedDialog'
$form.MaximizeBox = $false
function Add-Label($text, $x, $y, $w, $h) {
  $label = New-Object System.Windows.Forms.Label
  $label.Text = $text
  $label.SetBounds($x, $y, $w, $h)
  $form.Controls.Add($label)
}
function Add-TextArea($text, $x, $y, $w, $h) {
  $area = New-Object System.Windows.Forms.TextBox
  $area.Multiline = $true
  $area.ScrollBars = 'Vertical'
  $area.WordWrap = $true
  $area.AcceptsReturn = $true
  $area.Text = ($text -replace "`r?`n", "`r`n")
  $area.SetBounds($x, $y, $w, $h)
  $form.Controls.Add($area)
  return $area
}
function Add-Field($text, $x, $y, $w) {
  $field = New-Object System.Windows.Forms.TextBox
  $field.Text = $text
  $field.SetBounds($x, $y, $w, 24)
  $form.Controls.Add($field)
  return $field
}
Add-Label $env:TS_PROMPT 12 10 736 48
Add-Label 'Meetings' 12 66 72 20
$meeting = Add-TextArea $env:TS_MEETING_NOTE 88 63 520 64
Add-Label 'Hours' 620 66 46 20
$meetingHours = Add-Field $env:TS_MEETING_HOURS 668 63 80
Add-Label 'General' 12 140 72 20
Add-Label 'Hours' 620 140 46 20
$generalHours = Add-Field $env:TS_GENERAL_HOURS 668 137 80
$box = Add-TextArea $env:TS_NOTE 88 137 520 310
$form.ActiveControl = $box
$buttons = @(@('Skip', 'Abort', 12), @('Later', 'Cancel', 542), @('Publish', 'OK', 648))
foreach ($b in $buttons) {
  $btn = New-Object System.Windows.Forms.Button
  $btn.Text = $b[0]
  $btn.DialogResult = [System.Windows.Forms.DialogResult]$b[1]
  $btn.SetBounds($b[2], 460, 100, 30)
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
$sep = [string][char]30
$fields = $sep + $meeting.Text + $sep + $meetingHours.Text + $sep + $generalHours.Text + $sep + $box.Text
if ($result -eq [System.Windows.Forms.DialogResult]::OK) { [Console]::Out.Write('PUBLISH' + $fields) }
elseif ($result -eq [System.Windows.Forms.DialogResult]::Abort) { [Console]::Out.Write('SKIP') }
else { [Console]::Out.Write('LATER' + $fields) }
"""

# Linux: run with a Python that has PyGObject (usually the system's), reading JSON on stdin.
GTK_IMPORT = "import gi; gi.require_version('Gtk', '3.0'); from gi.repository import Gtk"
GTK_PROBE = GTK_IMPORT + "; raise SystemExit(0 if Gtk.init_check([])[0] else 3)"  # also needs a display
GTK_DIALOG = r"""
import json, sys
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk

data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
SKIP, LATER, PUBLISH = 1, 2, 3
dialog = Gtk.Dialog(title=data["title"])
dialog.set_default_size(760, 480)
dialog.set_position(Gtk.WindowPosition.CENTER)
dialog.set_keep_above(True)
for text, code in (("Skip", SKIP), ("Later", LATER), ("Publish", PUBLISH)):
    dialog.add_button(text, code)
dialog.set_default_response(PUBLISH)
area = dialog.get_content_area()
area.set_spacing(10)
area.set_border_width(12)
prompt = Gtk.Label(label=data["prompt"], xalign=0)
prompt.set_line_wrap(True)
area.pack_start(prompt, False, False, 0)
grid = Gtk.Grid(row_spacing=8, column_spacing=8)
area.pack_start(grid, True, True, 0)


def label(text, column, row):
    widget = Gtk.Label(label=text, xalign=0, valign=Gtk.Align.START, margin_top=8)
    grid.attach(widget, column, row, 1, 1)


def entry(text, column, row):
    widget = Gtk.Entry(text=text, width_chars=6, activates_default=True, valign=Gtk.Align.START)
    grid.attach(widget, column, row, 1, 1)
    return widget


def text_area(text, column, row, height):
    scroll = Gtk.ScrolledWindow(hexpand=True, vexpand=not height, shadow_type=Gtk.ShadowType.IN)
    scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    if height:
        scroll.set_min_content_height(height)
    view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, left_margin=6, right_margin=6, top_margin=4,
                        bottom_margin=4)
    view.get_buffer().set_text(text)
    scroll.add(view)
    grid.attach(scroll, column, row, 1, 1)
    return view


def text_of(view):
    buffer = view.get_buffer()
    return buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False)


label("Meetings", 0, 0)
meeting = text_area(data["meeting_note"], 1, 0, 64)
label("Hours", 2, 0)
meeting_hours = entry(data["meeting_hours"], 3, 0)
label("General", 0, 1)
view = text_area(data["note"], 1, 1, 0)
label("Hours", 2, 1)
general_hours = entry(data["general_hours"], 3, 1)
GLib.timeout_add_seconds(int(data["secs"]), lambda: dialog.response(LATER) or False)
dialog.show_all()
view.grab_focus()
code = dialog.run()
if code == SKIP:
    out = "SKIP"
else:  # Later, Esc, closed or timed out keep the edits
    values = [text_of(meeting), meeting_hours.get_text(), general_hours.get_text(), text_of(view)]
    out = ("PUBLISH" if code == PUBLISH else "LATER") + "\x1e" + "\x1e".join(values)
sys.stdout.buffer.write(out.encode("utf-8"))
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


def hours_text(minutes) -> str:
    return f"{int(minutes) / 60:g}"


def default_fields(cfg: dict, day: date) -> dict:
    """What the dialog shows first: config.env's Meetings note and the day's lengths, in hours."""
    meeting, general = ts_config.day_minutes(cfg, day)
    return {"meeting_note": cfg["STANDUP_NOTE"], "meeting_hours": hours_text(meeting),
            "general_hours": hours_text(general)}


def parse_hours(text: str, what: str, allow_zero: bool = False) -> int:
    """'1', '1.5', '1,5' or '1.5 h' -> minutes. ValueError says what to fix.

    allow_zero: 0 is valid too and means no entry.
    """
    raw = str(text).strip().lower().removesuffix("h").strip().replace(",", ".")
    try:
        hours = float(raw)
    except ValueError:
        hours = math.nan
    minutes = round(hours * 60) if math.isfinite(hours) else -1
    if not (0 if allow_zero else 1) <= minutes <= MAX_DAY_MINUTES:
        zero = f", or 0 for no {what} entry" if allow_zero else ""
        raise ValueError(f"{what} hours must be a number of hours between 0 and 24, such as 1 or 1.5{zero}.")
    return minutes


def read_times(fields: dict) -> dict:
    """Dialog fields -> {"meeting_note", "meeting_minutes", "general_minutes"} for freshbooks.post_day."""
    meeting_note = normalize(str(fields["meeting_note"]))
    meeting = parse_hours(fields["meeting_hours"], "Meetings", allow_zero=True)
    if meeting and not meeting_note:
        raise ValueError("The Meetings note can't be empty.")
    general = parse_hours(fields["general_hours"], "General")
    if meeting + general > MAX_DAY_MINUTES:
        raise ValueError("Meetings and General add up to more than 24 hours.")
    return {"meeting_note": meeting_note, "meeting_minutes": meeting, "general_minutes": general}


def prompt_text(day: str, error: str = "") -> str:
    return ((f"{error}\n" if error else "")
            + f"FreshBooks · {day}\n"
            "Review the Meetings note, the hours (such as 1 or 1.5) and the General note, then Publish. "
            "0 Meetings hours means no Meetings entry. "
            "Later keeps the note pending; Skip means no entries for this day.")


def has_display() -> bool:
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def _dialog():
    """The dialog for this computer, or None when nothing can ask."""
    if sys.platform == "darwin":
        return _ask_macos
    if sys.platform == "win32":
        return _ask_windows
    if has_display() and gtk_python():
        return _ask_gtk
    if has_display() and shutil.which("zenity"):
        return _ask_zenity
    if sys.stdin and sys.stdin.isatty() and sys.stdout and sys.stdout.isatty():
        return _ask_terminal
    return None


def ask(day: str, note: str, cfg: dict) -> tuple:
    """Return (action, note, times) where action is publish / later / skip.

    times is what read_times() returns, from the user's Meetings note and hours, on publish
    from a dialog; otherwise None, which means config.env's values for that day.
    """
    forced = os.environ.get("TIMESHEET_CONFIRM", "").lower()
    if forced in (PUBLISH, LATER, SKIP):
        return forced, note, None
    dialog = _dialog()
    if dialog is None:
        return LATER, note, None
    secs = int(cfg.get("CONFIRM_TIMEOUT") or 1800)
    fields, error = default_fields(cfg, date.fromisoformat(day)), ""
    while True:
        action, note, fields = dialog(day, note, fields, secs, error)
        if action != PUBLISH:
            return action, note, None
        try:
            return action, note, read_times(fields)
        except ValueError as err:  # show the dialog again with the user's values and what to fix
            error = str(err)


def _parse(out: str, note: str, fields: dict) -> tuple:
    """Dialog output -> (action, note, fields). PUBLISH and LATER carry the (possibly edited) values."""
    out = out.replace("\r\n", "\n")
    action, *values = out.split(SEP, len(FIELDS) + 1)  # the note is last and kept whole
    action = action.strip()
    if action in ("PUBLISH", "LATER") and len(values) == len(FIELDS) + 1:
        fields = {key: value.strip() for (key, _), value in zip(FIELDS, values)}
        edited = normalize(values[-1])
        if action == "PUBLISH":
            return (PUBLISH, edited, fields) if edited else (LATER, note, fields)
        return LATER, edited or note, fields
    return (SKIP if out.strip() == "SKIP" else LATER), note, fields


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


def _ask_macos(day: str, note: str, fields: dict, secs: int, error: str = "") -> tuple:
    args = [prompt_text(day, error), note, fields["meeting_note"], fields["meeting_hours"],
            fields["general_hours"], str(secs)]
    res = _osascript(MAC_DIALOG, args, timeout=secs + 120)
    if res.returncode != 0:
        raise RuntimeError(f"confirmation dialog failed: {res.stderr.strip()[:300]}")
    return _parse(res.stdout.removesuffix("\n"), note, fields)


def _ask_windows(day: str, note: str, fields: dict, secs: int, error: str = "") -> tuple:
    env = {"TS_PROMPT": prompt_text(day, error), "TS_NOTE": note, "TS_TIMEOUT": str(secs),
           "TS_MEETING_NOTE": fields["meeting_note"], "TS_MEETING_HOURS": fields["meeting_hours"],
           "TS_GENERAL_HOURS": fields["general_hours"]}
    res = _powershell(WINDOWS_DIALOG, env, timeout=secs + 120)
    if res.returncode != 0:
        raise RuntimeError(f"confirmation dialog failed: {res.stderr.strip()[:300]}")
    return _parse(res.stdout, note, fields)


_GTK_FOUND: dict = {}  # need_display -> Python; only hits are kept, so a failed probe is tried again


def gtk_python(need_display: bool = True) -> str | None:
    """A Python with GTK 3 for Python: this one, or the system's (where python3-gi lives).

    need_display=False only checks that GTK for Python is installed, for setup run without a desktop.
    """
    if need_display in _GTK_FOUND:
        return _GTK_FOUND[need_display]
    for exe in dict.fromkeys([sys.executable, "/usr/bin/python3"]):
        if not exe or not os.path.exists(exe):
            continue
        try:
            res = subprocess.run([exe, "-I", "-c", GTK_PROBE if need_display else GTK_IMPORT],
                                 capture_output=True, timeout=15, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            continue
        if res.returncode == 0:
            _GTK_FOUND[need_display] = exe
            return exe
    return None


def _ask_gtk(day: str, note: str, fields: dict, secs: int, error: str = "") -> tuple:
    """The GTK window; if it can't run, the zenity steps instead (or the error when zenity is missing)."""
    payload = dict(fields, title=f"Timesheet {day}", prompt=prompt_text(day, error), note=note, secs=secs)
    try:
        res = subprocess.run([gtk_python() or "python3", "-I", "-c", GTK_DIALOG],
                             input=json.dumps(payload).encode("utf-8"), capture_output=True, timeout=secs + 120)
        failure = res.stderr.decode("utf-8", "replace").strip()[:300] if res.returncode != 0 else ""
    except OSError as err:
        failure = str(err)
    if not failure:
        return _parse(res.stdout.decode("utf-8"), note, fields)
    if shutil.which("zenity"):
        print(f"GTK confirmation window failed, using zenity: {failure}", file=sys.stderr)
        return _ask_zenity(day, note, fields, secs, error)
    raise RuntimeError(f"confirmation dialog failed: {failure}")


def _zenity(args: list, secs: int) -> subprocess.CompletedProcess:
    return subprocess.run(["zenity", *args, f"--timeout={secs}"], capture_output=True, text=True,
                          encoding="utf-8", timeout=secs + 120, stdin=subprocess.DEVNULL)


def _ask_zenity(day: str, note: str, fields: dict, secs: int, error: str = "") -> tuple:
    """Two steps: zenity --text-info only returns the edited text on its OK button.

    1. Edit the General note: Continue / Later / Skip.
    2. After Continue, a form with the Meetings note and both lengths: Publish / Save for later.
       Both keep the note's edits. zenity's forms can't show a value in a field, so an empty
       field keeps the value in brackets. After a value that isn't valid, ask() comes back
       here with `error` and the form opens again.
    """
    title = f"Timesheet {day}"
    if error:
        edited = note
    else:
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as fh:
            fh.write(note)
            path = fh.name
        try:
            res = _zenity(["--text-info", "--editable", f"--filename={path}", f"--title={title}: General note",
                           "--width=680", "--height=460", "--ok-label=Continue", "--cancel-label=Later",
                           "--extra-button=Skip"], secs)
        finally:
            os.unlink(path)
        if res.returncode == 1 and res.stdout.strip() == "Skip":
            return SKIP, note, fields
        edited = normalize(res.stdout) if res.returncode == 0 else ""
        if not edited:
            return LATER, note, fields  # Later, closed, or timed out (zenity's timeout output is unreliable)
    text = ((f"{error}\n\n" if error else "") + f"Publish the timesheet for {day}?\n"
            "Hours such as 1 or 1.5; 0 Meetings hours means no Meetings entry. "
            "Leave a field empty to keep the value in brackets.")
    form = _zenity(["--forms", f"--title={title}", f"--text={html.escape(text, quote=False)}",
                    *(f"--add-entry={label} [{' / '.join(fields[key].splitlines())}]" for key, label in FIELDS),
                    f"--separator={SEP}", "--width=520", "--ok-label=Publish", "--cancel-label=Save for later"], secs)
    values = form.stdout.removesuffix("\n").split(SEP)
    if form.returncode != 0 or len(values) != len(FIELDS):
        return LATER, edited, fields
    return PUBLISH, edited, {key: value.strip() or fields[key] for (key, _), value in zip(FIELDS, values)}


def _ask_terminal(day: str, note: str, fields: dict, secs: int, error: str = "") -> tuple:
    fields = dict(fields)
    while True:
        print(f"\n{prompt_text(day, error)}\n\n"
              f"Meetings: {fields['meeting_note']} · {fields['meeting_hours']} h\n"
              f"General: {fields['general_hours']} h\n\n{note}\n")
        error = ""
        choice = input("[p]ublish / [e]dit the note / [h]ours and Meetings note / [l]ater / [s]kip: ")
        choice = choice.strip().lower()[:1]
        if choice == "p":
            return PUBLISH, note, fields
        if choice == "s":
            return SKIP, note, fields
        if choice == "l":
            return LATER, note, fields
        if choice == "h":
            for key, label in FIELDS:
                fields[key] = input(f"{label} [{fields[key]}]: ").strip() or fields[key]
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
