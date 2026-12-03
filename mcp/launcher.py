"""Stable entry point for the daily schedule: <config dir>/run.py + app-root.txt.

Plugin versions live in different folders, and old ones are deleted some days after
an update, so the schedule never points at the plugin itself. It runs run.py, which
reads app-root.txt to find the installed version. The MCP server re-points it every
time it starts, so updates are picked up without re-running setup.
"""
from __future__ import annotations

from pathlib import Path

import ts_config

RUN_PY = '''#!/usr/bin/env python3
"""Written by timesheet setup. Runs the installed version listed in app-root.txt."""
import runpy
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
root = Path((here / "app-root.txt").read_text(encoding="utf-8").strip())
script = root / "mcp" / "timesheet.py"
sys.path.insert(0, str(script.parent))
sys.argv = [str(script)] + sys.argv[1:]
runpy.run_path(str(script), run_name="__main__")
'''


def paths(config_dir: Path | None = None) -> tuple:
    base = Path(config_dir or ts_config.CONFIG_DIR)
    return base / "run.py", base / "app-root.txt"


def is_installed(config_dir: Path | None = None) -> bool:
    run_py, pointer = paths(config_dir)
    return run_py.exists() and pointer.exists()


def install(root: Path, config_dir: Path | None = None) -> Path:
    run_py, pointer = paths(config_dir)
    run_py.parent.mkdir(parents=True, exist_ok=True)
    ts_config.write_text(run_py, RUN_PY)
    ts_config.write_text(pointer, str(Path(root).resolve()) + "\n")
    return run_py


def refresh(root: Path, config_dir: Path | None = None) -> bool:
    """Point an existing launcher at `root`. No-op before setup. Returns True when it changed."""
    run_py, pointer = paths(config_dir)
    if not run_py.exists():
        return False
    target = str(Path(root).resolve())
    changed = False
    if not pointer.exists() or ts_config.read_text(pointer).strip() != target:
        ts_config.write_text(pointer, target + "\n")
        changed = True
    if ts_config.read_text(run_py) != RUN_PY:
        ts_config.write_text(run_py, RUN_PY)
        changed = True
    return changed
