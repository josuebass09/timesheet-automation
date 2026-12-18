#!/usr/bin/env python3
"""Timesheet MCP server (stdio, stdlib only): draft, check and submit FreshBooks hours.

Register with Claude Code:
    claude mcp add -s user timesheet -- python3 /path/to/timesheet-automation/mcp/server.py

Typical use from any MCP client: call `timesheet_digest`, let the model write the
note from the returned instructions, then `timesheet_submit`. Every submission
opens a confirmation dialog; nothing is posted unless the user presses Publish.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import traceback
from datetime import date, timedelta

import confirm
import digest
import freshbooks as fb
import launcher
import login
import notes
import scheduler
import timesheet
import ts_config

PROTOCOL_VERSIONS = ["2025-06-18", "2025-03-26", "2024-11-05"]
SERVER_INFO = {"name": "timesheet", "version": "1.5.1"}
DATE_PROP = {"type": "string", "description": "Local date YYYY-MM-DD"}

TOOLS = [
    {
        "name": "timesheet_login",
        "description": "Sign in to FreshBooks in the user's browser. Opens the FreshBooks sign-in page and waits "
                       "up to ~2 minutes for the user to approve; tokens go to the OS keychain and never into "
                       "this conversation. If it returns 'waiting', tell the user to finish in the browser (show "
                       "the link if the browser did not open) and call it again. Pass restart=true to sign in "
                       "with a different account.",
        "inputSchema": {"type": "object", "properties": {
            "restart": {"type": "boolean", "description": "Start a new sign-in even if one is pending or done"}}},
    },
    {
        "name": "timesheet_discover",
        "description": "After signing in: the user's FreshBooks businesses with the projects and services they "
                       "can log time to. Show them and ask which business, project, standup service and General "
                       "service to use, then call timesheet_configure.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "timesheet_configure",
        "description": "Save the user's choices from timesheet_discover (ids as listed there) and optionally the "
                       "standup entry name. Validates the ids against the user's FreshBooks account.",
        "inputSchema": {"type": "object", "properties": {
            "business_id": {"type": "string"},
            "project_id": {"type": "string", "description": "Optional; empty when time is not tied to a project"},
            "standup_service_id": {"type": "string", "description": "Service for the standup entry"},
            "general_service_id": {"type": "string", "description": "Service for the General entry"},
            "standup_note": {"type": "string", "description": "Name of the standup entry, e.g. 'Acme Standup'"}},
            "required": ["business_id", "standup_service_id", "general_service_id"]},
    },
    {
        "name": "timesheet_status",
        "description": "Setup and state check: whether FreshBooks is authorized, which config values are "
                       "missing, the standup name, days and durations, and pending drafts. Call this first when "
                       "something fails or before the first submission.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "timesheet_draft_window",
        "description": "Draft one day's General note the same way as the daily run (with the plugin's note "
                       "model, not this conversation) and open the confirmation window, where the user can edit "
                       "it, publish, leave it for later or skip the day. Reuses the day's pending draft if there "
                       "is one. Posts only if the user presses Publish. Defaults to today.",
        "inputSchema": {"type": "object", "properties": {"date": DATE_PROP}},
    },
    {
        "name": "timesheet_digest",
        "description": "Activity digest of one day's Claude Code sessions (projects, prompts, tickets, PRs, "
                       "research, active minutes) plus the instructions for writing the FreshBooks 'General' "
                       "note. Write the note from it, show it to the user, then call timesheet_submit. "
                       "Defaults to today.",
        "inputSchema": {"type": "object", "properties": {"date": DATE_PROP}},
    },
    {
        "name": "timesheet_submit",
        "description": "Submit the standup + General entries for a day (only General on a day without the "
                       "standup). Opens a confirmation dialog where the "
                       "user can edit the note, the standup's note and both entries' hours; posts only if they "
                       "press Publish. Returns whether it was published, left pending (Later) or skipped.",
        "inputSchema": {"type": "object", "properties": {
            "date": DATE_PROP, "note": {"type": "string", "description": "General note, in the format of the style examples"}},
            "required": ["date", "note"]},
    },
    {
        "name": "timesheet_save_draft",
        "description": "Save the user's version of a day's note as its pending draft, without publishing. The "
                       "confirmation dialog shows it next time (scheduled run or /freshbooks-timesheet:confirm). "
                       "When the day had no pending draft and you wrote the note yourself, pass it unchanged as "
                       "`original` so the plugin can learn from the user's edits.",
        "inputSchema": {"type": "object", "properties": {
            "date": DATE_PROP,
            "note": {"type": "string", "description": "The note with the user's changes"},
            "original": {"type": "string", "description": "The note as you first drafted it (optional)"}},
            "required": ["date", "note"]},
    },
    {
        "name": "timesheet_hours",
        "description": "Hours logged in FreshBooks per day between two dates, with each day's status "
                       "(ok, partial, missing, off, future). Defaults to the current week up to today.",
        "inputSchema": {"type": "object", "properties": {"from": DATE_PROP, "to": DATE_PROP}},
    },
    {
        "name": "timesheet_entries",
        "description": "List the FreshBooks time entries (id, start, hours, service, note) for one day.",
        "inputSchema": {"type": "object", "properties": {"date": DATE_PROP}, "required": ["date"]},
    },
    {
        "name": "timesheet_pending",
        "description": "Drafts from the scheduled flow that are still waiting for confirmation.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "timesheet_undo",
        "description": "Delete the entries this tool created for a day. Ask the user before calling.",
        "inputSchema": {"type": "object", "properties": {"date": DATE_PROP}, "required": ["date"]},
    },
]

PROMPTS = [
    {
        "name": "daily_note",
        "description": "Draft the FreshBooks timesheet note for a day from your Claude Code sessions and "
                       "send it for confirmation.",
        "arguments": [{"name": "date", "description": "YYYY-MM-DD (default: today)", "required": False}],
    },
]


BASE_INSTRUCTIONS = (
    "Timesheet tools for FreshBooks. If FreshBooks is not connected, call timesheet_login (browser sign-in), "
    "then timesheet_discover and timesheet_configure. To draft a day's note and review it in a window, call "
    "timesheet_draft_window. To write the note in the chat instead, call timesheet_digest, write it from its "
    "instructions, show it, then call timesheet_submit; submissions always open a confirmation dialog. "
    "To change a draft without publishing, call timesheet_save_draft with the user's version. "
    "When something fails, call timesheet_status and relay its next_steps."
)


def server_instructions() -> str:
    try:
        pending = timesheet.list_pending()
    except Exception:
        pending = []
    if not pending:
        return BASE_INSTRUCTIONS
    days = ", ".join(d.isoformat() for d in pending)
    return (BASE_INSTRUCTIONS + f" The user has {len(pending)} timesheet draft(s) waiting for confirmation "
            f"({days}). Mention this once when the conversation allows, and offer /freshbooks-timesheet:confirm.")


def daily_note_prompt(day: str) -> str:
    return (f"Draft my FreshBooks timesheet for {day}. Call timesheet_digest with date {day}, write the "
            "General note exactly as its instructions say, and show it to me. Then call timesheet_submit "
            "with that note; it opens a dialog where I confirm or edit it. If the digest has no work "
            "activity, tell me instead of submitting.")


class Server:
    def __init__(self, cfg: dict | None = None, flow: timesheet.Flow | None = None):
        self.cfg = cfg or ts_config.load_config()
        self._flow = flow

    @property
    def flow(self) -> timesheet.Flow:
        if self._flow is None:
            self._flow = timesheet.Flow(self.cfg)
        return self._flow

    # ── tools ──
    def status(self) -> dict:
        cfg = self.cfg
        required = ["FB_BUSINESS_ID", "FB_IDENTITY_ID", "FB_SERVICE_MEETING_ID", "FB_SERVICE_GENERAL_ID"]
        missing = [k for k in required if not cfg.get(k)]
        try:
            authorized = bool(self.flow.client.store.load().get("refresh_token"))
        except Exception:
            authorized = False
        # PowerShell needs the call operator to run a quoted executable path.
        call = "& " if ts_config.IS_WINDOWS else ""
        fb_cli = f'{call}"{sys.executable}" "{ts_config.MCP_DIR / "freshbooks.py"}"'
        setup_done = launcher.is_installed()
        try:
            scheduled = scheduler.is_installed()
        except Exception:
            scheduled = False
        steps = []
        if not setup_done:
            steps.append("Run /freshbooks-timesheet:setup")
        if not authorized:
            if cfg.get("FB_AUTH_RELAY"):
                steps.append("Sign in to FreshBooks: call timesheet_login (or run /freshbooks-timesheet:login)")
            else:
                steps.append(f"In a terminal, sign in with your own FreshBooks app: {fb_cli} auth")
        if missing:
            steps.append("Choose the business, project and services: call timesheet_discover, ask the user, "
                         "then timesheet_configure")
        standup_days, days_ok = cfg.get("STANDUP_DAYS") or "", True
        try:
            standup_days = ts_config.format_standup_days(ts_config.parse_standup_days(standup_days))
        except ts_config.ConfigError as err:
            days_ok = False
            steps.append(f"Fix {ts_config.config_path()}: {err}")
        return {
            "ready": authorized and not missing and days_ok,
            "setup_done": setup_done,
            "schedule_installed": scheduled,
            "platform": sys.platform,
            "freshbooks_authorized": authorized,
            "missing_config": missing,
            "config_file": str(ts_config.config_path()),
            "standup_note": cfg["STANDUP_NOTE"],
            "standup_minutes": int(cfg["STANDUP_MINUTES"]),
            "standup_days": standup_days or "every workday",
            "general_minutes": int(cfg["GENERAL_MINUTES"]),
            "day_start": cfg["DAY_START"],
            "note_language": cfg.get("TIMESHEET_LANG") or "English",
            "style_file": str(notes.style_path()),
            "learning_from_edits": notes.learning_on(cfg),
            "learned_corrections": len(notes.load_adjustments()),
            "adjustments_file": str(notes.adjustments_path()),
            "pending_drafts": [d.isoformat() for d in timesheet.list_pending()],
            "claude_cli": shutil.which(cfg.get("CLAUDE_BIN") or "claude"),
            "next_steps": steps,
        }

    def login(self, restart: bool) -> str:
        client = self.flow.client
        if not restart:
            try:
                signed_in = bool(client.store.load().get("refresh_token"))
            except Exception:
                signed_in = False
            if signed_in:
                return ("Already signed in to FreshBooks. Call timesheet_login with restart=true only if the "
                        "user wants to switch accounts.")
        result = login.run(self.cfg, client, restart=restart)
        status = result["status"]
        if status == "signed_in":
            who = " ".join(x for x in (result.get("name"), f"<{result['email']}>" if result.get("email") else "") if x)
            return (f"Signed in to FreshBooks as {who or 'the user'}. Next: call timesheet_discover and ask the "
                    "user which business, project and services to use.")
        if status == "waiting":
            hint = ("The browser did not open; give the user this link: " if not result["browser_opened"]
                    else "If no browser tab appeared, give the user this link: ")
            return ("Waiting for the user to sign in to FreshBooks in the browser. " + hint + result["url"] +
                    " — then call timesheet_login again.")
        if status == "expired":
            return "The sign-in link expired. Call timesheet_login again to open a new one."
        raise RuntimeError(f"FreshBooks sign-in failed: {result.get('error')}")

    def tool(self, name: str, args: dict) -> str:
        def day(key: str, default: date | None = None) -> date:
            value = args.get(key)
            if not value:
                if default is None:
                    raise ValueError(f"'{key}' is required")
                return default
            return date.fromisoformat(value)

        today = date.today()
        if name == "timesheet_login":
            return self.login(bool(args.get("restart")))
        if name == "timesheet_discover":
            return json.dumps(fb.discover(self.flow.client), ensure_ascii=False, indent=1)
        if name == "timesheet_configure":
            found = fb.discover(self.flow.client)
            values = fb.choose(found, args.get("business_id"), args.get("standup_service_id"),
                               args.get("general_service_id"), args.get("project_id"))
            if str(args.get("standup_note") or "").strip():
                values["STANDUP_NOTE"] = str(args["standup_note"]).strip()
            path = ts_config.update_config(values)
            self.cfg, self._flow = ts_config.load_config(), None
            return f"Saved to {path}: " + ", ".join(f"{k}={v}" for k, v in values.items() if v)
        if name == "timesheet_status":
            return json.dumps(self.status(), indent=1)
        if name == "timesheet_draft_window":
            d = day("date", today)
            outcome = self.flow.process_day(d, "ask")
            return {"publish": f"Published {d} to FreshBooks.",
                    "later": f"Not published: the user chose Later (or the window timed out). The draft for {d} "
                             "is kept pending.",
                    "skip": f"Not published: the user skipped {d}.",
                    "complete": f"{d} is already logged in FreshBooks; no window opened.",
                    "no-work": f"No work found in the Claude Code sessions of {d}; no window opened.",
                    "off": f"{d} is not a workday (weekend or holiday in holidays.txt); no window opened.",
                    }.get(outcome, outcome)
        if name == "timesheet_digest":
            d = day("date", today)
            activity = digest.build_digest(d, digest.projects_dir(self.cfg))
            if not activity["sessions"]:
                return f"No Claude Code sessions found for {d}; there is nothing to report."
            return json.dumps({"instructions": notes.instructions(self.cfg), "activity": activity,
                               "next_step": "Write the note, show it to the user, then call timesheet_submit."},
                              ensure_ascii=False, indent=1)
        if name == "timesheet_submit":
            d = day("date")
            note = confirm.normalize(str(args.get("note", "")))
            if not note:
                raise ValueError("note is empty")
            timesheet.save_pending(d, note)
            action = self.flow.confirm_and_post(d, note)
            return {"publish": f"Published {d} to FreshBooks.",
                    "later": "Not published: the user chose Later (or the dialog timed out). Draft kept pending.",
                    "skip": f"Not published: the user skipped {d}."}[action]
        if name == "timesheet_save_draft":
            d = day("date")
            timesheet.save_draft(d, str(args.get("note", "")), args.get("original"))
            return (f"Saved the draft for {d} with the user's changes. Not published: the confirmation dialog "
                    "shows it at the next scheduled run, or now with /freshbooks-timesheet:confirm.")
        if name == "timesheet_hours":
            rows = fb.hours_report(self.cfg, self.flow.client,
                                   day("from", today - timedelta(days=today.weekday())), day("to", today))
            return fb.format_hours(rows) + "\n\n" + json.dumps(rows)
        if name == "timesheet_entries":
            entries = self.flow.existing(day("date"))
            slim = [{k: e.get(k) for k in ("id", "started_at", "duration", "service_id", "project_id", "note")}
                    for e in entries]
            return json.dumps(slim, ensure_ascii=False, indent=1)
        if name == "timesheet_pending":
            items = [{"date": d.isoformat(), "note": timesheet.load_pending(d)} for d in timesheet.list_pending()]
            return json.dumps(items, ensure_ascii=False, indent=1) if items else "No pending drafts."
        if name == "timesheet_undo":
            ids = fb.undo_day(self.cfg, self.flow.client, day("date"))
            return f"Deleted entries {ids}." if ids else "Nothing recorded for that day."
        raise ValueError(f"unknown tool: {name}")

    # ── prompts ──
    def prompt(self, name: str, args: dict) -> dict:
        if name != "daily_note":
            raise ValueError(f"unknown prompt: {name}")
        day = args.get("date") or date.today().isoformat()
        date.fromisoformat(day)
        return {"description": f"Timesheet note for {day}",
                "messages": [{"role": "user", "content": {"type": "text", "text": daily_note_prompt(day)}}]}

    # ── JSON-RPC ──
    def handle(self, msg: dict) -> dict | None:
        mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
        if mid is None:
            return None  # notification
        try:
            if method == "initialize":
                requested = params.get("protocolVersion")
                result = {
                    "protocolVersion": requested if requested in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
                    "capabilities": {"tools": {}, "prompts": {}},
                    "serverInfo": SERVER_INFO,
                    "instructions": server_instructions(),
                }
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": TOOLS}
            elif method == "prompts/list":
                result = {"prompts": PROMPTS}
            elif method == "prompts/get":
                result = self.prompt(params.get("name", ""), params.get("arguments") or {})
            elif method == "tools/call":
                try:
                    text, is_error = self.tool(params.get("name", ""), params.get("arguments") or {}), False
                except Exception as err:  # reported to the model as a tool error
                    text, is_error = f"{type(err).__name__}: {err}", True
                    print(traceback.format_exc(), file=sys.stderr)
                result = {"content": [{"type": "text", "text": text}], "isError": is_error}
            else:
                return {"jsonrpc": "2.0", "id": mid,
                        "error": {"code": -32601, "message": f"method not found: {method}"}}
        except ValueError as err:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": str(err)}}
        return {"jsonrpc": "2.0", "id": mid, "result": result}


def main() -> int:
    for stream in (sys.stdin, sys.stdout):  # Windows defaults to the ANSI code page
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", newline="\n")
    if not os.environ.get("TIMESHEET_HEADLESS"):
        try:
            launcher.refresh(ts_config.ROOT)  # follow plugin updates in the scheduled launcher
        except Exception as err:
            print(f"timesheet: launcher refresh failed: {err}", file=sys.stderr)
    server = Server()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        else:
            reply = server.handle(msg)
        if reply is not None:
            sys.stdout.write(json.dumps(reply) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
