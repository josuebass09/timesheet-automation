"""Plugin-level checks: manifests, skills and scripts/setup.py."""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


def load(rel):
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


class ManifestTest(unittest.TestCase):
    def test_names_match_and_paths_exist(self):
        plugin = load(".claude-plugin/plugin.json")
        market = load(".claude-plugin/marketplace.json")
        self.assertEqual(plugin["name"], "freshbooks-timesheet")
        self.assertEqual([p["name"] for p in market["plugins"]], [plugin["name"]])
        self.assertEqual(market["plugins"][0]["source"], "./")
        self.assertIn("Unofficial", plugin["description"])

    def test_python_command_is_configurable(self):
        option = load(".claude-plugin/plugin.json")["userConfig"]["python_command"]
        self.assertEqual(option["type"], "string")
        self.assertEqual(option["default"], "python3")
        server = load(".mcp.json")["mcpServers"]["timesheet"]
        self.assertEqual(server["command"], "${user_config.python_command}")
        self.assertEqual(server["args"], ["${CLAUDE_PLUGIN_ROOT}/mcp/server.py"])
        self.assertTrue((ROOT / "mcp" / "server.py").exists())

    def test_no_platform_specific_components(self):
        self.assertFalse((ROOT / "hooks").exists(), "hooks need a shell or a fixed executable on Windows")
        self.assertFalse((ROOT / "bin").exists(), "a top-level bin/ blocks installs from the directory")
        for rel in (".claude-plugin/plugin.json", ".claude-plugin/marketplace.json", ".mcp.json"):
            self.assertNotIn("..", (ROOT / rel).read_text(encoding="utf-8"))

    def test_skills_have_matching_frontmatter_and_existing_paths(self):
        skills = sorted(p.parent.name for p in (ROOT / "skills").glob("*/SKILL.md"))
        self.assertEqual(skills, ["confirm", "draft", "edit", "hours", "login", "setup", "undo"])
        for name in skills:
            text = (ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
            front = text.split("---")[1]
            self.assertRegex(front, rf"(?m)^name: {name}$")
            self.assertRegex(front, r"(?m)^description: \S")
            self.assertIn("only works in Claude Code", text)
            self.assertNotIn("python3 ", text, "skills must use ${user_config.python_command}")
            for script in re.findall(r"\$\{CLAUDE_PLUGIN_ROOT\}/([\w./-]+)", text):
                self.assertTrue((ROOT / script).exists(), f"{name}: {script} missing")


LINUX = sys.platform.startswith("linux")


@unittest.skipIf(sys.platform == "darwin", "writes the real launchd agent's file")
class SetupScriptTest(unittest.TestCase):
    def run_setup(self, *args, env):
        return subprocess.run([sys.executable, str(ROOT / "scripts" / "setup.py"), *args], env=env,
                              capture_output=True, text=True, encoding="utf-8", timeout=60,
                              stdin=subprocess.DEVNULL)

    def test_setup_and_uninstall(self):
        with tempfile.TemporaryDirectory() as tmp:
            conf, xdg = Path(tmp) / "conf", Path(tmp) / "xdg"
            env = dict(os.environ, TIMESHEET_HOME=str(conf), XDG_CONFIG_HOME=str(xdg),
                       TIMESHEET_SCHEDULER_DRY_RUN="1",
                       PYTHONIOENCODING="cp1252")  # what Windows uses when Claude runs the setup
            env.pop("STANDUP_NOTE", None)
            res = self.run_setup("--standup", "Acme Standup", env=env)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            config = (conf / "config.env").read_text(encoding="utf-8")
            self.assertIn('STANDUP_NOTE="Acme Standup"', config)
            for name in ("style.md", "holidays.txt", "run.py", "app-root.txt"):
                self.assertTrue((conf / name).exists(), name)
            self.assertEqual(Path((conf / "app-root.txt").read_text(encoding="utf-8").strip()), ROOT.resolve())
            self.assertIn("✓ daily schedule, Monday–Friday 17:30", res.stdout)
            unit = xdg / "systemd" / "user"
            if LINUX:
                service = (unit / "timesheet-automation.service").read_text(encoding="utf-8")
                self.assertIn(str(conf / "run.py"), service)
                self.assertIn("OnCalendar=Mon..Fri *-*-* 17:30:00",
                              (unit / "timesheet-automation.timer").read_text())

            (conf / "config.env").write_text(config + "FB_BUSINESS_ID=42\n", encoding="utf-8")
            self.assertEqual(self.run_setup(env=env).returncode, 0)
            self.assertIn("FB_BUSINESS_ID=42", (conf / "config.env").read_text(encoding="utf-8"))

            bare = dict(env, PATH=tmp)  # no zenity, notify-send or claude; no desktop session, so no GTK window
            for key in ("DISPLAY", "WAYLAND_DISPLAY"):
                bare.pop(key, None)
            res = self.run_setup(env=bare)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            for hint in ("no graphical session", "notify-send not found"):
                (self.assertIn if LINUX else self.assertNotIn)(hint, res.stdout)
            # GTK for Python counts even without a desktop; without it and zenity, setup says so.
            sys.path.insert(0, str(ROOT / "mcp"))
            import confirm
            if LINUX and not confirm.gtk_python(need_display=False):
                self.assertIn("no dialog found", res.stdout)
            else:
                self.assertNotIn("no dialog found", res.stdout)

            res = self.run_setup("--uninstall", env=env)
            self.assertEqual(res.returncode, 0, res.stdout)
            self.assertFalse((unit / "timesheet-automation.timer").exists())
            self.assertFalse((conf / "run.py").exists())
            self.assertTrue((conf / "config.env").exists())


class SetupWarningsTest(unittest.TestCase):
    def test_microsoft_store_python(self):
        with mock.patch.object(sys, "path", [str(ROOT / "scripts"), *sys.path]):
            import setup
        store = r"C:\Program Files\WindowsApps\PythonSoftwareFoundation.Python.3.12_3.12.2800.0_x64__qbz5n2kfra8p0"
        for windows, prefix, count in ((True, store, 1), (True, r"C:\Python312", 0), (False, store, 0)):
            with mock.patch.object(setup.ts_config, "IS_WINDOWS", windows), \
                    mock.patch.object(setup.sys, "base_prefix", prefix):
                self.assertEqual(len(setup.windows_warnings()), count, (windows, prefix))


if __name__ == "__main__":
    unittest.main()
