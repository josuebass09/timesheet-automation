#!/usr/bin/env python3
"""Minimal FreshBooks time-tracking client (stdlib only).

Subcommands:
    login                      Sign in through the browser (plugin's auth relay; no FreshBooks app needed)
    auth                       Sign in with your own FreshBooks app (client id + secret)
    discover                   Print business, identity, project and service ids
    list   [--date D]          List your time entries for a local date
    hours  [--from D] [--to D] Hours per day with missing / partial workdays (default: this week)
    post   [--date D] (--note TEXT | --note-file PATH) [--dry-run]
                               Create the standup (STANDUP_NOTE, on STANDUP_DAYS) + "General" entries
                               (idempotent, no prompt; the daily flow in timesheet.py asks for
                               confirmation first)
    undo   [--date D]          Delete the entries this tool created for that date

Config: KEY=VALUE file at $TIMESHEET_CONFIG or ~/.config/timesheet/config.env
(environment variables override it). See config.example.env.
"""
from __future__ import annotations

import argparse
import contextlib
import getpass
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import ts_config
from ts_config import DEFAULTS, load_config  # noqa: F401  (re-exported)

API = "https://api.freshbooks.com"
AUTHORIZE_URL = "https://auth.freshbooks.com/oauth/authorize/"
TOKEN_URL = f"{API}/auth/oauth/token"
SCOPES = [
    "user:profile:read",
    "user:time_entries:read",
    "user:time_entries:write",
    "user:projects:read",
    "user:billable_items:read",
    "user:clients:read",
]
KEYCHAIN_SERVICE = "timesheet-freshbooks"
KEYCHAIN_ACCOUNT = "oauth"
CONFIG_DIR = ts_config.CONFIG_DIR
STATE_FILE = CONFIG_DIR / "state.json"
MEETING_NOTES = "meeting_notes"  # state.json key: {day: Meetings note chosen in the window}
NO_MEETING = "no_meeting"  # state.json key: [days posted without a Meetings entry]
LOCK_FILE = CONFIG_DIR / "token.lock"
TOKEN_FILE = CONFIG_DIR / "tokens.json"
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


class FreshBooksError(RuntimeError):
    pass


def require(cfg: dict, *keys: str) -> None:
    missing = [k for k in keys if not cfg.get(k)]
    if missing:
        raise FreshBooksError(f"missing config: {', '.join(missing)} (run `discover` and fill config.env)")


# ── Token storage (macOS Keychain, else 0600 file) ───────────────────────────

class TokenStore:
    def load(self) -> dict:
        raise NotImplementedError

    def save(self, data: dict) -> None:
        raise NotImplementedError


class KeychainStore(TokenStore):
    """Stores one JSON blob in the login keychain.

    Writes go through `security -i` on stdin with hex data, so secrets never
    appear in the process list.
    """

    def load(self) -> dict:
        res = subprocess.run(
            ["security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-a", KEYCHAIN_ACCOUNT, "-w"],
            capture_output=True, text=True,
        )
        if res.returncode != 0:
            return {}
        raw = res.stdout.strip()
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return json.loads(bytes.fromhex(raw).decode())

    def save(self, data: dict) -> None:
        hexdata = json.dumps(data).encode().hex()
        cmd = f"add-generic-password -U -s {KEYCHAIN_SERVICE} -a {KEYCHAIN_ACCOUNT} -X {hexdata}\n"
        res = subprocess.run(["security", "-i"], input=cmd, capture_output=True, text=True)
        if res.returncode != 0 or self.load().get("refresh_token") != data.get("refresh_token"):
            raise FreshBooksError(f"could not write Keychain item: {res.stderr.strip()}")


class FileStore(TokenStore):
    def __init__(self, path: Path | None = None):
        self.path = path or TOKEN_FILE

    def load(self) -> dict:
        return json.loads(self.decode(self.path.read_bytes())) if self.path.exists() else {}

    def save(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(self.encode(json.dumps(data).encode("utf-8")))
        os.replace(tmp, self.path)

    def encode(self, raw: bytes) -> bytes:
        return raw

    def decode(self, raw: bytes) -> str:
        return raw.decode("utf-8")


class DpapiStore(FileStore):
    """Windows: the token file is encrypted with DPAPI for the current user."""

    def __init__(self, path: Path | None = None):
        super().__init__(path or CONFIG_DIR / "tokens.dpapi")

    @staticmethod
    def _crypt(data: bytes, protect: bool) -> bytes:
        import ctypes
        from ctypes import wintypes

        class DataBlob(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

        buf = ctypes.create_string_buffer(data, len(data))
        blob_in = DataBlob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        blob_out = DataBlob()
        crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
        ui_forbidden = 0x1
        if protect:
            ok = crypt32.CryptProtectData(ctypes.byref(blob_in), ctypes.c_wchar_p("timesheet"), None, None,
                                          None, ui_forbidden, ctypes.byref(blob_out))
        else:
            ok = crypt32.CryptUnprotectData(ctypes.byref(blob_in), None, None, None, None, ui_forbidden,
                                            ctypes.byref(blob_out))
        if not ok:
            raise FreshBooksError(f"DPAPI {'encrypt' if protect else 'decrypt'} failed: {ctypes.WinError()}")
        try:
            return ctypes.string_at(blob_out.pbData, blob_out.cbData)
        finally:
            kernel32.LocalFree(blob_out.pbData)

    def encode(self, raw: bytes) -> bytes:
        return self._crypt(raw, protect=True)

    def decode(self, raw: bytes) -> str:
        return self._crypt(raw, protect=False).decode("utf-8")


def default_store() -> TokenStore:
    if ts_config.IS_MACOS and shutil.which("security"):
        return KeychainStore()
    if ts_config.IS_WINDOWS:
        return DpapiStore()
    return FileStore()


@contextlib.contextmanager
def token_lock():
    """Serialise refreshes: a second concurrent refresh would burn the single-use token."""
    with ts_config.file_lock(LOCK_FILE):
        yield


# ── HTTP ──────────────────────────────────────────────────────────────────────

def http_json(method: str, url: str, body: dict | None = None, token: str | None = None,
              opener=urllib.request.urlopen) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    req.add_header("Accept", "application/json")
    req.add_header("User-Agent", "timesheet-automation/1.0")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with opener(req, timeout=30) as resp:
            raw = resp.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as err:
        detail = err.read().decode("utf-8", "ignore")[:500]
        raise FreshBooksError(f"{method} {url.split('?')[0]} → HTTP {err.code}: {detail}") from err
    except urllib.error.URLError as err:
        raise FreshBooksError(f"{method} {url.split('?')[0]} → network error: {err.reason}") from err


class Client:
    def __init__(self, cfg: dict, store: TokenStore | None = None, opener=urllib.request.urlopen):
        self.cfg = cfg
        self.store = store or default_store()
        self.opener = opener

    # tokens
    def access_token(self, force_refresh: bool = False) -> str:
        with token_lock():
            tok = self.store.load()
            if not tok.get("refresh_token"):
                raise FreshBooksError("not signed in to FreshBooks; run /freshbooks-timesheet:login "
                                      "(or `freshbooks.py login` in a terminal)")
            if not force_refresh and tok.get("access_token") and tok.get("expires_at", 0) > time.time() + 300:
                return tok["access_token"]
            if tok.get("relay"):  # signed in through the plugin's relay, which adds the client secret
                resp = http_json("POST", f"{tok['relay']}/token", {
                    "grant_type": "refresh_token",
                    "refresh_token": tok["refresh_token"],
                }, opener=self.opener)
            else:  # the user's own FreshBooks app (`freshbooks.py auth`)
                resp = http_json("POST", TOKEN_URL, {
                    "grant_type": "refresh_token",
                    "client_id": tok["client_id"],
                    "client_secret": tok["client_secret"],
                    "refresh_token": tok["refresh_token"],
                    "redirect_uri": tok["redirect_uri"],
                }, opener=self.opener)
            self._store_token_response(tok, resp)
            return resp["access_token"]

    def _store_token_response(self, tok: dict, resp: dict) -> None:
        if "access_token" not in resp or "refresh_token" not in resp:
            raise FreshBooksError(f"unexpected token response keys: {sorted(resp)}")
        tok.update({
            "access_token": resp["access_token"],
            "refresh_token": resp["refresh_token"],
            "expires_at": time.time() + int(resp.get("expires_in", 3600)),
        })
        self.store.save(tok)

    def exchange_code(self, client_id: str, client_secret: str, redirect_uri: str, code: str) -> None:
        resp = http_json("POST", TOKEN_URL, {
            "grant_type": "authorization_code",
            "client_id": client_id,
            "client_secret": client_secret,
            "code": code,
            "redirect_uri": redirect_uri,
        }, opener=self.opener)
        with token_lock():
            self._store_token_response(
                {"client_id": client_id, "client_secret": client_secret, "redirect_uri": redirect_uri}, resp)

    def exchange_relay_code(self, relay: str, code: str, verifier: str) -> None:
        """Browser sign-in (login.py): the relay adds the client secret; we prove the PKCE verifier."""
        resp = http_json("POST", f"{relay}/token", {
            "grant_type": "authorization_code",
            "code": code,
            "code_verifier": verifier,
        }, opener=self.opener)
        with token_lock():
            self._store_token_response({"relay": relay}, resp)

    # api
    def call(self, method: str, path: str, body: dict | None = None, params: dict | None = None) -> dict:
        url = f"{API}{path}"
        if params:
            url += "?" + urllib.parse.urlencode(params)
        try:
            return http_json(method, url, body, self.access_token(), opener=self.opener)
        except FreshBooksError as err:
            if "HTTP 401" not in str(err):
                raise
            return http_json(method, url, body, self.access_token(force_refresh=True), opener=self.opener)

    def me(self) -> dict:
        return self.call("GET", "/auth/api/v1/users/me").get("response", {})

    def services(self, business_id: str) -> list:
        return self.call("GET", f"/comments/business/{business_id}/services", params={"per_page": 100}).get("services", [])

    def projects(self, business_id: str) -> list:
        return self.call("GET", f"/projects/business/{business_id}/projects", params={"per_page": 100}).get("projects", [])

    def entries_range(self, business_id: str, identity_id: str, first: date, last: date) -> list:
        start, _ = day_bounds_utc(first)
        _, end = day_bounds_utc(last)
        path = f"/timetracking/business/{business_id}/time_entries"
        out, page = [], 1
        while True:
            # Without team=true FreshBooks returns only the signed-in user's entries, which is what we want.
            # Filtering by identity_id would need team=true, and team members may not be allowed to use it.
            params = {"started_from": start, "started_to": end, "per_page": 100, "page": page}
            resp = self.call("GET", path, params=params)
            out.extend(resp.get("time_entries", []))
            if page >= int((resp.get("meta") or {}).get("pages", 1) or 1):
                return out
            page += 1

    def entries(self, business_id: str, identity_id: str, day: date) -> list:
        return self.entries_range(business_id, identity_id, day, day)

    def create_entry(self, business_id: str, entry: dict) -> dict:
        path = f"/timetracking/business/{business_id}/time_entries"
        return self.call("POST", path, {"time_entry": entry}).get("time_entry", {})

    def delete_entry(self, business_id: str, entry_id) -> None:
        self.call("DELETE", f"/timetracking/business/{business_id}/time_entries/{entry_id}")


# ── Domain ────────────────────────────────────────────────────────────────────

def utc_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def day_bounds_utc(day: date) -> tuple:
    start = datetime.combine(day, datetime.min.time()).astimezone()
    end = start + timedelta(days=1) - timedelta(seconds=1)
    return utc_iso(start), utc_iso(end)


def local_date(started_at: str) -> date | None:
    try:
        return datetime.fromisoformat(started_at.replace("Z", "+00:00")).astimezone().date()
    except (AttributeError, ValueError):
        return None


def day_times(cfg: dict, day: date, times: dict | None = None) -> dict:
    """The Meetings note and both lengths: what the user chose in the window, else config.env's for `day`."""
    meeting, general = ts_config.day_minutes(cfg, day)
    out = {"meeting_note": cfg["STANDUP_NOTE"], "meeting_minutes": meeting, "general_minutes": general}
    out.update({k: v for k, v in (times or {}).items() if k in out and v not in (None, "")})
    return out


def build_entries(cfg: dict, day: date, note: str, times: dict | None = None) -> list:
    """The day's Meetings and General entries, or only General when the meeting has no minutes."""
    hh, mm = (int(x) for x in cfg["DAY_START"].split(":"))
    start = datetime.combine(day, datetime.min.time()).replace(hour=hh, minute=mm).astimezone()
    chosen = day_times(cfg, day, times)
    standup_s = int(chosen["meeting_minutes"]) * 60
    general_s = int(chosen["general_minutes"]) * 60
    common = {"is_logged": True}
    for key, field in (("FB_IDENTITY_ID", "identity_id"), ("FB_PROJECT_ID", "project_id"),
                       ("FB_BILL_CLIENT_ID", "client_id")):
        if cfg.get(key):
            common[field] = int(cfg[key])
    standup = dict(common, kind="standup", duration=standup_s, note=chosen["meeting_note"],
                   started_at=utc_iso(start))
    general = dict(common, kind="general", duration=general_s, note=note.strip(),
                   started_at=utc_iso(start + timedelta(seconds=standup_s)))
    if cfg.get("FB_SERVICE_MEETING_ID"):
        standup["service_id"] = int(cfg["FB_SERVICE_MEETING_ID"])
    if cfg.get("FB_SERVICE_GENERAL_ID"):
        general["service_id"] = int(cfg["FB_SERVICE_GENERAL_ID"])
    return [standup, general] if standup_s else [general]


def _mark(note) -> str:
    """A note as compared to find the Meetings entry: line breaks and runs of spaces don't count."""
    return " ".join(str(note or "").split())


def _note_set(standup_notes) -> set:
    return {_mark(n) for n in ([standup_notes] if isinstance(standup_notes, str) else standup_notes)}


def meeting_notes(cfg: dict, day: date) -> set:
    """Notes that mark the day's Meetings entry: config.env's, and the one chosen in the window
    when that day was posted with another (post_day keeps it in the state file)."""
    chosen = load_state().get(MEETING_NOTES, {}).get(day.isoformat())
    return {cfg["STANDUP_NOTE"]} | ({chosen} if chosen else set())


def pending_entries(planned: list, existing: list, standup_notes) -> list:
    """Drop planned entries that already exist that day (idempotency).

    standup_notes: the note, or the set of notes, that marks a Meetings entry.
    """
    notes = _note_set(standup_notes)
    has_standup = any(_mark(e.get("note")) in notes for e in existing)
    has_other = any(_mark(e.get("note")) not in notes for e in existing)
    out = []
    for entry in planned:
        if entry["kind"] == "standup" and has_standup:
            continue
        if entry["kind"] == "general" and has_other:
            continue
        out.append(entry)
    return out


def needs_meeting(cfg: dict, day: date) -> bool:
    """Whether `day` needs a Meetings entry: not outside STANDUP_DAYS, nor after posting it without one."""
    return ts_config.day_minutes(cfg, day)[0] > 0 and day.isoformat() not in load_state().get(NO_MEETING, [])


def day_complete(existing: list, standup_notes, meeting: bool = True) -> bool:
    """Whether the day has all its entries. meeting: what needs_meeting() says for that day."""
    marks = _note_set(standup_notes)
    notes = [_mark(e.get("note")) for e in existing]
    return any(n not in marks for n in notes) and (not meeting or any(n in marks for n in notes))


def load_state() -> dict:
    return json.loads(ts_config.read_text(STATE_FILE)) if STATE_FILE.exists() else {}


def save_state(state: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    ts_config.write_text(STATE_FILE, json.dumps(state, indent=1))


def _set_no_meeting(state: dict, day: date, no_meeting: bool) -> None:
    days = set(state.pop(NO_MEETING, [])) - {day.isoformat()}
    if no_meeting:
        days.add(day.isoformat())
    if days:
        state[NO_MEETING] = sorted(days)


def post_day(cfg: dict, client: Client, day: date, note: str, times: dict | None = None) -> dict:
    """Create the missing entries for `day`. Callers are responsible for user confirmation.

    times: the Meetings note and lengths chosen in the window (see day_times); None uses config.env's.
    """
    if not note.strip():
        raise FreshBooksError("empty note")
    require(cfg, "FB_BUSINESS_ID", "FB_SERVICE_MEETING_ID", "FB_SERVICE_GENERAL_ID")
    planned = build_entries(cfg, day, note, times)
    meeting_note = day_times(cfg, day, times)["meeting_note"]
    existing = client.entries(cfg["FB_BUSINESS_ID"], cfg.get("FB_IDENTITY_ID", ""), day)
    todo = pending_entries(planned, existing, meeting_notes(cfg, day) | {meeting_note})
    created = []
    state = load_state()
    # Both are saved before posting, so later runs recognize the day's Meetings entry and don't add
    # another, or know that the day has none.
    _set_no_meeting(state, day, all(e["kind"] != "standup" for e in planned))
    if _mark(meeting_note) != _mark(cfg["STANDUP_NOTE"]) and any(e["kind"] == "standup" for e in todo):
        state.setdefault(MEETING_NOTES, {})[day.isoformat()] = meeting_note
    save_state(state)
    for entry in todo:
        payload = {k: v for k, v in entry.items() if k != "kind"}
        res = client.create_entry(cfg["FB_BUSINESS_ID"], payload)
        created.append({"kind": entry["kind"], "id": res.get("id"), "duration": entry["duration"]})
        state.setdefault(day.isoformat(), []).append(res.get("id"))
        save_state(state)
    return {"date": day.isoformat(), "created": created,
            "skipped": [e["kind"] for e in planned if e not in todo]}


def undo_day(cfg: dict, client: Client, day: date) -> list:
    require(cfg, "FB_BUSINESS_ID")
    state = load_state()
    ids = state.get(day.isoformat(), [])
    for entry_id in ids:
        client.delete_entry(cfg["FB_BUSINESS_ID"], entry_id)
    state.pop(day.isoformat(), None)
    chosen = state.get(MEETING_NOTES, {})
    chosen.pop(day.isoformat(), None)
    if not chosen:
        state.pop(MEETING_NOTES, None)
    _set_no_meeting(state, day, False)
    save_state(state)
    return ids


def hours_report(cfg: dict, client: Client, first: date, last: date, today: date | None = None) -> list:
    """One row per day: hours logged and a status (ok / partial / missing / off / future)."""
    require(cfg, "FB_BUSINESS_ID")
    today = today or date.today()
    entries = client.entries_range(cfg["FB_BUSINESS_ID"], cfg.get("FB_IDENTITY_ID", ""), first, last)
    per_day: dict = {}
    for e in entries:
        d = local_date(e.get("started_at") or "")
        if d:
            per_day.setdefault(d, []).append(e)
    expected = ts_config.expected_seconds(cfg)
    rows, day = [], first
    while day <= last:
        items = per_day.get(day, [])
        seconds = sum(int(e.get("duration") or 0) for e in items)
        if not ts_config.is_workday(day, cfg):
            status = "off"
        elif day > today:
            status = "future"
        elif seconds == 0:
            status = "missing"
        elif seconds < expected:
            status = "partial"
        else:
            status = "ok"
        rows.append({"date": day.isoformat(), "weekday": WEEKDAYS[day.weekday()],
                     "hours": round(seconds / 3600, 2), "entries": len(items), "status": status})
        day += timedelta(days=1)
    return rows


def format_hours(rows: list) -> str:
    lines = [f"{r['date']} {r['weekday']}  {r['hours']:>5.2f} h  {r['entries']} entries  {r['status']}" for r in rows]
    total = sum(r["hours"] for r in rows)
    missing = [r["date"] for r in rows if r["status"] in ("missing", "partial")]
    lines.append(f"Total: {total:.2f} h" + (f" · needs attention: {', '.join(missing)}" if missing else ""))
    return "\n".join(lines)


# ── Commands ──────────────────────────────────────────────────────────────────

def cmd_auth(cfg: dict, client: Client, _args) -> int:
    print("1) In FreshBooks: https://my.freshbooks.com/#/developer → Create app")
    print(f"   Redirect URI: {cfg['FB_REDIRECT_URI']}")
    print(f"   Scopes: {' '.join(SCOPES)}")
    client_id = input("Client ID: ").strip()
    client_secret = getpass.getpass("Client Secret (hidden): ").strip()
    url = AUTHORIZE_URL + "?" + urllib.parse.urlencode(
        {"response_type": "code", "client_id": client_id, "redirect_uri": cfg["FB_REDIRECT_URI"]})
    print(f"\n2) Open this URL, approve, and copy the address you land on (the page will not load):\n{url}\n")
    pasted = input("Paste the full redirect URL or just the code: ").strip()
    code = urllib.parse.parse_qs(urllib.parse.urlparse(pasted).query).get("code", [pasted])[0]
    client.exchange_code(client_id, client_secret, cfg["FB_REDIRECT_URI"], code)
    print("✓ Tokens stored. Next: `freshbooks.py discover`")
    return 0


def discover(client: Client) -> dict:
    """Who is signed in, and the businesses, projects and services they can log time to."""
    me = client.me()
    out = {
        "identity_id": me.get("identity_id") or me.get("id"),
        "name": f"{me.get('first_name', '')} {me.get('last_name', '')}".strip(),
        "email": me.get("email", ""),
        "businesses": [],
    }
    for m in me.get("business_memberships") or []:
        biz = m.get("business") or {}
        if not biz.get("id"):
            continue
        entry = {"id": biz["id"], "name": biz.get("name"), "role": m.get("role")}
        for label, fetch, fields in (("projects", client.projects, ("id", "title", "client_id")),
                                     ("services", client.services, ("id", "name"))):
            try:
                entry[label] = [{k: item.get(k) for k in fields} for item in fetch(biz["id"])]
            except FreshBooksError as err:
                entry[label] = []
                entry[f"{label}_error"] = str(err)
        out["businesses"].append(entry)
    return out


CONFIG_KEYS = ("FB_BUSINESS_ID", "FB_IDENTITY_ID", "FB_PROJECT_ID", "FB_BILL_CLIENT_ID",
               "FB_SERVICE_MEETING_ID", "FB_SERVICE_GENERAL_ID")


def choose(found: dict, business_id, standup_service_id, general_service_id, project_id=None) -> dict:
    """Validate the user's picks against `discover()` and return the config.env values to write."""
    def same(a, b) -> bool:
        return str(a) == str(b)

    biz = next((b for b in found["businesses"] if same(b["id"], business_id)), None)
    if biz is None:
        names = ", ".join(f"{b['id']} ({b['name']})" for b in found["businesses"]) or "none"
        raise FreshBooksError(f"business {business_id} is not one of yours: {names}")
    values = {"FB_BUSINESS_ID": str(biz["id"]), "FB_IDENTITY_ID": str(found["identity_id"] or ""),
              "FB_PROJECT_ID": "", "FB_BILL_CLIENT_ID": ""}
    if project_id not in (None, ""):
        project = next((p for p in biz["projects"] if same(p["id"], project_id)), None)
        if project is None and biz["projects"]:
            raise FreshBooksError(f"project {project_id} is not in {biz['name']}")
        values["FB_PROJECT_ID"] = str(project_id)
        values["FB_BILL_CLIENT_ID"] = str((project or {}).get("client_id") or "")
    for key, service_id in (("FB_SERVICE_MEETING_ID", standup_service_id),
                            ("FB_SERVICE_GENERAL_ID", general_service_id)):
        if service_id in (None, ""):
            raise FreshBooksError(f"{key} is required")
        if biz["services"] and not any(same(s["id"], service_id) for s in biz["services"]):
            raise FreshBooksError(f"service {service_id} is not in {biz['name']}")
        values[key] = str(service_id)
    return values


def cmd_discover(cfg: dict, client: Client, _args) -> int:
    found = discover(client)
    print(f"identity_id: {found['identity_id']}  ({found['name']}, {found['email']})")
    for biz in found["businesses"]:
        print(f"\nbusiness_id: {biz['id']}  name: {biz['name']}  role: {biz['role']}")
        for label, name_key in (("services", "name"), ("projects", "title")):
            if f"{label}_error" in biz:
                print(f"  {label}: unavailable ({biz[label + '_error']})")
                continue
            print(f"  {label}:")
            for item in biz[label]:
                extra = f" client_id={item.get('client_id')}" if label == "projects" else ""
                print(f"    {item.get('id'):>10}  {item.get(name_key)}{extra}")
    print("\nFill config.env with FB_BUSINESS_ID, FB_IDENTITY_ID, FB_PROJECT_ID,"
          " FB_SERVICE_MEETING_ID, FB_SERVICE_GENERAL_ID.")
    return 0


def cmd_login(cfg: dict, client: Client, _args) -> int:
    import login  # local: keeps http.server out of the scheduled run

    print("Opening FreshBooks in your browser…")
    shown = False
    while True:
        result = login.run(cfg, client, wait_seconds=30)
        if result["status"] == "waiting":
            if not result["browser_opened"] and not shown:
                print(f"Open this link to sign in:\n{result['url']}")
                shown = True
            continue
        if result["status"] == "signed_in":
            print(f"✓ Signed in as {result['name']} {result['email']}. Next: `freshbooks.py discover`")
            return 0
        raise FreshBooksError(result.get("error") or "the sign-in link expired; run `login` again")


def cmd_list(cfg: dict, client: Client, args) -> int:
    require(cfg, "FB_BUSINESS_ID")
    entries = client.entries(cfg["FB_BUSINESS_ID"], cfg.get("FB_IDENTITY_ID", ""), args.date)
    if args.json:
        print(json.dumps(entries))
        return 0
    for e in entries:
        hours = (e.get("duration") or 0) / 3600
        print(f"{e.get('id')}  {e.get('started_at')}  {hours:.2f}h  service={e.get('service_id')}  "
              f"{(e.get('note') or '')[:70]!r}")
    print(f"{len(entries)} entries")
    return 0


def cmd_hours(cfg: dict, client: Client, args) -> int:
    today = date.today()
    first = args.date_from or today - timedelta(days=today.weekday())
    last = args.date_to or today
    rows = hours_report(cfg, client, first, last)
    print(json.dumps(rows) if args.json else format_hours(rows))
    return 0


def cmd_post(cfg: dict, client: Client, args) -> int:
    note = ts_config.read_text(Path(args.note_file)) if args.note_file else (args.note or "")
    if not note.strip():
        raise FreshBooksError("empty note")
    if args.dry_run:
        print(json.dumps({"dry_run": True, "entries": build_entries(cfg, args.date, note)},
                         indent=1, ensure_ascii=False))
        return 0
    print(json.dumps(post_day(cfg, client, args.date, note), ensure_ascii=False))
    return 0


def cmd_undo(cfg: dict, client: Client, args) -> int:
    ids = undo_day(cfg, client, args.date)
    print(f"deleted {ids}" if ids else f"nothing recorded for {args.date}")
    return 0


def main(argv: list | None = None) -> int:
    ap = argparse.ArgumentParser(description="FreshBooks time entries")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("login")
    sub.add_parser("auth")
    sub.add_parser("discover")
    for name in ("list", "post", "undo"):
        p = sub.add_parser(name)
        p.add_argument("--date", type=date.fromisoformat, default=date.today())
        if name == "list":
            p.add_argument("--json", action="store_true")
        if name == "post":
            g = p.add_mutually_exclusive_group(required=True)
            g.add_argument("--note")
            g.add_argument("--note-file")
            p.add_argument("--dry-run", action="store_true")
    hp = sub.add_parser("hours")
    hp.add_argument("--from", dest="date_from", type=date.fromisoformat)
    hp.add_argument("--to", dest="date_to", type=date.fromisoformat)
    hp.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    cfg = load_config()
    handlers = {"login": cmd_login, "auth": cmd_auth, "discover": cmd_discover, "list": cmd_list, "hours": cmd_hours,
                "post": cmd_post, "undo": cmd_undo}
    try:
        return handlers[args.cmd](cfg, Client(cfg), args)
    except (FreshBooksError, ts_config.ConfigError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
