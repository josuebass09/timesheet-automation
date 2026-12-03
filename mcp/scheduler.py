"""Daily schedule on each platform, Monday to Friday at SCHEDULE_TIME.

    macOS    launchd agent  ~/Library/LaunchAgents/com.timesheet-automation.plist
    Linux    systemd user timer  ~/.config/systemd/user/timesheet-automation.{service,timer}
    Windows  Task Scheduler task "timesheet-automation"

Missed runs (computer asleep or off) run as soon as possible afterwards.
TIMESHEET_SCHEDULER_DRY_RUN=1 writes files but runs no system commands (tests).
"""
from __future__ import annotations

import os
import plistlib
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

NAME = "timesheet-automation"
LABEL = "com.timesheet-automation"
SESSION_ENV = ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR")


def dry_run() -> bool:
    return bool(os.environ.get("TIMESHEET_SCHEDULER_DRY_RUN"))


def schedule_python() -> str:
    """The interpreter running setup; on Windows its windowless twin when available."""
    exe = Path(sys.executable)
    if sys.platform == "win32":
        pythonw = exe.with_name("pythonw.exe")
        if pythonw.exists():
            return str(pythonw)
    return str(exe)


def _run(cmd: list, check: bool = True, **kw) -> subprocess.CompletedProcess:
    if dry_run():
        return subprocess.CompletedProcess(cmd, 0, "", "")
    res = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if check and res.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd[:3])} failed: {res.stderr.strip()[:300]}")
    return res


def _split(at: str) -> tuple:
    hh, mm = (int(x) for x in at.split(":"))
    return hh, mm


# ── macOS ──

def plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def launchd_plist(python: str, run_py: Path, at: str) -> dict:
    hh, mm = _split(at)
    log = str(Path.home() / "Library" / "Logs" / "timesheet.launchd.log")
    return {
        "Label": LABEL,
        "ProgramArguments": [python, str(run_py)],
        "StartCalendarInterval": [{"Weekday": d, "Hour": hh, "Minute": mm} for d in range(1, 6)],
        "EnvironmentVariables": {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(Path.home())},
        "StandardOutPath": log,
        "StandardErrorPath": log,
    }


def _install_macos(python: str, run_py: Path, at: str) -> str:
    path = plist_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    (Path.home() / "Library" / "Logs").mkdir(parents=True, exist_ok=True)
    with path.open("wb") as fh:
        plistlib.dump(launchd_plist(python, run_py, at), fh)
    domain = f"gui/{os.getuid()}"
    _run(["launchctl", "bootout", f"{domain}/{LABEL}"], check=False)
    _run(["launchctl", "bootstrap", domain, str(path)])
    return f"launchd agent {path}"


def _uninstall_macos() -> str:
    _run(["launchctl", "bootout", f"gui/{os.getuid()}/{LABEL}"], check=False)
    if plist_path().exists():
        plist_path().unlink()
    return "launchd agent removed"


# ── Linux ──

def unit_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "systemd" / "user"


def _quote(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%") + '"'


def systemd_units(python: str, run_py: Path, at: str, env: dict) -> tuple:
    hh, mm = _split(at)
    env_lines = "".join(f"Environment={_quote(f'{k}={v}')}\n" for k, v in env.items())
    service = (
        "[Unit]\n"
        "Description=Timesheet for FreshBooks daily run\n\n"
        "[Service]\n"
        "Type=oneshot\n"
        f"ExecStart={_quote(python)} {_quote(str(run_py))}\n"
        f"{env_lines}"
        "TimeoutStartSec=2h\n"
    )
    timer = (
        "[Unit]\n"
        "Description=Timesheet for FreshBooks, Monday to Friday\n\n"
        "[Timer]\n"
        f"OnCalendar=Mon..Fri *-*-* {hh:02d}:{mm:02d}:00\n"
        "Persistent=true\n\n"
        "[Install]\n"
        "WantedBy=timers.target\n"
    )
    return service, timer


def _install_linux(python: str, run_py: Path, at: str) -> str:
    env = {k: os.environ[k] for k in SESSION_ENV if os.environ.get(k)}
    env["PATH"] = os.environ.get("PATH", "/usr/bin:/bin")
    service, timer = systemd_units(python, run_py, at, env)
    hh, mm = _split(at)
    cron = f"Add a cron entry instead: {mm} {hh} * * 1-5 {shlex.quote(python)} {shlex.quote(str(run_py))}"
    if not dry_run() and not shutil.which("systemctl"):
        raise RuntimeError(f"systemctl not found. {cron}")
    d = unit_dir()
    d.mkdir(parents=True, exist_ok=True)
    units = [d / f"{NAME}.service", d / f"{NAME}.timer"]
    units[0].write_text(service, encoding="utf-8")
    units[1].write_text(timer, encoding="utf-8")
    try:
        _run(["systemctl", "--user", "daemon-reload"])
        _run(["systemctl", "--user", "enable", "--now", f"{NAME}.timer"])
    except RuntimeError as err:  # e.g. no user systemd instance (containers, WSL without systemd)
        for unit in units:
            unit.unlink(missing_ok=True)
        raise RuntimeError(f"{err}. {cron}") from err
    return f"systemd user timer {units[1]}"


def _uninstall_linux() -> str:
    if dry_run() or shutil.which("systemctl"):
        _run(["systemctl", "--user", "disable", "--now", f"{NAME}.timer"], check=False)
    for suffix in (".service", ".timer"):
        path = unit_dir() / f"{NAME}{suffix}"
        if path.exists():
            path.unlink()
    _run(["systemctl", "--user", "daemon-reload"], check=False)
    return "systemd user timer removed"


# ── Windows ──

WINDOWS_INSTALL = r"""
$action = New-ScheduledTaskAction -Execute $env:TS_PY -Argument ('"' + $env:TS_RUN + '"')
$days = 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday'
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek $days -At $env:TS_AT
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
  -ExecutionTimeLimit (New-TimeSpan -Hours 2)
Register-ScheduledTask -TaskName $env:TS_NAME -Action $action -Trigger $trigger -Settings $settings `
  -Description 'Timesheet for FreshBooks daily run' -Force | Out-Null
"""
WINDOWS_UNINSTALL = r"""
Unregister-ScheduledTask -TaskName $env:TS_NAME -Confirm:$false -ErrorAction SilentlyContinue
"""


def _powershell(script: str, env: dict) -> None:
    if dry_run():
        return
    import confirm

    res = confirm._powershell(script, env, timeout=120)
    if res.returncode != 0:
        raise RuntimeError(f"Task Scheduler: {res.stderr.strip()[:300]}")


def _install_windows(python: str, run_py: Path, at: str) -> str:
    _powershell(WINDOWS_INSTALL, {"TS_PY": python, "TS_RUN": str(run_py), "TS_AT": at, "TS_NAME": NAME})
    return f'Task Scheduler task "{NAME}"'


def _uninstall_windows() -> str:
    _powershell(WINDOWS_UNINSTALL, {"TS_NAME": NAME})
    return f'Task Scheduler task "{NAME}" removed'


# ── public API ──

def install(run_py: Path, at: str = "17:30", python: str | None = None) -> str:
    python = python or schedule_python()
    if sys.platform == "darwin":
        return _install_macos(python, run_py, at)
    if sys.platform == "win32":
        return _install_windows(python, run_py, at)
    return _install_linux(python, run_py, at)


def uninstall() -> str:
    if sys.platform == "darwin":
        return _uninstall_macos()
    if sys.platform == "win32":
        return _uninstall_windows()
    return _uninstall_linux()


def is_installed() -> bool:
    if sys.platform == "darwin":
        return plist_path().exists()
    if sys.platform == "win32":
        if dry_run():
            return False
        res = subprocess.run(["schtasks", "/Query", "/TN", NAME], capture_output=True,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return res.returncode == 0
    return (unit_dir() / f"{NAME}.timer").exists()
