#!/usr/bin/env python3
"""Daily timesheet flow: Claude Code sessions → note → your confirmation → FreshBooks.

    timesheet.py run     [DATE]   today (or DATE) plus missed workdays; asks before posting
    timesheet.py confirm [DATE]   re-open the dialog for pending drafts (all, or one date)
    timesheet.py regen   DATE     discard the pending draft / skip mark and start over
    timesheet.py draft   [DATE]   generate a fresh note and print the payload; posts nothing
    timesheet.py submit  DATE (--note TEXT | --note-file PATH)
                                  ask for confirmation, then post the given note
    timesheet.py hours   [FROM] [TO]   hours per day (default: this week)
    timesheet.py undo    [DATE]   delete the entries this tool created that day

Nothing is posted without an explicit "Publish" in the confirmation dialog.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import confirm
import digest
import freshbooks as fb
import notes
import parse_note
import ts_config


class FlowError(RuntimeError):
    pass


# ── Logging ───────────────────────────────────────────────────────────────────

def log(cfg: dict, msg: str) -> None:
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}"
    if sys.stderr is not None:  # None under pythonw.exe (Windows scheduler)
        print(line, file=sys.stderr)
    path = ts_config.log_path(cfg)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


# ── Pending drafts ────────────────────────────────────────────────────────────

def pending_dir() -> Path:
    return fb.CONFIG_DIR / "pending"


def load_pending(day: date) -> str | None:
    path = pending_dir() / f"{day}.txt"
    return ts_config.read_text(path) if path.exists() else None


def save_pending(day: date, note: str) -> None:
    pending_dir().mkdir(parents=True, exist_ok=True)
    ts_config.write_text(pending_dir() / f"{day}.txt", note)


def original_path(day: date) -> Path:
    """The note as first drafted for the day, kept to learn from the user's edits."""
    return pending_dir() / f"{day}.original"


def save_original(day: date, note: str, replace: bool = False) -> None:
    path = original_path(day)
    if replace or not path.exists():
        pending_dir().mkdir(parents=True, exist_ok=True)
        ts_config.write_text(path, note)


def load_original(day: date) -> str | None:
    path = original_path(day)
    return ts_config.read_text(path) if path.exists() else None


def save_draft(day: date, note: str, original: str | None = None) -> str:
    """Store the user's version of a day's note as its pending draft. Never publishes."""
    note = confirm.normalize(note or "")
    if not note:
        raise FlowError("empty note")
    skip = pending_dir() / f"{day}.skip"
    if skip.exists():
        skip.unlink()
    save_original(day, confirm.normalize(original or "") or load_pending(day) or note)
    save_pending(day, note)
    return note


def clear_pending(day: date) -> None:
    for suffix in (".txt", ".skip", ".original"):
        path = pending_dir() / f"{day}{suffix}"
        if path.exists():
            path.unlink()


def mark_skipped(day: date) -> None:
    clear_pending(day)
    pending_dir().mkdir(parents=True, exist_ok=True)
    (pending_dir() / f"{day}.skip").write_text("")


def is_skipped(day: date) -> bool:
    return (pending_dir() / f"{day}.skip").exists()


def list_pending() -> list:
    if not pending_dir().exists():
        return []
    return sorted(date.fromisoformat(p.stem) for p in pending_dir().glob("*.txt"))


# ── Note generation ───────────────────────────────────────────────────────────

# Text-only call: no tools, MCP servers, hooks or saved session, and a short system prompt instead of
# Claude Code's own, so a note takes ~4k input tokens instead of ~40k.
LEAN_FLAGS = ["--tools", "", "--strict-mcp-config", "--no-session-persistence",
              "--settings", '{"disableAllHooks": true}',
              "--system-prompt", "You write daily timesheet notes. Follow the user's instructions exactly "
                                 "and reply only with the requested JSON."]

def generate_note(cfg: dict, day: date) -> dict:
    """Build the activity digest and ask `claude -p` for the note.

    Returns {"note", "skip", "reason"}. Days without Claude Code sessions are
    skipped without calling Claude. The prompt goes through stdin, never argv.
    """
    activity = digest.build_digest(day, digest.projects_dir(cfg))
    if not activity["sessions"]:
        return {"note": "", "skip": True, "reason": "no Claude Code sessions that day"}
    claude = cfg.get("CLAUDE_BIN") or shutil.which("claude") or "claude"
    cmd = [claude, "-p", "--output-format", "json"]
    if cfg.get("CLAUDE_MODEL"):
        cmd += ["--model", cfg["CLAUDE_MODEL"]]
    prompt = notes.headless_prompt(activity, cfg)
    res = _run_claude(cmd + LEAN_FLAGS, prompt, claude)
    if res.returncode != 0:  # e.g. an older Claude Code without one of the lean flags
        log(cfg, f"{day}: lean claude -p failed ({res.returncode}: {res.stderr.strip()[:200]}); retrying the plain call")
        res = _run_claude(cmd, prompt, claude)
    if res.returncode != 0:
        raise FlowError(f"claude -p failed ({res.returncode}): {res.stderr.strip()[:300]}")
    try:
        return parse_note.extract(res.stdout)
    except (ValueError, json.JSONDecodeError) as err:
        raise FlowError(f"could not parse note: {err}")


def _run_claude(cmd: list, prompt: str, claude: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(cmd, cwd=str(Path.home()), input=prompt, env=dict(os.environ, TIMESHEET_HEADLESS="1"),
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600,
                              # The Windows schedule has no console, so without this claude would open one.
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except FileNotFoundError:
        raise FlowError(f"claude CLI not found ({claude}); set CLAUDE_BIN in config.env")
    except subprocess.TimeoutExpired:
        raise FlowError("claude -p timed out after 10 minutes")


# ── Flow ──────────────────────────────────────────────────────────────────────

class Flow:
    def __init__(self, cfg: dict, client=None, generate=generate_note, ask=confirm.ask, notify=confirm.notify):
        self.cfg = cfg
        self.client = client or fb.Client(cfg)
        self.generate = generate
        self.ask = ask
        self.notify = notify

    def log(self, msg: str) -> None:
        log(self.cfg, msg)

    def existing(self, day: date) -> list:
        fb.require(self.cfg, "FB_BUSINESS_ID")
        return self.client.entries(self.cfg["FB_BUSINESS_ID"], self.cfg.get("FB_IDENTITY_ID", ""), day)

    def confirm_and_post(self, day: date, note: str) -> str:
        save_original(day, note)  # no-op when the drafted version is already stored
        action, note, times = self.ask(day.isoformat(), note, self.cfg)
        if action == confirm.PUBLISH:
            result = fb.post_day(self.cfg, self.client, day, note, times)
            learned = notes.record_adjustment(self.cfg, day, load_original(day), note)
            clear_pending(day)
            self.log(f"{day}: posted {json.dumps(result)}"
                     + ("; your edits were saved to guide future notes" if learned else ""))
            self.notify(f"{day} logged in FreshBooks. Undo: /freshbooks-timesheet:undo {day}")
        elif action == confirm.SKIP:
            mark_skipped(day)
            self.log(f"{day}: skipped by you; no entries")
        else:
            save_pending(day, note)
            self.log(f"{day}: left pending")
            self.notify(f"{day} timesheet is pending. Run /freshbooks-timesheet:confirm in Claude Code")
        return action

    def process_day(self, day: date, mode: str) -> str:
        """mode: run | confirm | draft | ask (a day the user asked for from Claude Code).

        Returns what happened, for logs and tests.
        """
        if not ts_config.is_workday(day, self.cfg):
            self.log(f"{day}: not a workday, skip")
            return "off"
        if mode == "run" and is_skipped(day):
            self.log(f"{day}: you skipped this day earlier")
            return "skipped-before"
        if mode == "ask" and is_skipped(day):
            (pending_dir() / f"{day}.skip").unlink()
            self.log(f"{day}: asked for again; the earlier Skip no longer applies")
        if mode in ("run", "confirm", "ask") and fb.day_complete(self.existing(day), fb.meeting_notes(self.cfg, day)):
            clear_pending(day)
            self.log(f"{day}: already logged, skip")
            return "complete"

        note = load_pending(day) if mode != "draft" else None
        if note is None:
            if mode == "confirm":
                self.log(f"{day}: no pending draft")
                return "no-draft"
            self.log(f"{day}: generating note")
            res = self.generate(self.cfg, day)
            if res["skip"]:
                self.log(f"{day}: skipped by skill ({res['reason']})")
                if mode == "run":
                    self.notify(f"{day}: no work found ({res['reason'][:120]})")
                return "no-work"
            note = res["note"]
            self.log(f"{day}: note:\n{note}")
            if mode == "draft":
                payload = fb.build_entries(self.cfg, day, note)
                print(json.dumps({"dry_run": True, "entries": payload}, indent=1, ensure_ascii=False))
                return "draft"
            save_pending(day, note)
            save_original(day, note, replace=True)
        return self.confirm_and_post(day, note)

    def run(self, now: datetime) -> None:
        """Missed workdays, oldest first, then today once SCHEDULE_TIME has passed.

        A catch-up run in the morning (machine was off at the scheduled time) must not
        draft today from a few hours of work: that draft would be kept and offered again
        at the scheduled run instead of a fresh one.
        """
        today = now.date()
        backfill = int(self.cfg.get("BACKFILL_DAYS") or 0)
        days = [today - timedelta(days=i) for i in range(backfill, 0, -1)]
        at = self.cfg.get("SCHEDULE_TIME") or "17:30"
        try:
            hh, mm = (int(part) for part in at.split(":"))
        except ValueError:
            hh, mm = 0, 0
        if (now.hour, now.minute) >= (hh, mm):
            days.append(today)
        else:
            self.log(f"{today}: before {at}; today waits for the scheduled run")
        for day in days:
            self.process_day(day, "run")


# ── CLI ───────────────────────────────────────────────────────────────────────

def acquire_lock():
    return ts_config.try_lock(fb.CONFIG_DIR / "run.lock")  # released when the process exits


def main(argv: list | None = None) -> int:
    ts_config.utf8_output()
    ap = argparse.ArgumentParser(description="Daily FreshBooks timesheet")
    sub = ap.add_subparsers(dest="cmd")
    for name in ("run", "confirm", "draft", "undo"):
        sub.add_parser(name).add_argument("date", nargs="?", type=date.fromisoformat)
    sub.add_parser("regen").add_argument("date", type=date.fromisoformat)
    sp = sub.add_parser("submit")
    sp.add_argument("date", type=date.fromisoformat)
    g = sp.add_mutually_exclusive_group(required=True)
    g.add_argument("--note")
    g.add_argument("--note-file")
    hp = sub.add_parser("hours")
    hp.add_argument("date_from", nargs="?", type=date.fromisoformat)
    hp.add_argument("date_to", nargs="?", type=date.fromisoformat)
    args = ap.parse_args(argv)
    cmd = args.cmd or "run"
    day = getattr(args, "date", None)
    today = date.today()
    cfg = ts_config.load_config()

    lock = None
    if cmd in ("run", "confirm", "regen", "submit"):
        lock = acquire_lock()
        if lock is None:
            log(cfg, "another timesheet run is in progress, exit")
            return 0
    try:
        flow = Flow(cfg)
        if cmd == "run":
            flow.process_day(day, "run") if day else flow.run(datetime.now())
        elif cmd == "confirm":
            for d in ([day] if day else list_pending()):
                flow.process_day(d, "confirm")
        elif cmd == "regen":
            clear_pending(day)
            flow.process_day(day, "run")
        elif cmd == "draft":
            flow.process_day(day or today, "draft")
        elif cmd == "submit":
            note = ts_config.read_text(Path(args.note_file)) if args.note_file else args.note
            note = confirm.normalize(note or "")
            if not note:
                raise FlowError("empty note")
            save_pending(day, note)
            print(flow.confirm_and_post(day, note))
        elif cmd == "undo":
            d = day or today
            ids = fb.undo_day(cfg, flow.client, d)
            log(cfg, f"{d}: undo deleted {ids}" if ids else f"{d}: nothing to undo")
        elif cmd == "hours":
            first = args.date_from or today - timedelta(days=today.weekday())
            print(fb.format_hours(fb.hours_report(cfg, flow.client, first, args.date_to or today)))
        return 0
    except (FlowError, fb.FreshBooksError, RuntimeError, OSError) as err:
        log(cfg, f"ERROR: {err}")
        confirm.notify(f"Timesheet failed: {str(err)[:150]}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
