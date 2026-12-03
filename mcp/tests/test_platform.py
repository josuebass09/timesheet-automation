"""Cross-platform pieces: file locks, confirmation dialogs, launcher, scheduler builders."""
import json
import os
import plistlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import confirm  # noqa: E402
import launcher  # noqa: E402
import scheduler  # noqa: E402
import ts_config  # noqa: E402

CFG = dict(ts_config.DEFAULTS, STANDUP_NOTE="Acme Standup", CONFIRM_TIMEOUT="60")


class LockTest(unittest.TestCase):
    def test_try_lock_is_exclusive_and_released_on_close(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "run.lock"
            first = ts_config.try_lock(path)
            self.assertIsNotNone(first)
            self.assertIsNone(ts_config.try_lock(path))
            first.close()
            again = ts_config.try_lock(path)
            self.assertIsNotNone(again)
            again.close()

    def test_file_lock_context(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sub" / "token.lock"
            with ts_config.file_lock(path):
                self.assertIsNone(ts_config.try_lock(path))
            fh = ts_config.try_lock(path)
            self.assertIsNotNone(fh)
            fh.close()


class ConfirmParseTest(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(confirm._parse("PUBLISH\r\nTickets: A\r\n\r\nPR reviews: #1", "x"),
                         ("publish", "Tickets: A\nPR reviews: #1"))
        self.assertEqual(confirm._parse("SKIP", "x"), ("skip", "x"))
        self.assertEqual(confirm._parse("LATER", "x"), ("later", "x"))
        self.assertEqual(confirm._parse("PUBLISH\n   ", "x"), ("later", "x"))

    def test_zenity_buttons(self):
        cases = [(0, "Tickets: edited\n", ("publish", "Tickets: edited")),
                 (1, "Skip\n", ("skip", "note")),
                 (1, "", ("later", "note")),
                 (5, "", ("later", "note"))]
        for code, out, expected in cases:
            fake = subprocess.CompletedProcess([], code, out, "")
            with mock.patch.object(confirm.subprocess, "run", return_value=fake) as run:
                self.assertEqual(confirm._ask_zenity("2026-12-02", "note", CFG, 60), expected)
            argv = run.call_args[0][0]
            self.assertIn("--extra-button=Skip", argv)
            self.assertTrue(any(a.startswith("--filename=") for a in argv))
            self.assertFalse(any("note" == a for a in argv))  # note travels in a temp file

    def test_windows_dialog_passes_text_through_env(self):
        fake = subprocess.CompletedProcess([], 0, "PUBLISH\nTickets: ok", "")
        with mock.patch.object(confirm, "_powershell", return_value=fake) as ps:
            self.assertEqual(confirm._ask_windows("2026-12-02", 'a "quoted" note; $(rm -rf)', CFG, 60),
                             ("publish", "Tickets: ok"))
        script, env = ps.call_args[0][0], ps.call_args[0][1]
        self.assertEqual(env["TS_NOTE"], 'a "quoted" note; $(rm -rf)')
        self.assertNotIn("quoted", script)
        self.assertIn("$env:TS_NOTE", script)

    def test_no_dialog_without_display_or_tty(self):
        env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY", "TIMESHEET_CONFIRM")}
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(confirm.sys, "platform", "linux"), \
                mock.patch.object(confirm.sys, "stdin", None):
            self.assertEqual(confirm.ask("2026-12-02", "note", CFG), ("later", "note"))


class LauncherTest(unittest.TestCase):
    def test_install_refresh_and_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            conf = Path(tmp)
            self.assertFalse(launcher.refresh(ts_config.ROOT, conf))  # nothing before setup
            run_py = launcher.install(Path(tmp) / "old-version", conf)
            self.assertTrue(launcher.refresh(ts_config.ROOT, conf))
            self.assertEqual(Path(ts_config.read_text(conf / "app-root.txt").strip()), ts_config.ROOT.resolve())
            self.assertFalse(launcher.refresh(ts_config.ROOT, conf))
            ts_config.write_text(run_py, "# stale template\n")
            self.assertTrue(launcher.refresh(ts_config.ROOT, conf))
            self.assertEqual(ts_config.read_text(run_py), launcher.RUN_PY)
            env = dict(os.environ, TIMESHEET_HOME=tmp, TIMESHEET_CONFIG=str(conf / "none.env"),
                       TIMESHEET_LOG=str(conf / "log.txt"))
            res = subprocess.run([sys.executable, str(run_py), "draft", "2026-11-29"], env=env,
                                 capture_output=True, text=True, timeout=60)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("not a workday", res.stderr)


class SchedulerBuildersTest(unittest.TestCase):
    def test_launchd_plist(self):
        data = scheduler.launchd_plist("/usr/bin/python3", Path("/Users/me/.config/timesheet/run.py"), "17:30")
        self.assertEqual(data["Label"], "com.timesheet-automation")
        self.assertEqual(data["ProgramArguments"], ["/usr/bin/python3", "/Users/me/.config/timesheet/run.py"])
        self.assertEqual([d["Weekday"] for d in data["StartCalendarInterval"]], [1, 2, 3, 4, 5])
        self.assertEqual({(d["Hour"], d["Minute"]) for d in data["StartCalendarInterval"]}, {(17, 30)})
        plistlib.dumps(data)

    def test_systemd_units_quote_paths(self):
        service, timer = scheduler.systemd_units("/opt/py thon/bin/python3", Path("/home/me/50% done/run.py"),
                                                 "08:05", {"DISPLAY": ":0"})
        self.assertIn('ExecStart="/opt/py thon/bin/python3" "/home/me/50%% done/run.py"', service)
        self.assertIn('Environment="DISPLAY=:0"', service)
        self.assertIn("OnCalendar=Mon..Fri *-*-* 08:05:00", timer)
        self.assertIn("Persistent=true", timer)

    def test_systemd_failure_removes_units_and_suggests_cron(self):
        failure = RuntimeError("systemctl --user daemon-reload failed: no bus")
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": tmp}), \
                mock.patch.object(scheduler, "dry_run", return_value=False), \
                mock.patch.object(scheduler.shutil, "which", return_value="/usr/bin/systemctl"), \
                mock.patch.object(scheduler, "_run", side_effect=failure):
            with self.assertRaisesRegex(RuntimeError, r"no bus\. Add a cron entry instead: 30 17 \* \* 1-5 "):
                scheduler._install_linux("/usr/bin/python3", Path(tmp) / "run.py", "17:30")
            self.assertEqual(list(scheduler.unit_dir().glob("timesheet-automation.*")), [])
            self.assertFalse(scheduler.is_installed() if sys.platform.startswith("linux") else False)

    def test_windows_scripts_take_values_from_env(self):
        self.assertIn("$env:TS_PY", scheduler.WINDOWS_INSTALL)
        self.assertIn("-StartWhenAvailable", scheduler.WINDOWS_INSTALL)
        self.assertIn("-AllowStartIfOnBatteries", scheduler.WINDOWS_INSTALL)  # laptops on battery
        self.assertIn("-DontStopIfGoingOnBatteries", scheduler.WINDOWS_INSTALL)
        self.assertNotIn("python", scheduler.WINDOWS_INSTALL.lower().replace("$env:ts_py", ""))


if __name__ == "__main__":
    unittest.main()
