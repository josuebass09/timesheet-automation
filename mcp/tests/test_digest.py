import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import digest  # noqa: E402

DAY = date(2026, 11, 30)


def ts(hour, minute=0, day=DAY):
    return datetime(day.year, day.month, day.day, hour, minute).astimezone().isoformat()


def user(sid, t, content, **extra):
    return dict(type="user", sessionId=sid, timestamp=t, cwd="/Users/me/work/api",
                gitBranch="feature/PROJ-12-retry", message={"role": "user", "content": content}, **extra)


def tool(sid, t, name, inp):
    return dict(type="assistant", sessionId=sid, timestamp=t, cwd="/Users/me/work/api",
                message={"content": [{"type": "tool_use", "name": name, "input": inp}]})


class DigestTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "-Users-me-work-api").mkdir()
        patcher = mock.patch.dict(os.environ, {"TIMESHEET_CONFIG": str(self.root / "none.env")})
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, records, folder="-Users-me-work-api"):
        path = self.root / folder / f"{name}.jsonl"
        path.write_text("\n".join(json.dumps(r) for r in records) + "\n")

    def build(self, **env):
        with mock.patch.dict(os.environ, env, clear=False):
            for key in ("TIMESHEET_JIRA_KEYS", "TIMESHEET_EXCLUDE"):
                if key not in env:
                    os.environ.pop(key, None)
            return digest.build_digest(DAY, self.root)

    def test_collects_prompts_tickets_prs_and_research(self):
        self.write("s1", [
            user("s1", ts(9), "fix the retry bug in PROJ-12 <system-reminder>noise</system-reminder>"),
            tool("s1", ts(9, 5), "Bash", {"command": "gh pr review 45 --approve"}),
            tool("s1", ts(9, 6), "WebSearch", {"query": "exponential backoff jitter"}),
            tool("s1", ts(9, 7), "WebFetch", {"url": "https://docs.python.org/3/library/x.html"}),
            tool("s1", ts(9, 8), "mcp__atlassian__getJiraIssue", {"issueIdOrKey": "PROJ-99"}),
            user("s1", ts(9, 9), [{"type": "tool_result", "content": "big output"}]),
            user("s1", ts(9, 10), "meta", isMeta=True),
            user("s1", ts(9, 11), "side", isSidechain=True),
            user("s1", ts(10, day=date(2026, 11, 29)), "yesterday's prompt"),
        ])
        d = self.build()
        self.assertEqual(d["session_count"], 1)
        s = d["sessions"][0]
        self.assertEqual(s["prompts"], ["fix the retry bug in PROJ-12"])
        self.assertEqual(d["tickets"], ["PROJ-12", "PROJ-99"])
        self.assertEqual(s["prs"], {"api#45": ["review"]})
        self.assertEqual(s["web_searches"], ["exponential backoff jitter"])
        self.assertEqual(s["fetched_domains"], ["docs.python.org"])
        self.assertEqual(s["mcp_servers"], {"atlassian": 1})
        self.assertEqual(s["active_minutes"], 10)
        self.assertNotIn("mcp__atlassian__getJiraIssue", s["tools"])

    def test_timesheet_only_sessions_and_excluded_folders_are_dropped(self):
        self.write("ts", [user("ts", ts(17, 30), "/timesheet 2026-11-30")])
        self.write("hl", [user("hl", ts(17, 31), "[timesheet-automation] Write the note... PROJ-777 #12")])
        self.write("mc", [user("mc", ts(17, 32), "<command-name>/mcp__timesheet__daily_note</command-name>")])
        (self.root / "-Users-me-personal").mkdir()
        self.write("p", [dict(user("p", ts(12), "play music"), cwd="/Users/me/personal/game")],
                   folder="-Users-me-personal")
        d = self.build(TIMESHEET_EXCLUDE="personal")
        self.assertEqual(d["session_count"], 0)
        self.assertNotIn("PROJ-777", d["tickets"])

    def test_work_session_keeps_work_but_not_timesheet_requests(self):
        self.write("s", [
            user("s", ts(9), "implement the retry policy"),
            user("s", ts(17), "/timesheet"),
            tool("s", ts(17, 1), "Skill", {"skill": "timesheet"}),
            tool("s", ts(17, 2), "mcp__timesheet__timesheet_digest", {"date": "2026-11-30"}),
            tool("s", ts(17, 3), "mcp__plugin_freshbooks-timesheet_timesheet__timesheet_submit", {"note": "PROJ-5"}),
            user("s", ts(17, 5), "<command-name>/freshbooks-timesheet:draft</command-name>"),
            tool("s", ts(17, 4), "Bash", {"command": "python3 mcp/digest.py --date 2026-11-30"}),
        ])
        s = self.build()["sessions"][0]
        self.assertEqual(s["prompts"], ["implement the retry policy"])
        self.assertNotIn("skills", s)
        self.assertNotIn("mcp_servers", s)
        self.assertNotIn("Bash", s.get("tools", {}))
        self.assertNotIn("PROJ-5", s.get("tickets", []))

    def test_ticket_filters(self):
        self.write("s", [user("s", ts(9), "UTF-8 issue, see PLAT-7 and PROJ-3, license OFL-1")])
        self.assertEqual(self.build()["tickets"], ["PLAT-7", "PROJ-12", "PROJ-3"])
        self.assertEqual(self.build(TIMESHEET_JIRA_KEYS="PROJ")["tickets"], ["PROJ-12", "PROJ-3"])

    def test_redacts_secrets_and_truncates(self):
        secret = "ghp_" + "a" * 36
        self.write("s", [user("s", ts(9), f"use token {secret} " + "x" * 400)])
        prompt = self.build()["sessions"][0]["prompts"][0]
        self.assertNotIn(secret, prompt)
        self.assertIn("[REDACTED]", prompt)
        self.assertLessEqual(len(prompt), digest.PROMPT_MAX_CHARS + 1)

    def test_slash_command_args_are_kept(self):
        self.write("s", [user("s", ts(9), "<command-name>/review</command-name><command-args>PR 812</command-args>")])
        s = self.build()["sessions"][0]
        self.assertEqual(s["slash_commands"], ["review"])
        self.assertEqual(s["prompts"], ["PR 812"])

    def test_other_wrappers_are_stripped_whatever_their_case_or_end_tag(self):
        for wrapped in ("<task-notification>done</task-notification>",
                        "<TASK-NOTIFICATION>done</TASK-NOTIFICATION>",
                        "<task-notification>done</task-notification >",
                        "<task-notification>line one\nline two</task-notification\t\n id=7>"):
            with self.subTest(wrapped=wrapped):
                self.assertIsNone(digest.clean_prompt(wrapped))
        self.assertEqual(digest.clean_prompt("<Bash-Input>ls</Bash-Input > fix the build"), "fix the build")


if __name__ == "__main__":
    unittest.main()
