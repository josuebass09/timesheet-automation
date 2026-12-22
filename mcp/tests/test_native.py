"""Integration with the real OS: token stores, PowerShell, schedulers and dialogs.

These create keychain items and scheduled tasks, so they only run when
TIMESHEET_NATIVE_TESTS=1. The GitHub Actions workflow sets it on its throwaway
runners; locally they are skipped and never touch your keychain or schedule.
"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import confirm  # noqa: E402
import freshbooks as fb  # noqa: E402
import scheduler  # noqa: E402
import timesheet  # noqa: E402
import ts_config  # noqa: E402

NATIVE = os.environ.get("TIMESHEET_NATIVE_TESTS") == "1"
CFG = dict(ts_config.DEFAULTS, STANDUP_NOTE="CI Standup")
FIELDS = {"meeting_note": "CI Standup ñ \"q\"", "meeting_hours": "1,5", "general_hours": "6.5"}
NOTE = 'Tickets: PROJ-1 "quoted" $(whoami) ñandú 15%\nPR reviews: #2'
TOKENS = {"refresh_token": "refresh-ñ-123", "access_token": "access-456", "expires_at": 1}
CI_NAME = "timesheet-automation-ci"


@unittest.skipUnless(NATIVE and sys.platform == "win32", "Windows runner with TIMESHEET_NATIVE_TESTS=1")
class WindowsNativeTest(unittest.TestCase):
    def test_dpapi_store_roundtrip_is_encrypted(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tokens.dpapi"
            store = fb.DpapiStore(path)
            store.save(TOKENS)
            self.assertEqual(store.load(), TOKENS)
            self.assertNotIn(b"refresh", path.read_bytes())

    def test_powershell_gets_text_through_env_in_utf8(self):
        script = "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8\n[Console]::Out.Write($env:TS_NOTE)"
        res = confirm._powershell(script, {"TS_NOTE": NOTE}, timeout=120)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout.replace("\r\n", "\n"), NOTE)

    def test_dialog_timeout_keeps_the_note(self):
        self.assertEqual(confirm._ask_windows("2026-12-02", NOTE, FIELDS, 3), ("later", NOTE, FIELDS))

    def test_claude_gets_no_console_window(self):
        code = "import ctypes; print(ctypes.windll.kernel32.GetConsoleWindow())"
        res = timesheet._run_claude([sys.executable, "-c", code], "", "python")
        self.assertEqual((res.returncode, res.stdout.strip()), (0, "0"), res.stderr)

    def test_task_scheduler_install_and_remove(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(scheduler, "NAME", CI_NAME):
            try:
                scheduler.install(Path(tmp) / "run.py", at="17:30")
                self.assertTrue(scheduler.is_installed())
                info = subprocess.run(["schtasks", "/Query", "/TN", CI_NAME, "/XML"],
                                      capture_output=True, text=True, encoding="utf-8", errors="replace")
                self.assertIn("<StartWhenAvailable>true</StartWhenAvailable>", info.stdout)
                self.assertIn("<DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>", info.stdout)
            finally:
                scheduler.uninstall()
            self.assertFalse(scheduler.is_installed())


@unittest.skipUnless(NATIVE and sys.platform == "darwin", "macOS runner with TIMESHEET_NATIVE_TESTS=1")
class MacNativeTest(unittest.TestCase):
    def test_keychain_store_roundtrip(self):
        with mock.patch.object(fb, "KEYCHAIN_SERVICE", CI_NAME):
            try:
                store = fb.KeychainStore()
                store.save(TOKENS)
                self.assertEqual(store.load(), TOKENS)
                store.save(dict(TOKENS, refresh_token="rotated"))  # -U updates the existing item
                self.assertEqual(store.load()["refresh_token"], "rotated")
            finally:
                subprocess.run(["security", "delete-generic-password", "-s", CI_NAME], capture_output=True)

    def test_launchd_install_and_remove(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(scheduler, "LABEL", CI_NAME):
            try:
                scheduler.install(Path(tmp) / "run.py", at="17:30")
                self.assertTrue(scheduler.is_installed())
                res = subprocess.run(["launchctl", "print", f"gui/{os.getuid()}/{CI_NAME}"],
                                     capture_output=True, text=True)
                self.assertEqual(res.returncode, 0, res.stderr)
            finally:
                scheduler.uninstall()
            self.assertFalse(scheduler.is_installed())

    def test_applescript_dialog_timeout_keeps_the_note(self):
        self.assertEqual(confirm._ask_macos("2026-12-02", NOTE, FIELDS, 3), ("later", NOTE, FIELDS))


@unittest.skipUnless(NATIVE and sys.platform.startswith("linux"), "Linux runner with TIMESHEET_NATIVE_TESTS=1")
class LinuxNativeTest(unittest.TestCase):
    def setUp(self):
        if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            self.skipTest("needs a display (xvfb-run in CI)")

    def test_zenity_accepts_our_flags(self):
        # A timeout (exit 5) proves zenity parsed every option; a bad option exits with another code.
        self.assertEqual(confirm._ask_zenity("2026-12-02", NOTE, FIELDS, 2), ("later", NOTE, FIELDS))
        # The form step alone (as after a bad value): a timeout keeps the fields.
        self.assertEqual(confirm._ask_zenity("2026-12-02", NOTE, FIELDS, 2, "Fix the hours"), ("later", NOTE, FIELDS))
        res = confirm._zenity(["--question", "--title=CI", "--text=Publish the note now?", "--ok-label=Publish",
                               "--cancel-label=Save for later"], 2)
        self.assertEqual(res.returncode, 5, res.stderr)

    def test_gtk_window_timeout_keeps_the_values(self):
        if not confirm.gtk_python():
            self.skipTest("no Python with GTK 3 (python3-gi and gir1.2-gtk-3.0)")
        self.assertEqual(confirm._ask_gtk("2026-12-02", NOTE, FIELDS, 2), ("later", NOTE, FIELDS))

    def test_systemd_unit_files_are_valid(self):
        if not subprocess.run(["which", "systemd-analyze"], capture_output=True).returncode == 0:
            self.skipTest("systemd-analyze not available")
        with tempfile.TemporaryDirectory() as tmp:
            service, timer = scheduler.systemd_units(sys.executable, Path(tmp) / "run.py", "17:30", {"DISPLAY": ":0"})
            (Path(tmp) / f"{CI_NAME}.service").write_text(service, encoding="utf-8")
            (Path(tmp) / f"{CI_NAME}.timer").write_text(timer.replace(scheduler.NAME, CI_NAME), encoding="utf-8")
            res = subprocess.run(["systemd-analyze", "verify", str(Path(tmp) / f"{CI_NAME}.timer")],
                                 capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)


if __name__ == "__main__":
    unittest.main()
