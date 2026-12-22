import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import server as mcp_server  # noqa: E402
import timesheet  # noqa: E402
from test_flow import NOTE, FlowBase  # noqa: E402


class ServerTest(FlowBase):
    def server(self):
        return mcp_server.Server(self.cfg, self.flow())

    def call(self, name, **args):
        return self.server().handle({"jsonrpc": "2.0", "id": 7, "method": "tools/call",
                                     "params": {"name": name, "arguments": args}})["result"]

    def test_initialize_and_list(self):
        s = self.server()
        init = s.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                         "params": {"protocolVersion": "2025-03-26"}})["result"]
        self.assertEqual(init["protocolVersion"], "2025-03-26")
        self.assertIsNone(s.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}))
        names = [t["name"] for t in s.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]]
        self.assertIn("timesheet_submit", names)
        self.assertEqual(s.handle({"jsonrpc": "2.0", "id": 3, "method": "nope"})["error"]["code"], -32601)

    def test_submit_respects_dialog_answer(self):
        self.answers = [("later", NOTE)]
        res = self.call("timesheet_submit", date="2026-12-02", note=NOTE)
        self.assertFalse(res["isError"])
        self.assertIn("Not published", res["content"][0]["text"])
        self.assertEqual(self.posts(), [])
        self.answers = [("publish", NOTE)]
        self.assertIn("Published", self.call("timesheet_submit", date="2026-12-02", note=NOTE)["content"][0]["text"])
        self.assertEqual(len(self.posts()), 2)

    def test_draft_window_drafts_and_asks(self):
        self.answers = [("publish", NOTE)]
        text = self.call("timesheet_draft_window", date="2026-12-02")["content"][0]["text"]
        self.assertIn("Published", text)
        self.assertEqual((self.generated, [d for d, _ in self.asked]), ([date(2026, 12, 2)], ["2026-12-02"]))
        self.assertEqual(len(self.posts()), 2)
        self.api.existing = [{"note": self.cfg["STANDUP_NOTE"]}, {"note": NOTE}]  # FreshBooks now lists them
        again = self.call("timesheet_draft_window", date="2026-12-02")["content"][0]["text"]
        self.assertIn("already logged", again)
        self.assertEqual(len(self.asked), 1)

    def test_draft_window_reuses_pending_and_clears_skip(self):
        timesheet.save_pending(date(2026, 12, 2), "Tickets: mine")
        self.answers = [("later", "Tickets: mine, edited")]
        self.assertIn("kept pending", self.call("timesheet_draft_window", date="2026-12-02")["content"][0]["text"])
        self.assertEqual((self.generated, self.asked[0][1]), ([], "Tickets: mine"))
        self.assertEqual(timesheet.load_pending(date(2026, 12, 2)), "Tickets: mine, edited")
        timesheet.mark_skipped(date(2026, 12, 3))
        self.answers = [("skip", NOTE)]
        self.assertIn("skipped", self.call("timesheet_draft_window", date="2026-12-03")["content"][0]["text"])
        self.assertEqual(self.generated, [date(2026, 12, 3)])

    def test_draft_window_without_work_or_on_weekends_opens_nothing(self):
        self.gen_result = {"note": "", "skip": True, "reason": "no Claude Code sessions that day"}
        self.assertIn("No work found", self.call("timesheet_draft_window", date="2026-12-02")["content"][0]["text"])
        self.assertIn("not a workday", self.call("timesheet_draft_window", date="2026-12-05")["content"][0]["text"])
        self.assertEqual((self.asked, self.posts()), ([], []))

    def test_save_draft_never_publishes(self):
        res = self.call("timesheet_save_draft", date="2026-12-02", note="Tickets: mine", original=NOTE)
        self.assertFalse(res["isError"])
        self.assertIn("Not published", res["content"][0]["text"])
        self.assertEqual((timesheet.load_pending(date(2026, 12, 2)), self.asked, self.posts()), ("Tickets: mine", [], []))
        self.assertTrue(self.call("timesheet_save_draft", date="2026-12-02", note=" ")["isError"])

    def test_pending_and_errors(self):
        timesheet.save_pending(date(2026, 12, 1), NOTE)
        self.assertIn("2026-12-01", self.call("timesheet_pending")["content"][0]["text"])
        bad = self.call("timesheet_entries")
        self.assertTrue(bad["isError"])
        self.assertIn("required", bad["content"][0]["text"])


class ServerExtrasTest(FlowBase):
    def server(self):
        return mcp_server.Server(self.cfg, self.flow())

    def test_prompts(self):
        s = self.server()
        names = [p["name"] for p in s.handle({"jsonrpc": "2.0", "id": 1, "method": "prompts/list"})["result"]["prompts"]]
        self.assertEqual(names, ["daily_note"])
        got = s.handle({"jsonrpc": "2.0", "id": 2, "method": "prompts/get",
                        "params": {"name": "daily_note", "arguments": {"date": "2026-12-02"}}})["result"]
        text = got["messages"][0]["content"]["text"]
        self.assertIn("timesheet_digest", text)
        self.assertIn("2026-12-02", text)
        bad = s.handle({"jsonrpc": "2.0", "id": 3, "method": "prompts/get", "params": {"name": "nope"}})
        self.assertEqual(bad["error"]["code"], -32602)

    def test_status_reports_missing_setup_without_secrets(self):
        cfg = dict(self.cfg, FB_SERVICE_GENERAL_ID="")
        flow = self.flow()
        flow.client.store = mcp_server.fb.FileStore(Path(self.tmp.name) / "none.json")
        st = mcp_server.Server(cfg, flow).status()
        self.assertFalse(st["ready"])
        self.assertFalse(st["freshbooks_authorized"])
        self.assertEqual(st["missing_config"], ["FB_SERVICE_GENERAL_ID"])
        self.assertEqual(st["standup_note"], "Acme Standup")
        self.assertEqual(len(st["next_steps"]), 3)
        self.assertIn("setup", st["next_steps"][0])
        self.assertFalse(st["setup_done"])
        self.assertNotIn("sec", json.dumps(st).replace("seconds", ""))

    def test_status_shows_the_standup_days_and_explains_a_wrong_one(self):
        for value, shown in (("", "every workday"), ("thursday,tue", "Tue,Thu")):
            st = mcp_server.Server(dict(self.cfg, STANDUP_DAYS=value), self.flow()).status()
            self.assertEqual((st["standup_days"], st["ready"]), (shown, True))
        st = mcp_server.Server(dict(self.cfg, STANDUP_DAYS="Teu"), self.flow()).status()
        self.assertEqual((st["standup_days"], st["ready"]), ("Teu", False))
        self.assertIn("STANDUP_DAYS has 'Teu'", st["next_steps"][-1])

    def test_digest_tool(self):
        projects = Path(self.tmp.name) / "projects" / "-work"
        projects.mkdir(parents=True)
        from datetime import datetime
        stamp = datetime(2026, 12, 2, 10, 0).astimezone().isoformat()
        (projects / "s.jsonl").write_text(json.dumps({"type": "user", "sessionId": "s", "timestamp": stamp,
                                                      "cwd": "/work", "message": {"content": "review PR 9"}}) + "\n")
        self.cfg["TIMESHEET_PROJECTS_DIR"] = str(Path(self.tmp.name) / "projects")
        with mock.patch.dict(os.environ, {"TIMESHEET_CONFIG": str(Path(self.tmp.name) / "none.env")}):
            out = json.loads(self.server().tool("timesheet_digest", {"date": "2026-12-02"}))
            empty = self.server().tool("timesheet_digest", {"date": "2026-12-03"})
        self.assertIn("Never invent work", out["instructions"])
        self.assertEqual(out["activity"]["sessions"][0]["prompts"], ["review PR 9"])
        self.assertIn("No Claude Code sessions", empty)


class StdioSmokeTest(unittest.TestCase):
    def test_stdio_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, TIMESHEET_HOME=tmp, TIMESHEET_CONFIG=str(Path(tmp) / "none.env"))
            msgs = [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "timesheet_pending"}},
            ]
            res = subprocess.run([sys.executable, str(ROOT / "server.py")],
                                 input="\n".join(json.dumps(m) for m in msgs) + "\n",
                                 capture_output=True, text=True, env=env, timeout=30)
        replies = [json.loads(line) for line in res.stdout.splitlines()]
        self.assertEqual([r["id"] for r in replies], [1, 2, 3])
        self.assertEqual(replies[0]["result"]["serverInfo"]["name"], "timesheet")
        self.assertEqual(replies[2]["result"]["content"][0]["text"], "No pending drafts.")


if __name__ == "__main__":
    unittest.main()
