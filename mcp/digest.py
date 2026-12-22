#!/usr/bin/env python3
"""Compact digest of one day's Claude Code activity, read from session transcripts.

Reads ~/.claude/projects/**/*.jsonl, keeps only records whose timestamp falls on
the given local date, and prints a small JSON summary (sessions, prompts, tickets,
PRs, research, tool usage) that the /timesheet skill turns into a paragraph.

Usage:
    python3 digest.py [--date YYYY-MM-DD] [--projects-dir PATH]

Config (config.env or environment):
    TIMESHEET_JIRA_KEYS   Comma-separated Jira project keys (e.g. "REV,PLAT").
                          When set, only tickets with these prefixes are kept.
    TIMESHEET_EXCLUDE     Comma-separated substrings; sessions whose cwd contains
                          any of them are ignored (e.g. personal projects).
    TIMESHEET_LANG        Language for the timesheet note (default "English").
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

import ts_config

PROMPT_MAX_CHARS = 300
PROMPTS_PER_SESSION = 10
ACTIVE_GAP_MINUTES = 15
SELF_NAME = "timesheet"
MARKER = "[timesheet-automation]"  # first words of the scheduled flow's prompt (notes.MARKER)

TICKET_RE = re.compile(r"\b([A-Z][A-Z0-9]{1,9})-(\d{1,6})\b")
TICKET_STOPLIST = {
    "UTF", "SHA", "ISO", "RFC", "HTTP", "TLS", "SSL", "AES", "RSA", "GPT", "MD5",
    "PEP", "ES", "UTC", "GMT", "CVE", "COVID", "X", "CP", "IEC", "TCP", "UDP",
    "IPV", "H", "WCAG", "OWASP", "A", "B", "V", "OFL", "GPL", "LGPL", "MPL",
    "CC", "BY", "SA", "WIN", "PR",
}
PR_URL_RE = re.compile(r"github\.com/([\w.-]+)/([\w.-]+)/pull/(\d+)")
GH_PR_RE = re.compile(r"\bgh\s+pr\s+(review|view|diff|checkout|create|merge|comment|checks|edit)\b(?:\s+(\d+))?")
GIT_RE = re.compile(r"\bgit\s+(commit|push|merge|rebase|cherry-pick)\b")
COMMAND_RE = re.compile(r"<command-name>/?([^<\s]+)</command-name>")

SECRET_PATTERNS = [
    re.compile(r"\b(sk|pk|rk)-[A-Za-z0-9_-]{16,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
    re.compile(r"(?i)\b(password|passwd|secret|token|api[_-]?key)\s*[:=]\s*\S+"),
    re.compile(r"\b[A-Za-z0-9+/_-]{40,}={0,2}"),
]


def redact(text: str) -> str:
    for pat in SECRET_PATTERNS:
        text = pat.sub("[REDACTED]", text)
    return text


def parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone()
    except ValueError:
        return None


def jira_keys_filter(cfg: dict) -> set[str] | None:
    raw = (cfg.get("TIMESHEET_JIRA_KEYS") or "").strip()
    return {k.strip().upper() for k in raw.split(",") if k.strip()} or None


def find_tickets(text: str, allowed: set[str] | None) -> set[str]:
    found = set()
    for prefix, num in TICKET_RE.findall(text or ""):
        if allowed is not None:
            if prefix in allowed:
                found.add(f"{prefix}-{num}")
        elif prefix not in TICKET_STOPLIST:
            found.add(f"{prefix}-{num}")
    return found


def human_prompt(record: dict) -> str | None:
    """Return the text a person typed, or None for tool results / meta records."""
    if record.get("type") != "user" or record.get("isSidechain") or record.get("isMeta"):
        return None
    content = (record.get("message") or {}).get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        if any(isinstance(c, dict) and c.get("type") == "tool_result" for c in content):
            return None
        parts = [c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text"]
        return "\n".join(p for p in parts if p) or None
    return None


def clean_prompt(text: str) -> str | None:
    """Strip harness wrappers; return None when nothing a person wrote remains."""
    text = re.sub(r"(?s)<system-reminder>.*?</system-reminder>", "", text)
    text = re.sub(r"(?s)<local-command-(stdout|stderr)>.*?</local-command-\1>", "", text)
    text = re.sub(r"(?s)<command-(message|name)>.*?</command-\1>", "", text)
    text = re.sub(r"(?s)<command-args>(.*?)</command-args>", r"\1", text)
    # Any other wrapper left at the start. Case-insensitive, and the end tag may carry spaces or
    # attributes (</tag >), so a tag spelled differently is not left in the prompt (CodeQL py/bad-tag-filter).
    text = re.sub(r"(?is)<[a-z_-]+>.*?</[a-z_-]+[^>]*>", "", text) if text.lstrip().startswith("<") else text
    text = " ".join(text.split())
    if not text or text.startswith("Caveat:") or text.startswith("[Request interrupted"):
        return None
    text = redact(text)
    return text[:PROMPT_MAX_CHARS] + ("…" if len(text) > PROMPT_MAX_CHARS else "")


def mcp_server(tool_name: str) -> str | None:
    if not tool_name.startswith("mcp__"):
        return None
    parts = tool_name.split("__")
    return parts[1] if len(parts) > 2 else tool_name


class Session:
    def __init__(self, session_id: str):
        self.id = session_id
        self.cwd = ""
        self.branches: set[str] = set()
        self.timestamps: list[datetime] = []
        self.prompts: list[str] = []
        self.commands: list[str] = []
        self.tickets: set[str] = set()
        self.prs: dict[str, set[str]] = {}
        self.git_actions: Counter = Counter()
        self.web_searches: list[str] = []
        self.fetched_domains: set[str] = set()
        self.tools: Counter = Counter()
        self.mcp: Counter = Counter()
        self.skills: set[str] = set()

    def add_pr(self, ref: str, action: str) -> None:
        self.prs.setdefault(ref, set()).add(action)

    def active_minutes(self) -> int:
        ts = sorted(self.timestamps)
        total = timedelta()
        for a, b in zip(ts, ts[1:]):
            gap = b - a
            if gap <= timedelta(minutes=ACTIVE_GAP_MINUTES):
                total += gap
        return round(total.total_seconds() / 60)

    def pick_prompts(self) -> list[str]:
        seen, unique = set(), []
        for p in self.prompts:
            if p not in seen:
                seen.add(p)
                unique.append(p)
        if len(unique) <= PROMPTS_PER_SESSION:
            return unique
        head = PROMPTS_PER_SESSION - 2
        return unique[:head] + unique[-2:]

    def to_json(self) -> dict:
        ts = sorted(self.timestamps)
        out = {
            "project": Path(self.cwd).name if self.cwd else "?",
            "cwd": self.cwd,
            "branches": sorted(b for b in self.branches if b and b != "HEAD"),
            "start": ts[0].strftime("%H:%M") if ts else None,
            "end": ts[-1].strftime("%H:%M") if ts else None,
            "active_minutes": self.active_minutes(),
            "prompts": self.pick_prompts(),
        }
        optional = {
            "slash_commands": sorted(set(self.commands)),
            "skills": sorted(self.skills),
            "tickets": sorted(self.tickets),
            "prs": {ref: sorted(acts) for ref, acts in sorted(self.prs.items())},
            "git": dict(self.git_actions),
            "web_searches": self.web_searches[:8],
            "fetched_domains": sorted(self.fetched_domains)[:8],
            "tools": dict(self.tools.most_common(8)),
            "mcp_servers": dict(self.mcp),
        }
        out.update({k: v for k, v in optional.items() if v})
        return out


def is_self_prompt(raw: str) -> bool:
    """Prompts that ask for the timesheet itself are not work to report."""
    text = raw.lstrip()
    if MARKER in raw or text.startswith(f"/{SELF_NAME}"):
        return True
    return any(SELF_NAME in cmd for cmd in COMMAND_RE.findall(raw))


def is_self_tool(name: str, inp: dict) -> bool:
    server = mcp_server(name) or ""
    if SELF_NAME in server:
        return True
    if name == "Skill" and SELF_NAME in str(inp.get("skill", "")):
        return True
    if name == "Bash":
        cmd = str(inp.get("command", ""))
        return any(f"{script}.py" in cmd for script in ("timesheet", "digest", "freshbooks"))
    return False


def process_tool_use(sess: Session, block: dict, allowed: set[str] | None) -> None:
    name = block.get("name") or ""
    inp = block.get("input") or {}
    if is_self_tool(name, inp):
        return
    server = mcp_server(name)
    if not server:
        sess.tools[name] += 1
    else:
        sess.mcp[server] += 1
        sess.tickets |= find_tickets(json.dumps(inp), allowed)
    if name == "Bash":
        cmd = str(inp.get("command", ""))
        for verb, num in GH_PR_RE.findall(cmd):
            repo = Path(sess.cwd).name if sess.cwd else "?"
            sess.add_pr(f"{repo}#{num}" if num else f"{repo}#(current branch)", verb)
        for verb in GIT_RE.findall(cmd):
            sess.git_actions[verb] += 1
        for owner, repo, num in PR_URL_RE.findall(cmd):
            sess.add_pr(f"{repo}#{num}", "referenced")
    elif name == "WebSearch":
        q = str(inp.get("query", "")).strip()
        if q:
            sess.web_searches.append(redact(q)[:120])
    elif name == "WebFetch":
        m = re.match(r"https?://([^/]+)", str(inp.get("url", "")))
        if m:
            sess.fetched_domains.add(m.group(1))
    elif name == "Skill":
        skill = str(inp.get("skill", ""))
        if skill:
            sess.skills.add(skill)
    elif name == "Agent" and inp.get("subagent_type"):
        sess.tools[f"Agent:{inp['subagent_type']}"] += 1


def iter_records(path: Path):
    with path.open(encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue


def projects_dir(cfg: dict) -> Path:
    return Path(cfg.get("TIMESHEET_PROJECTS_DIR") or ts_config.claude_projects_dir())


def build_digest(target: date, projects_dir: Path) -> dict:
    cfg = ts_config.load_config()
    allowed = jira_keys_filter(cfg)
    excludes = [e.strip() for e in (cfg.get("TIMESHEET_EXCLUDE") or "").split(",") if e.strip()]
    sessions: dict[str, Session] = {}
    day_start = datetime.combine(target, datetime.min.time()).astimezone()

    for path in sorted(projects_dir.glob("*/*.jsonl")):
        # Skip files untouched since the day began (cheap pre-filter).
        try:
            if datetime.fromtimestamp(path.stat().st_mtime).astimezone() < day_start:
                continue
        except OSError:
            continue
        for rec in iter_records(path):
            ts = parse_ts(rec.get("timestamp"))
            if ts is None or ts.date() != target or rec.get("isSidechain"):
                continue
            sid = rec.get("sessionId") or path.stem
            sess = sessions.setdefault(sid, Session(sid))
            sess.timestamps.append(ts)
            if rec.get("cwd"):
                sess.cwd = rec["cwd"]
            if rec.get("gitBranch"):
                sess.branches.add(rec["gitBranch"])
                sess.tickets |= find_tickets(rec["gitBranch"], allowed)

            raw = human_prompt(rec)
            if raw is not None:
                if is_self_prompt(raw):
                    continue
                sess.commands.extend(COMMAND_RE.findall(raw))
                sess.tickets |= find_tickets(raw, allowed)
                for owner, repo, num in PR_URL_RE.findall(raw):
                    sess.add_pr(f"{repo}#{num}", "referenced")
                text = clean_prompt(raw)
                if text:
                    sess.prompts.append(text)
            elif rec.get("type") == "assistant":
                for block in (rec.get("message") or {}).get("content") or []:
                    if isinstance(block, dict) and block.get("type") == "tool_use":
                        process_tool_use(sess, block, allowed)

    kept = [
        s for s in sessions.values()
        if (s.prompts or s.prs)  # a ticket in the branch name alone is not activity
        and not any(e in s.cwd for e in excludes)
    ]
    kept.sort(key=lambda s: min(s.timestamps))
    all_tickets = sorted(set().union(*(s.tickets for s in kept))) if kept else []
    all_prs = sorted({ref for s in kept for ref in s.prs})
    return {
        "date": target.isoformat(),
        "note_language": cfg.get("TIMESHEET_LANG") or "English",
        "timezone": datetime.now().astimezone().tzname(),
        "session_count": len(kept),
        "active_minutes_total": sum(s.active_minutes() for s in kept),
        "tickets": all_tickets,
        "prs": all_prs,
        "sessions": [s.to_json() for s in kept],
    }


def main(argv: list[str] | None = None) -> int:
    ts_config.utf8_output()
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--date", default=date.today().isoformat(), help="YYYY-MM-DD (local), default today")
    ap.add_argument("--projects-dir", default=str(projects_dir(ts_config.load_config())))
    args = ap.parse_args(argv)
    try:
        target = date.fromisoformat(args.date)
    except ValueError:
        print(f"invalid --date: {args.date}", file=sys.stderr)
        return 2
    digest = build_digest(target, Path(args.projects_dir))
    json.dump(digest, sys.stdout, ensure_ascii=False, indent=1)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
