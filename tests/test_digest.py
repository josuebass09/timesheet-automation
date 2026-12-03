import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skill" / "scripts"))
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

    def test_excludes_timesheet_runs_and_excluded_folders(self):
        self.write("ts", [user("ts", ts(17, 30), "/timesheet 2026-11-30")])
        self.write("sk", [user("sk", ts(17, 31), "do my hours"),
                          tool("sk", ts(17, 32), "Skill", {"skill": "timesheet"})])
        (self.root / "-Users-me-personal").mkdir()
        self.write("p", [dict(user("p", ts(12), "play music"), cwd="/Users/me/personal/game")],
                   folder="-Users-me-personal")
        self.assertEqual(self.build(TIMESHEET_EXCLUDE="personal")["session_count"], 0)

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


if __name__ == "__main__":
    unittest.main()
