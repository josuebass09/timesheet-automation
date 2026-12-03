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
sys.path.insert(0, str(ROOT / "skill" / "scripts"))
import mcp_server  # noqa: E402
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

    def test_pending_and_errors(self):
        timesheet.save_pending(date(2026, 12, 1), NOTE)
        self.assertIn("2026-12-01", self.call("timesheet_pending")["content"][0]["text"])
        bad = self.call("timesheet_entries")
        self.assertTrue(bad["isError"])
        self.assertIn("required", bad["content"][0]["text"])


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
            res = subprocess.run([sys.executable, str(ROOT / "skill" / "scripts" / "mcp_server.py")],
                                 input="\n".join(json.dumps(m) for m in msgs) + "\n",
                                 capture_output=True, text=True, env=env, timeout=30)
        replies = [json.loads(l) for l in res.stdout.splitlines()]
        self.assertEqual([r["id"] for r in replies], [1, 2, 3])
        self.assertEqual(replies[0]["result"]["serverInfo"]["name"], "timesheet")
        self.assertEqual(replies[2]["result"]["content"][0]["text"], "No pending drafts.")


if __name__ == "__main__":
    unittest.main()
