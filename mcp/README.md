# Timesheet MCP

Local MCP server to draft, review and log hours in FreshBooks from your Claude Code sessions. It works on macOS, Linux and Windows and uses only the Python standard library (3.9+). It only connects to FreshBooks and, when you sign in or a token is renewed, to the plugin's sign-in relay ([worker/](../worker/README.md)), which stores nothing. No tool posts anything until the user presses **Publish** in the confirmation window.

## Install

```bash
python3 mcp/freshbooks.py login      # sign in in the browser; tokens go to Keychain (macOS), a 600 file (Linux) or DPAPI (Windows)
python3 mcp/freshbooks.py discover   # ids for config.env
```

`login` goes through the plugin's sign-in relay ([worker/](../worker/README.md)), which keeps the secret of the shared app. If you'd rather not use it, create your own app in the [developer portal](https://my.freshbooks.com/#/developer) (redirect `https://localhost/callback`) and use `auth` instead of `login`.

**Claude Code**

```bash
claude mcp add -s user timesheet -- python3 /path/to/timesheet-automation/mcp/server.py
```

On Windows, use `py` (or `python`) instead of `python3`, here and in the other commands. In PowerShell, a command that starts with a quoted path needs `&` in front.

**Claude Desktop** (`claude_desktop_config.json`)

```json
{
  "mcpServers": {
    "timesheet": {
      "command": "python3",
      "args": ["/path/to/timesheet-automation/mcp/server.py"]
    }
  }
}
```

The config is read from `config.env` in `~/.config/timesheet` (macOS and Linux) or `%APPDATA%\timesheet` (Windows); see `config.example.env` in the repo root. `scripts/setup.py --with-mcp` creates it, registers the server in Claude Code and installs the daily run. With the plugin you don't need to register it: the plugin brings its own `.mcp.json`.

## Use

In Claude Code, the `/mcp__timesheet__daily_note` prompt runs the whole flow: it builds the digest, writes the note, shows it and sends it to confirmation. Plain language works too: "draft my timesheet for today", "how many hours have I logged this week?".

## Tools

| Tool | What it does |
|---|---|
| `timesheet_login` | Opens FreshBooks in the browser to sign in; tokens go to the system store, never to the chat |
| `timesheet_discover` | Businesses, projects and services of the account |
| `timesheet_configure` | Saves the chosen business, project and services (checks them against the account) |
| `timesheet_status` | Checks the install: FreshBooks sign-in, missing ids, standup name and days, pending drafts and next steps |
| `timesheet_draft_window` | Writes a day's note like the daily run does and opens it in the confirmation window |
| `timesheet_digest` | Summary of a day's Claude Code sessions, with the instructions to write the note |
| `timesheet_submit` | Opens the confirmation window with the editable note, the standup's note and both lengths in hours; posts the standup and General only on Publish |
| `timesheet_hours` | Hours per day between two dates (ok / partial / missing / off) |
| `timesheet_entries` | FreshBooks entries for a day |
| `timesheet_pending` | Drafts waiting for confirmation |
| `timesheet_save_draft` | Saves the user's version as a draft, without posting; if it is later posted with changes, it becomes an example for the next notes |
| `timesheet_undo` | Deletes the entries the tool created that day |

Prompt: `daily_note` (optional `date` argument).

## Files

| File | Role |
|---|---|
| `server.py` | MCP server (stdio, JSON-RPC) |
| `digest.py` | Reads `~/.claude/projects/**/*.jsonl` and summarizes a day's activity; hides secrets and ignores the timesheet's own requests |
| `note_format.md` | Rules for the note (single source for the MCP, the skills and the scheduled flow) |
| `notes.py` | Combines the rules, the style examples and the user's recent corrections (`adjustments.jsonl`); builds the prompt for the scheduled flow |
| `login.py` | Browser sign-in: PKCE, a local server on `127.0.0.1` and the code exchange through the relay |
| `freshbooks.py` | FreshBooks API client and CLI (`login`, `auth`, `discover`, `list`, `hours`, `post`, `undo`) |
| `confirm.py` | Confirmation window and notifications: AppleScript (macOS), GTK or else `zenity` (Linux), Windows Forms (Windows) or the terminal |
| `scheduler.py` | Daily run: launchd, systemd user timer or Task Scheduler |
| `launcher.py` | Fixed launcher `run.py` + `app-root.txt`, so the daily task follows plugin updates |
| `timesheet.py` | Daily flow and CLI: generate → draft → confirm → post |
| `ts_config.py` | Config, paths per system, holidays, workdays and file locks |

## Tests

```bash
python3 -m unittest discover -s mcp/tests
```
