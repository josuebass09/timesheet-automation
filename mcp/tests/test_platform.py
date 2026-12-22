"""Cross-platform pieces: file locks, confirmation dialogs, launcher, scheduler builders."""
import errno
import io
import json
import os
import plistlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path, PurePosixPath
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


    def test_windows_lock_keeps_waiting_after_lk_lock_gives_up(self):
        busy = OSError(errno.EDEADLK, "Resource deadlock avoided")
        fake = mock.Mock(LK_LOCK=1, LK_NBLCK=2)
        with mock.patch.object(ts_config, "IS_WINDOWS", True), mock.patch.dict(sys.modules, {"msvcrt": fake}), \
                tempfile.TemporaryFile("a+") as fh:
            fake.locking.side_effect = [busy, busy, None]
            self.assertTrue(ts_config._lock(fh, blocking=True))
            self.assertEqual(fake.locking.call_count, 3)
            fake.locking.side_effect = [busy]
            self.assertFalse(ts_config._lock(fh, blocking=False))
            fake.locking.side_effect = [OSError(errno.EBADF, "Bad file descriptor")]
            with self.assertRaises(OSError):
                ts_config._lock(fh, blocking=True)


class Utf8OutputTest(unittest.TestCase):
    def test_commands_print_characters_outside_the_code_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "projects" / "-work"
            project.mkdir(parents=True)
            (project / "s.jsonl").write_text(json.dumps({
                "type": "user", "sessionId": "s", "timestamp": "2026-12-02T12:00:00Z", "cwd": "/work",
                "message": {"content": "rename a → b ✓"}}) + "\n", encoding="utf-8")
            # What Windows uses when the output isn't a console; set here so every system tests it.
            env = dict(os.environ, PYTHONIOENCODING="cp1252", TIMESHEET_HOME=tmp,
                       TIMESHEET_CONFIG=str(Path(tmp) / "none.env"))
            for args in (["freshbooks.py", "post", "--dry-run", "--date", "2026-12-02", "--note", "rename a → b ✓"],
                         ["digest.py", "--date", "2026-12-02", "--projects-dir", str(project.parent)]):
                res = subprocess.run([sys.executable, str(ts_config.MCP_DIR / args[0]), *args[1:]], env=env,
                                     capture_output=True, text=True, encoding="utf-8", timeout=60)
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertIn("rename a → b ✓", res.stdout)

    def test_streams_that_cannot_change_are_left_alone(self):
        with mock.patch("sys.stdout", None), mock.patch("sys.stderr", io.StringIO()):  # pythonw.exe has none
            ts_config.utf8_output()


FIELDS = {"meeting_note": "Acme Standup", "meeting_hours": "0.5", "general_hours": "7.5"}
SEP = confirm.SEP
SPRINT = dict(FIELDS, meeting_note="Sprint planning", meeting_hours="1")


def done(code, out=""):
    return subprocess.CompletedProcess([], code, out, "")


def failed(stderr):
    return subprocess.CompletedProcess([], 1, b"", stderr)


def dialog_out(action, meeting="Acme Standup", meeting_hours="0.5", general_hours="7.5", note="note"):
    return SEP.join([action, meeting, meeting_hours, general_hours, note])


class ConfirmParseTest(unittest.TestCase):
    def test_parse(self):
        edited = dict(FIELDS, meeting_note="Sprint planning", meeting_hours="1.5")
        out = dialog_out("PUBLISH", "Sprint planning ", " 1.5", note="Tickets: A\r\n\r\nPR reviews: #1")
        self.assertEqual(confirm._parse(out, "x", FIELDS),
                         ("publish", "Tickets: A\n\nPR reviews: #1", edited))
        self.assertEqual(confirm._parse("SKIP", "x", FIELDS), ("skip", "x", FIELDS))
        self.assertEqual(confirm._parse("LATER", "x", FIELDS), ("later", "x", FIELDS))
        self.assertEqual(confirm._parse(dialog_out("LATER", note="Tickets: edited\r\n"), "x", FIELDS),
                         ("later", "Tickets: edited", FIELDS))
        self.assertEqual(confirm._parse(dialog_out("PUBLISH", note="   "), "x", FIELDS), ("later", "x", FIELDS))
        # The note is kept whole; normalize() turns a stray separator into a space.
        self.assertEqual(confirm._parse(dialog_out("PUBLISH", note=f"a{SEP}b"), "x", FIELDS)[1], "a b")
        # Sections stay apart: single blank lines are kept, runs of them collapse, bullets stay.
        self.assertEqual(confirm.normalize("\n Ticket Work \n-  PROJ-1:  fix\n\n\n\nOthers\n- docs\n\n"),
                         "Ticket Work\n- PROJ-1: fix\n\nOthers\n- docs")

    def test_default_fields_come_from_config(self):
        self.assertEqual(confirm.default_fields(CFG), FIELDS)
        other = dict(CFG, STANDUP_MINUTES="60", GENERAL_MINUTES="405")
        self.assertEqual(confirm.default_fields(other)["general_hours"], "6.75")

    def test_read_times_accepts_hours_like_1_and_1_5(self):
        for text, minutes in (("1", 60), ("1.5", 90), ("1,5", 90), (" 2 h", 120), ("0.25", 15), ("24", 1440)):
            self.assertEqual(confirm.parse_hours(text, "Meetings"), minutes, text)
        self.assertEqual(confirm.read_times({"meeting_note": "  Sprint   planning ", "meeting_hours": "1.5",
                                             "general_hours": "6"}),
                         {"meeting_note": "Sprint planning", "meeting_minutes": 90, "general_minutes": 360})

    def test_the_meetings_note_keeps_its_lines(self):
        out = dialog_out("PUBLISH", "Daily Standup\r\nSprint   planning\n\n\nRetro\n", "1.5", note="Tickets: A")
        action, note, fields = confirm._parse(out, "x", FIELDS)
        self.assertEqual(confirm.read_times(fields)["meeting_note"], "Daily Standup\nSprint planning\n\nRetro")
        argv = []
        with mock.patch.object(confirm.subprocess, "run", side_effect=lambda a, **k: argv.append(a) or done(1)):
            confirm._ask_zenity("2026-12-02", "note", dict(FIELDS, meeting_note="Daily\nRetro"), 60, "fix it")
        self.assertIn("--add-entry=Meetings note [Daily / Retro]", argv[0])  # zenity's entries are one line

    def test_read_times_rejects_bad_values(self):
        for text in ("", "abc", "0", "-1", "25", "nan", "inf", "0.001"):
            with self.assertRaisesRegex(ValueError, "General hours must be"):
                confirm.read_times(dict(FIELDS, general_hours=text))
        with self.assertRaisesRegex(ValueError, "Meetings note"):
            confirm.read_times(dict(FIELDS, meeting_note="  "))
        with self.assertRaisesRegex(ValueError, "more than 24 hours"):
            confirm.read_times(dict(FIELDS, meeting_hours="4", general_hours="20.5"))

    def test_ask_returns_times_on_publish_and_asks_again_after_a_bad_value(self):
        answers = [("publish", "edited", dict(FIELDS, meeting_hours="1,5x")),
                   ("publish", "edited", dict(FIELDS, meeting_hours="1,5"))]
        calls = []

        def dialog(day, note, fields, secs, error):
            calls.append((note, fields, error))
            return answers.pop(0)
        with mock.patch.object(confirm, "_dialog", return_value=dialog), \
                mock.patch.dict(os.environ, {"TIMESHEET_CONFIRM": ""}):
            self.assertEqual(confirm.ask("2026-12-02", "note", CFG),
                             ("publish", "edited", {"meeting_note": "Acme Standup", "meeting_minutes": 90,
                                                    "general_minutes": 450}))
        self.assertEqual(calls[0], ("note", FIELDS, ""))
        self.assertEqual(calls[1][:2], ("edited", dict(FIELDS, meeting_hours="1,5x")))  # the user's values come back
        self.assertIn("Meetings hours must be", calls[1][2])

    def test_ask_ignores_the_hours_on_later_and_skip(self):
        for action in ("later", "skip"):
            dialog = mock.Mock(return_value=(action, "edited", dict(FIELDS, meeting_hours="bad")))
            with mock.patch.object(confirm, "_dialog", return_value=dialog), \
                    mock.patch.dict(os.environ, {"TIMESHEET_CONFIRM": ""}):
                self.assertEqual(confirm.ask("2026-12-02", "note", CFG), (action, "edited", None))
            self.assertEqual(dialog.call_count, 1)

    def test_zenity_two_steps_keep_edits(self):
        form = SEP.join(["Sprint planning", "1.5", ""]) + "\n"
        cases = [([done(0, "Tickets: edited\n"), done(0, form)],
                  ("publish", "Tickets: edited", dict(FIELDS, meeting_note="Sprint planning", meeting_hours="1.5"))),
                 ([done(0, "Tickets: edited\n"), done(0, SEP * 2 + "\n")], ("publish", "Tickets: edited", FIELDS)),
                 ([done(0, "Tickets: edited\n"), done(1)], ("later", "Tickets: edited", FIELDS)),  # Save for later
                 ([done(0, "Tickets: edited\n"), done(5)], ("later", "Tickets: edited", FIELDS)),  # form timed out
                 ([done(1, "Skip\n")], ("skip", "note", FIELDS)),
                 ([done(1)], ("later", "note", FIELDS)),
                 ([done(5, "Tickets: edited\nvie")], ("later", "note", FIELDS))]  # timeout output is unreliable
        for results, expected in cases:
            with mock.patch.object(confirm.subprocess, "run", side_effect=results) as run:
                self.assertEqual(confirm._ask_zenity("2026-12-02", "note", FIELDS, 60), expected)
            self.assertEqual(run.call_count, len(results))
            argv = run.call_args_list[0][0][0]
            self.assertIn("--extra-button=Skip", argv)
            self.assertTrue(any(a.startswith("--filename=") for a in argv))
            self.assertFalse(any("note" == a for a in argv))  # note travels in a temp file
            if len(results) == 2:
                form_argv = run.call_args_list[1][0][0]
                self.assertIn("--forms", form_argv)
                self.assertIn("--add-entry=Meetings note [Acme Standup]", form_argv)
                self.assertIn("--add-entry=Meetings hours [0.5]", form_argv)
                self.assertIn("--add-entry=General hours [7.5]", form_argv)
                self.assertIn(f"--separator={SEP}", form_argv)

    def test_zenity_shows_only_the_form_again_after_a_bad_value(self):
        with mock.patch.object(confirm.subprocess, "run", return_value=done(0, SEP.join(["", "2", ""]))) as run:
            self.assertEqual(confirm._ask_zenity("2026-12-02", "edited", FIELDS, 60, "Meetings hours must be..."),
                             ("publish", "edited", dict(FIELDS, meeting_hours="2")))
        argv = run.call_args[0][0]
        self.assertIn("--forms", argv)
        self.assertTrue(any(a.startswith("--text=Meetings hours must be") for a in argv))

    def test_gtk_window_gets_text_through_stdin(self):
        fake = done(0, dialog_out("PUBLISH", "Sprint planning", "1", note="Tickets: ok ñ").encode("utf-8"))
        with mock.patch.object(confirm, "gtk_python", return_value="/usr/bin/python3"), \
                mock.patch.object(confirm.subprocess, "run", return_value=fake) as run:
            self.assertEqual(confirm._ask_gtk("2026-12-02", 'a "quoted" note; $(rm -rf)', FIELDS, 60),
                             ("publish", "Tickets: ok ñ", SPRINT))
        argv, payload = run.call_args[0][0], json.loads(run.call_args[1]["input"])
        self.assertEqual(argv[:3], ["/usr/bin/python3", "-I", "-c"])
        self.assertNotIn("quoted", argv[3])
        self.assertEqual((payload["note"], payload["meeting_note"], payload["meeting_hours"], payload["general_hours"],
                          payload["secs"]), ('a "quoted" note; $(rm -rf)', "Acme Standup", "0.5", "7.5", 60))

    def run_gtk_script(self, code, meeting="Daily Standup\nRetro", note="Tickets: ok ñ", hours=("1.5", "6.5")):
        """Run GTK_DIALOG against a stand-in for GTK, so CI checks the script without a desktop."""
        views, entries = [mock.MagicMock(), mock.MagicMock()], [mock.MagicMock(), mock.MagicMock()]
        for view, text in zip(views, (meeting, note)):
            view.get_buffer.return_value.get_text.return_value = text
        for entry, text in zip(entries, hours):
            entry.get_text.return_value = text
        gtk, glib = mock.MagicMock(), mock.MagicMock()
        gtk.TextView.side_effect, gtk.Entry.side_effect = views, entries
        gtk.Dialog.return_value.run.return_value = code
        gtk.Dialog.return_value.response.return_value = None  # as Gtk.Dialog.response does
        repository = mock.MagicMock(Gtk=gtk, GLib=glib)
        payload = dict(FIELDS, title="Timesheet 2026-12-02", prompt="p", note="drafted", secs=60)
        stdin = io.TextIOWrapper(io.BytesIO(json.dumps(payload).encode("utf-8")))
        out = io.BytesIO()
        with mock.patch.dict(sys.modules, {"gi": mock.MagicMock(repository=repository), "gi.repository": repository}), \
                mock.patch.object(sys, "stdin", stdin), mock.patch.object(sys, "stdout", mock.Mock(buffer=out)):
            exec(compile(confirm.GTK_DIALOG, "GTK_DIALOG", "exec"), {"__name__": "__main__"})
        return out.getvalue().decode("utf-8"), views, gtk, glib

    def test_gtk_script_returns_both_notes_and_the_hours(self):
        out, views, gtk, glib = self.run_gtk_script(3)
        self.assertEqual(confirm._parse(out, "x", FIELDS),
                         ("publish", "Tickets: ok ñ",
                          {"meeting_note": "Daily Standup\nRetro", "meeting_hours": "1.5", "general_hours": "6.5"}))
        views[0].get_buffer.return_value.set_text.assert_called_with("Acme Standup")
        views[1].get_buffer.return_value.set_text.assert_called_with("drafted")
        self.assertEqual([c[0] for c in gtk.Entry.call_args_list], [(), ()])  # values go in as keywords
        self.assertEqual([c[1]["text"] for c in gtk.Entry.call_args_list], ["0.5", "7.5"])
        secs, give_up = glib.timeout_add_seconds.call_args[0]
        self.assertEqual(secs, 60)
        self.assertFalse(give_up())  # one shot
        gtk.Dialog.return_value.response.assert_called_with(2)  # Later
        self.assertTrue(self.run_gtk_script(2)[0].startswith("LATER" + SEP))
        self.assertEqual(self.run_gtk_script(1)[0], "SKIP")
        self.assertTrue(self.run_gtk_script(-4)[0].startswith("LATER" + SEP))  # Esc or closed

    def test_gtk_failure_falls_back_to_zenity(self):
        with mock.patch.object(confirm, "gtk_python", return_value="/usr/bin/python3"), \
                mock.patch.object(confirm.subprocess, "run", return_value=failed(b"AttributeError: no x")), \
                mock.patch.object(confirm.shutil, "which", return_value="/usr/bin/zenity"), \
                mock.patch.object(confirm, "_ask_zenity", return_value=("later", "note", FIELDS)) as zenity, \
                mock.patch("sys.stderr", new=io.StringIO()) as err:
            self.assertEqual(confirm._ask_gtk("2026-12-02", "note", FIELDS, 60), ("later", "note", FIELDS))
        zenity.assert_called_once_with("2026-12-02", "note", FIELDS, 60, "")
        self.assertIn("using zenity: AttributeError", err.getvalue())
        with mock.patch.object(confirm, "gtk_python", return_value="/usr/bin/python3"), \
                mock.patch.object(confirm.subprocess, "run", return_value=failed(b"boom")), \
                mock.patch.object(confirm.shutil, "which", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "confirmation dialog failed"):
                confirm._ask_gtk("2026-12-02", "note", FIELDS, 60)

    def test_gtk_probe_keeps_only_a_hit(self):
        with mock.patch.dict(confirm._GTK_FOUND, clear=True), mock.patch.object(confirm.sys, "executable", "/opt/py"), \
                mock.patch.object(confirm.os.path, "exists", return_value=True), \
                mock.patch.object(confirm.subprocess, "run", side_effect=[done(3), done(3), done(0)]) as run:
            self.assertIsNone(confirm.gtk_python())  # both Pythons fail: not remembered
            self.assertEqual(confirm.gtk_python(), run.call_args[0][0][0])  # tried again, found
            self.assertEqual(confirm.gtk_python(), run.call_args[0][0][0])  # remembered, no new probe
        self.assertEqual(run.call_count, 3)
        self.assertIn("init_check", run.call_args[0][0][3])
        with mock.patch.dict(confirm._GTK_FOUND, clear=True), \
                mock.patch.object(confirm.subprocess, "run", return_value=done(0)) as run:
            confirm.gtk_python(need_display=False)
        self.assertNotIn("init_check", run.call_args[0][0][3])  # setup without a desktop

    def test_linux_prefers_the_gtk_window_and_falls_back_to_zenity(self):
        with mock.patch.dict(os.environ, {"DISPLAY": ":0"}), mock.patch.object(confirm.sys, "platform", "linux"), \
                mock.patch.object(confirm.shutil, "which", return_value="/usr/bin/zenity"):
            with mock.patch.object(confirm, "gtk_python", return_value="/usr/bin/python3"):
                self.assertIs(confirm._dialog(), confirm._ask_gtk)
            with mock.patch.object(confirm, "gtk_python", return_value=None):
                self.assertIs(confirm._dialog(), confirm._ask_zenity)

    def test_macos_and_windows_dialogs_return_fields_on_later(self):
        script = "\n".join(confirm.MAC_DIALOG)
        self.assertNotIn("cancel button", script)  # a cancel button would drop the edited text
        self.assertIn('return "LATER" & theFields', script)
        self.assertIn("abortModal", script)  # gives up after CONFIRM_TIMEOUT
        self.assertIn("Write('LATER' + $fields)", confirm.WINDOWS_DIALOG)
        for name in ("TS_MEETING_NOTE", "TS_MEETING_HOURS", "TS_GENERAL_HOURS"):
            self.assertIn(f"$env:{name}", confirm.WINDOWS_DIALOG)

    def test_macos_dialog_passes_text_through_argv(self):
        fake = done(0, dialog_out("PUBLISH", "Sprint planning", "1", note="Tickets: ok") + "\n")
        with mock.patch.object(confirm.subprocess, "run", return_value=fake) as run:
            self.assertEqual(confirm._ask_macos("2026-12-02", 'a "quoted" note', FIELDS, 60),
                             ("publish", "Tickets: ok", SPRINT))
        argv = run.call_args[0][0]
        self.assertEqual(argv[-5:], ['a "quoted" note', "Acme Standup", "0.5", "7.5", "60"])
        self.assertFalse(any("quoted" in a for a in argv[:-6]))

    def test_windows_dialog_passes_text_through_env(self):
        fake = done(0, dialog_out("PUBLISH", "Sprint planning", "1", note="Tickets: ok"))
        with mock.patch.object(confirm, "_powershell", return_value=fake) as ps:
            self.assertEqual(confirm._ask_windows("2026-12-02", 'a "quoted" note; $(rm -rf)', FIELDS, 60),
                             ("publish", "Tickets: ok", SPRINT))
        script, env = ps.call_args[0][0], ps.call_args[0][1]
        self.assertEqual(env["TS_NOTE"], 'a "quoted" note; $(rm -rf)')
        self.assertEqual((env["TS_MEETING_NOTE"], env["TS_MEETING_HOURS"], env["TS_GENERAL_HOURS"]),
                         ("Acme Standup", "0.5", "7.5"))
        self.assertNotIn("quoted", script)
        self.assertIn("$env:TS_NOTE", script)

    def test_terminal_edits_the_hours(self):
        answers = iter(["h", "Sprint planning", "1.5", "", "p"])
        with mock.patch("builtins.input", lambda _: next(answers)), mock.patch("sys.stdout", new=io.StringIO()):
            self.assertEqual(confirm._ask_terminal("2026-12-02", "note", FIELDS, 60),
                             ("publish", "note", dict(FIELDS, meeting_note="Sprint planning", meeting_hours="1.5")))

    def test_no_dialog_without_display_or_tty(self):
        env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY", "TIMESHEET_CONFIRM")}
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(confirm.sys, "platform", "linux"), \
                mock.patch.object(confirm.sys, "stdin", None):
            self.assertEqual(confirm.ask("2026-12-02", "note", CFG), ("later", "note", None))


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
        data = scheduler.launchd_plist("/usr/bin/python3", PurePosixPath("/Users/me/.config/timesheet/run.py"), "17:30")
        self.assertEqual(data["Label"], "com.timesheet-automation")
        self.assertEqual(data["ProgramArguments"], ["/usr/bin/python3", "/Users/me/.config/timesheet/run.py"])
        self.assertEqual([d["Weekday"] for d in data["StartCalendarInterval"]], [1, 2, 3, 4, 5])
        self.assertEqual({(d["Hour"], d["Minute"]) for d in data["StartCalendarInterval"]}, {(17, 30)})
        plistlib.dumps(data)

    def test_systemd_units_quote_paths(self):
        service, timer = scheduler.systemd_units("/opt/py thon/bin/python3", PurePosixPath("/home/me/50% done/run.py"),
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
