"""End-to-end tests for parse_note.py and the timesheet.py CLI using a fake `claude` binary."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

MCP_DIR = Path(__file__).resolve().parents[1]
ROOT = MCP_DIR.parent
sys.path.insert(0, str(MCP_DIR))
import parse_note  # noqa: E402


def claude_output(result, is_error=False):
    return json.dumps({"type": "result", "is_error": is_error, "result": result})


class ParseNoteTest(unittest.TestCase):
    def test_plain_and_fenced(self):
        inner = ('{"note": "\\nTicket Work \\n-  PROJ-2:  fix\\n\\n\\n\\nCode Reviews\\n- PR #1  \\n\\n", '
                 '"skip": false, "reason": ""}')
        for result in (inner, f"```json\n{inner}\n```", f"Here you go:\n{inner}"):
            self.assertEqual(parse_note.extract(claude_output(result)),
                             {"note": "Ticket Work\n- PROJ-2: fix\n\nCode Reviews\n- PR #1", "skip": False, "reason": ""})

    def test_skip_and_empty(self):
        self.assertTrue(parse_note.extract(claude_output('{"note": "", "skip": true, "reason": "no work"}'))["skip"])
        self.assertEqual(parse_note.extract(claude_output('{"note": "  "}'))["reason"], "empty note")

    def test_errors(self):
        with self.assertRaises(ValueError):
            parse_note.extract(claude_output("boom", is_error=True))
        with self.assertRaises(ValueError):
            parse_note.extract(claude_output("no json here"))


@unittest.skipIf(sys.platform == "win32", "fake claude is a bash script")
class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        fake = self.dir / "claude"
        fake.write_text("#!/bin/bash\nd=\"$(dirname \"$0\")\"\necho \"$@\" >> \"$d/calls.txt\"\n"
                        "if [ -e \"$d/old_cli\" ] && [[ \" $* \" == *\" --tools \"* ]]; then\n"
                        "  echo \"error: unknown option '--tools'\" >&2; exit 1\nfi\n"
                        "cat > \"$d/prompt.txt\"\ncat \"$d/answer.json\"\n")
        fake.chmod(0o755)
        (self.dir / "config.env").write_text(f'CLAUDE_BIN={fake}\nSTANDUP_NOTE="Acme Standup"\nBACKFILL_DAYS=0\n')
        (self.dir / "holidays.txt").write_text("# test\n2026-12-25\n")
        projects = self.dir / "projects" / "-work-api"
        projects.mkdir(parents=True)
        stamp = datetime(2026, 11, 30, 10, 0).astimezone().isoformat()
        (projects / "s1.jsonl").write_text(json.dumps({
            "type": "user", "sessionId": "s1", "timestamp": stamp, "cwd": "/work/api",
            "message": {"role": "user", "content": "fix the flaky retry test in PROJ-3"}}) + "\n")
        self.env = dict(os.environ, TIMESHEET_CONFIG=str(self.dir / "config.env"),
                        TIMESHEET_PROJECTS_DIR=str(self.dir / "projects"),
                        TIMESHEET_HOME=str(self.dir), TIMESHEET_LOG=str(self.dir / "log.txt"),
                        TIMESHEET_HOLIDAYS=str(self.dir / "holidays.txt"), TMPDIR=str(self.dir))

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args, answer='{"note": "Tickets: PROJ-3 fix\\nPR reviews: #12", "skip": false}'):
        (self.dir / "answer.json").write_text(claude_output(answer))
        return subprocess.run([sys.executable, str(MCP_DIR / "timesheet.py"), *args], env=self.env,
                              capture_output=True, text=True, timeout=60)

    def test_draft_shows_payload(self):
        res = self.run_cli("draft", "2026-11-30")
        self.assertEqual(res.returncode, 0, res.stderr)
        payload = json.loads(res.stdout)
        self.assertTrue(payload["dry_run"])
        self.assertEqual([e["duration"] for e in payload["entries"]], [1800, 27000])
        self.assertEqual(payload["entries"][0]["note"], "Acme Standup")  # from config.env
        self.assertEqual(payload["entries"][1]["note"], "Tickets: PROJ-3 fix\nPR reviews: #12")
        self.assertIn("-p", (self.dir / "calls.txt").read_text())
        prompt = (self.dir / "prompt.txt").read_text()
        self.assertTrue(prompt.startswith("[timesheet-automation]"))
        self.assertIn("fix the flaky retry test in PROJ-3", prompt)
        self.assertIn("Never invent work", prompt)  # note_format instructions

    def test_lean_call_with_sonnet_by_default(self):
        res = self.run_cli("draft", "2026-11-30")
        self.assertEqual(res.returncode, 0, res.stderr)
        calls = (self.dir / "calls.txt").read_text().splitlines()
        self.assertEqual(len(calls), 1)
        for flag in ("--model sonnet", "--tools", "--strict-mcp-config", "--no-session-persistence",
                     "disableAllHooks", "--system-prompt"):
            self.assertIn(flag, calls[0])

    def test_older_cli_falls_back_to_the_plain_call(self):
        (self.dir / "old_cli").touch()
        res = self.run_cli("draft", "2026-11-30")
        self.assertEqual(res.returncode, 0, res.stderr)
        calls = (self.dir / "calls.txt").read_text().splitlines()
        self.assertEqual(len(calls), 2)
        self.assertIn("--tools", calls[0])
        self.assertNotIn("--tools", calls[1])
        self.assertIn("--model sonnet", calls[1])
        self.assertEqual(json.loads(res.stdout)["entries"][1]["note"], "Tickets: PROJ-3 fix\nPR reviews: #12")

    def test_day_without_sessions_skips_without_calling_claude(self):
        res = self.run_cli("draft", "2026-12-01")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("no Claude Code sessions", res.stderr)
        self.assertFalse((self.dir / "calls.txt").exists())

    def test_weekend_and_holiday_skip_without_calling_claude(self):
        for day in ("2026-11-29", "2026-12-25"):
            res = self.run_cli("draft", day)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("not a workday", res.stderr)
        self.assertFalse((self.dir / "calls.txt").exists())

    def test_skill_skip_is_reported(self):
        res = self.run_cli("draft", "2026-11-30", answer='{"note": "", "skip": true, "reason": "no work sessions"}')
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("skipped by skill (no work sessions)", res.stderr)

    def test_bad_claude_output_fails(self):
        res = self.run_cli("draft", "2026-11-30", answer="sorry, cannot do that")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("ERROR", res.stderr)


if __name__ == "__main__":
    unittest.main()
