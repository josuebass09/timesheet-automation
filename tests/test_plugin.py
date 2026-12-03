"""Plugin-level checks: manifests, SessionStart hook and scripts/setup.sh."""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(rel):
    return json.loads((ROOT / rel).read_text())


class ManifestTest(unittest.TestCase):
    def test_names_match_and_paths_exist(self):
        plugin = load(".claude-plugin/plugin.json")
        market = load(".claude-plugin/marketplace.json")
        self.assertEqual(plugin["name"], "freshbooks-timesheet")
        self.assertEqual([p["name"] for p in market["plugins"]], [plugin["name"]])
        self.assertEqual(market["plugins"][0]["source"], "./")
        server = load(".mcp.json")["mcpServers"]["timesheet"]
        self.assertEqual(server["args"], ["${CLAUDE_PLUGIN_ROOT}/mcp/server.py"])
        self.assertTrue((ROOT / "mcp" / "server.py").exists())
        hook = load("hooks/hooks.json")["hooks"]["SessionStart"][0]["hooks"][0]
        self.assertEqual(hook["args"], ["${CLAUDE_PLUGIN_ROOT}/hooks/session_start.py"])
        self.assertTrue((ROOT / "hooks" / "session_start.py").exists())

    def test_skills_have_matching_frontmatter(self):
        skills = sorted(p.parent.name for p in (ROOT / "skills").glob("*/SKILL.md"))
        self.assertEqual(skills, ["confirm", "draft", "hours", "setup", "undo"])
        for name in skills:
            text = (ROOT / "skills" / name / "SKILL.md").read_text()
            front = text.split("---")[1]
            self.assertRegex(front, rf"(?m)^name: {name}$")
            self.assertRegex(front, r"(?m)^description: \S")
            for script in re.findall(r"\$\{CLAUDE_PLUGIN_ROOT\}/([\w./-]+)", text):
                self.assertTrue((ROOT / script).exists(), f"{name}: {script} missing")

    def test_no_client_names_or_parent_paths(self):
        for rel in (".claude-plugin/plugin.json", ".claude-plugin/marketplace.json", ".mcp.json", "hooks/hooks.json"):
            self.assertNotIn("..", (ROOT / rel).read_text())


class HookTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.env = dict(os.environ, TIMESHEET_HOME=str(self.home), CLAUDE_PLUGIN_ROOT=str(ROOT))
        self.env.pop("TIMESHEET_HEADLESS", None)

    def tearDown(self):
        self.tmp.cleanup()

    def run_hook(self, **extra):
        res = subprocess.run([sys.executable, str(ROOT / "hooks" / "session_start.py")],
                             env=dict(self.env, **extra), capture_output=True, text=True, timeout=30)
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout.strip()

    def test_silent_without_pending_and_no_link_created(self):
        self.assertEqual(self.run_hook(), "")
        self.assertFalse((self.home / "app").exists())

    def test_reports_pending_drafts(self):
        (self.home / "pending").mkdir()
        (self.home / "pending" / "2026-12-01.txt").write_text("Tickets: PROJ-1")
        out = json.loads(self.run_hook())
        self.assertIn("2026-12-01", out["systemMessage"])
        self.assertIn("/freshbooks-timesheet:confirm", out["systemMessage"])
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "SessionStart")
        self.assertEqual(self.run_hook(TIMESHEET_HEADLESS="1"), "")

    def test_repoints_existing_link_after_update(self):
        old = self.home / "old-version"
        old.mkdir()
        (self.home / "app").symlink_to(old)
        self.run_hook()
        self.assertEqual((self.home / "app").resolve(), ROOT.resolve())


class SetupScriptTest(unittest.TestCase):
    @unittest.skipIf(sys.platform == "darwin", "would install a real launchd job")
    def test_creates_local_config_and_link_idempotently(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "conf"
            env = dict(os.environ, TIMESHEET_HOME=str(home), STANDUP_NOTE="Acme Standup")
            cmd = ["bash", str(ROOT / "scripts" / "setup.sh")]
            res = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
            self.assertEqual(res.returncode, 0, res.stderr)
            config = (home / "config.env").read_text()
            self.assertIn('STANDUP_NOTE="Acme Standup"', config)
            self.assertTrue((home / "style.md").exists())
            self.assertTrue((home / "holidays.txt").exists())
            self.assertEqual((home / "app").resolve(), ROOT.resolve())
            (home / "config.env").write_text(config + "FB_BUSINESS_ID=42\n")
            env.pop("STANDUP_NOTE")
            subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL, check=True)
            self.assertIn("FB_BUSINESS_ID=42", (home / "config.env").read_text())


if __name__ == "__main__":
    unittest.main()
