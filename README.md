# Timesheet for FreshBooks

<img src=".claude-plugin/icon.png" alt="" width="96">

[![tests](https://github.com/josuebass09/timesheet-automation/actions/workflows/tests.yml/badge.svg)](https://github.com/josuebass09/timesheet-automation/actions/workflows/tests.yml)
[![release](https://img.shields.io/github/v/release/josuebass09/timesheet-automation?sort=semver)](https://github.com/josuebass09/timesheet-automation/releases)
[![Claude Code plugin](https://img.shields.io/badge/Claude%20Code-plugin-D97757?logo=claude&logoColor=white)](#install)
[![platforms](https://img.shields.io/badge/platform-macOS%20%7C%20Linux%20%7C%20Windows-555)](#what-to-know-on-your-system)
[![python](https://img.shields.io/badge/python-3.9%2B-3776AB?logo=python&logoColor=white)](INSTALL.md#1-before-you-start)
[![PRs reviewed by two Claude models](https://img.shields.io/badge/PRs-reviewed%20by%202%20Claude%20models-D97757)](docs/ai-review.md)
[![license](https://img.shields.io/github/license/josuebass09/timesheet-automation)](LICENSE)

**Timesheet for FreshBooks** (`freshbooks-timesheet`) is a Claude Code plugin that logs your hours in FreshBooks every workday, without opening the website. Nothing is posted until you confirm it.

It works only in **Claude Code** (the terminal, the IDE extensions or the Code tab of the desktop app), on **macOS, Linux and Windows**. It is not an official FreshBooks product and it is not affiliated with FreshBooks.

**[Install guide](INSTALL.md)** · **[How it works](https://josuebass09.github.io/timesheet-automation/architecture.html)** · **[Privacy and security](SECURITY.md)** · **[Changelog](CHANGELOG.md)** · **[Contributing](CONTRIBUTING.md)**

<img src="docs/flow-light.png" width="100%" alt="How your hours get logged: at 17:30 the plugin reads your Claude Code sessions, Claude writes the note, you review it in a window, and only when you press Publish are the standup and the day's work saved in FreshBooks.">

**What it does.** Monday to Friday at 17:30:

1. It reads your Claude Code sessions for the day, and Claude writes a summary.
2. It opens a window with the summary, which you can edit, and the length of each entry.
3. If you press **Publish**, it creates two entries in FreshBooks:
   - **Standup**: the daily meeting, 30 min. You choose the name, for example "Acme Standup", and the weekdays if it isn't every day.
   - **General**: the summary of the day, 7.5 h, in sections and in the style of your examples:

```
Ticket Work
- PROJ-1423: Implemented webhook retry with backoff, including tests; opened PR.

Reviews
- Conducted code and peer reviews: #805, #809, #812

On-Call
- Analyzed a latency alert in the notifications service; identified the root cause and wrote a summary.

Refinement
- Defined acceptance criteria and estimates for PROJ-1450 and PROJ-1451.

Investigation
- Compared caching strategies to reduce API response times.
```

**Built to be trusted.** Nothing is posted until you press **Publish**, your FreshBooks tokens stay on your computer, and every pull request is tested on macOS, Linux and Windows and reviewed by two Claude models: one reviews the code, the other checks that review ([how it works](docs/ai-review.md)).

## Install

You need Claude Code, Python 3.9 or later, and a FreshBooks account with access to the project where you log your hours. You don't need to create anything in FreshBooks. In Claude Code:

```
/plugin install freshbooks-timesheet --marketplace josuebass09/timesheet-automation
/freshbooks-timesheet:setup
/freshbooks-timesheet:draft
```

1. **Install the plugin.** When it asks for **Python command**, keep `python3`; on Windows, type `py`. Then restart Claude Code.
2. **Set it up.** The setup asks for the name of the standup entry, opens FreshBooks in your browser so you can sign in and press **Allow**, and lets you pick your business, project and services. It also installs the daily run.
3. **Try it.** `draft` writes today's note and opens it in the confirmation window. Press **Later** to test without posting.

**The step-by-step guide is in [INSTALL.md](INSTALL.md)**: what to prepare on macOS, Linux and Windows, what to pick in the setup, how to update the plugin, and common problems.

It does not work in the claude.ai chat or in Cowork, because it needs a local MCP server and the Claude Code sessions saved on your computer.

## Daily use

Monday to Friday at 17:30, a window opens with the day's two entries:
- **Meetings**: the standup entry's note, which can take several lines, and its hours.
- **General**: its hours and the day's note.

The hours start at `STANDUP_MINUTES` and `GENERAL_MINUTES` and take values such as `1` or `1.5` (`1,5` works too); together they can't pass 24. On a day outside `STANDUP_DAYS`, Meetings starts at `0` and General has all the hours. With `0` Meetings hours, only the General entry is created; you can type `0` on any day the meeting didn't happen. A value that isn't valid opens the window again with your changes and what to fix. You can edit everything and choose:
- **Publish**: creates the entries in FreshBooks, with the notes and hours in the window.
- **Later**: keeps the draft, with your changes to the note, and the window opens your version next time. The Meetings note and the hours start again from `config.env`. If you don't answer before `CONFIRM_TIMEOUT`, the draft is also kept. Claude Code reminds you about pending drafts.
- **Skip**: that day is not logged, and you won't be asked again.

If you posted by mistake, undo it with `/freshbooks-timesheet:undo DATE`.

Changing the hours for a day doesn't change `config.env`. If a day has fewer hours than `STANDUP_MINUTES` + `GENERAL_MINUTES`, `/freshbooks-timesheet:hours` shows it as partial. When you rename the Meetings entry for a day, the plugin remembers that name for that day, so it doesn't add a second Meetings entry later. It also remembers the days you posted without one, so it doesn't offer them again.

**Edit the note and the plugin learns.** Besides editing in the window, you can ask Claude with `/freshbooks-timesheet:edit [DATE]`: describe the changes ("add the client call", "make it shorter") or paste your own version, and it is saved as a draft without posting. Each time you post a note with changes, the plugin saves the version it wrote and the one you posted. The latest ones are used as examples for the next notes, so over time they sound more like you.

If a workday was not logged (the computer was off, or you chose Later), it is offered again in the next run, up to `BACKFILL_DAYS` days later. If that run happens before 17:30, for example when you turn on the computer in the morning, it only offers earlier days: today waits for its time.

Commands in Claude Code:

| Command | What it does |
|---|---|
| `/freshbooks-timesheet:draft [DATE]` | Writes the note for that day and opens it in the confirmation window; today by default |
| `/freshbooks-timesheet:hours [FROM] [TO]` | Hours per day and missing days; the current week by default |
| `/freshbooks-timesheet:confirm` | Review and confirm pending drafts |
| `/freshbooks-timesheet:edit [DATE]` | Change the note in your own words or with Claude's help and save it as a draft, without posting |
| `/freshbooks-timesheet:undo DATE` | Deletes the entries the plugin created that day |
| `/freshbooks-timesheet:setup` | First-time setup; you can run it again |
| `/freshbooks-timesheet:login` | Sign in to FreshBooks in the browser, or switch accounts |

Plain language works too: "how many hours have I logged this week?", "draft my timesheet for yesterday".

Nothing is posted without **Publish**: not the daily run, not the commands, not the MCP.

## What to know on your system

**macOS**
- It runs only while you are logged in. If the Mac was asleep at 17:30, it runs when it wakes up. If it was off, that day is offered in the next run.
- In the window, Return adds a line break in the note and presses **Publish** from the other fields. Esc presses **Later**.
- Notifications show up under the name *Script Editor*. If you don't see them, turn them on in System Settings → Notifications.
- The agent saves your session's `PATH` to find `claude`, and `node` if you installed Claude Code with npm. If you change your Node version or move `claude`, run the setup again.
- Edit `config.env` with `nano`, not TextEdit: TextEdit can change the quotes and break the file.

**Linux**
- It runs while your session is open. If the computer was off or suspended at 17:30, it runs when you log in again.
- The window uses GTK through the system Python (`python3-gi`, already installed on Ubuntu, Linux Mint and Fedora desktops).
- Without GTK for Python, it uses `zenity` in two steps: you edit the General note and press **Continue**. Then a form shows the Meetings note (one line there), the Meetings hours and the General hours, and you choose **Publish** or **Save for later**. Both keep your changes to the note; **Later** in the first step keeps the draft as it was. `zenity` can't fill in the form's fields, so an empty field keeps the value in brackets.
- Without either of them, or without a desktop, it can't ask, so it keeps the draft as pending. Confirm it with `/freshbooks-timesheet:confirm`.
- If you change your desktop, or switch between X11 and Wayland, run the setup again.
- Without systemd (containers, or WSL without systemd turned on), the setup suggests a cron line. The window can't open from cron, so confirm with `/freshbooks-timesheet:confirm`.

**Windows**
- It runs only while you are logged in to Windows. If the screen is locked, the window waits until you unlock it, up to `CONFIRM_TIMEOUT`.
- If the computer was off or asleep at 17:30, it runs when it comes back. It also runs on battery.
- Notifications show up as Windows notifications. If you don't see them, check *Do not disturb* in the notification settings.

## Your data

- **Your Claude Code sessions** are read on your computer. Only a short summary of the day goes to Claude, through your own Claude Code, to write the note.
- **FreshBooks** only gets the two entries you confirm, when you press **Publish**.
- **Your FreshBooks tokens** stay on your computer: in the Keychain (macOS), encrypted with DPAPI (Windows) or in a file only you can read (Linux). They never appear in the chat.
- **No analytics or telemetry.**

The details, the FreshBooks permissions it asks for, and how to report a security problem are in [SECURITY.md](SECURITY.md).

## Customize

Everything lives in the config folder, outside the plugin, so updates don't touch it:

| System | Config folder | Log |
|---|---|---|
| macOS | `~/.config/timesheet` | `~/Library/Logs/timesheet.log` |
| Linux | `~/.config/timesheet` | `~/.local/state/timesheet.log` |
| Windows | `%APPDATA%\timesheet` | `%APPDATA%\timesheet\timesheet.log` |

In that folder:
- `style.md`: paste 1 or 2 of your own notes. Claude follows their format and the way you write. From the rules in `mcp/note_format.md` it keeps only the sections, plain text (FreshBooks doesn't show Markdown), the language, and what must never be included.
- `holidays.txt`: your holidays and vacation days, one date per line.
- `adjustments.jsonl`: your corrections to posted notes, which the plugin learns from. Delete it to start over.
- `config.env`: the options in this table.

| Variable | Default | Use |
|---|---|---|
| `STANDUP_NOTE` | `Daily Standup` | Note of the standup entry |
| `STANDUP_MINUTES` / `GENERAL_MINUTES` | `30` / `450` | Length of each entry, in minutes |
| `STANDUP_DAYS` | empty | Weekdays with the standup, for example `Tue,Thu`; empty means every workday. On the other days its minutes go to General |
| `DAY_START` | `09:00` | Start time of the entries |
| `SCHEDULE_TIME` | `17:30` | Time of the daily run; run `/freshbooks-timesheet:setup` again after changing it |
| `TIMESHEET_LANG` | `English` | Language of the note |
| `CLAUDE_MODEL` | `sonnet` | Model that writes the note in the daily run. `sonnet` uses the newest Sonnet in your Claude Code; empty uses your default model |
| `TIMESHEET_JIRA_KEYS` | empty | Ticket prefixes that count, for example `PROJ,OPS` |
| `TIMESHEET_EXCLUDE` | empty | Folders of personal projects to ignore |
| `BACKFILL_DAYS` | `3` | How many days back to check |
| `CONFIRM_TIMEOUT` | `1800` | Seconds the confirmation window waits |
| `TIMESHEET_LEARN` | `true` | Learn from your corrections; `false` turns it off |
| `TIMESHEET_LEARN_EXAMPLES` | `3` | How many recent corrections to use as examples |

To open `config.env`: `nano ~/.config/timesheet/config.env` on macOS and Linux, or `notepad "$env:APPDATA\timesheet\config.env"` on Windows.

## Troubleshooting

- Ask Claude "is the timesheet ready?". It checks the install and tells you what is missing.
- Check the log (see [Customize](#customize)). On macOS, launchd also writes to `~/Library/Logs/timesheet.launchd.log`; on Linux, systemd keeps the output in `journalctl --user -u timesheet-automation.service`.
- Check the state of the daily run:

  | System | Command |
  |---|---|
  | macOS | `launchctl print gui/$(id -u)/com.timesheet-automation` |
  | Linux | `systemctl --user list-timers timesheet-automation.timer` |
  | Windows (PowerShell) | `Get-ScheduledTaskInfo -TaskName timesheet-automation` (`LastTaskResult` 0 = no error) |

Known problems:
- **macOS: the window doesn't open.** In System Settings → Privacy & Security → Automation, make sure the permission for *System Events* is not turned off.
- **Linux: the window doesn't open and the log says the draft was kept as pending.** GTK for Python and `zenity` are both missing, or the daily run doesn't have your desktop session's variables. Run `/freshbooks-timesheet:setup` again from a terminal on your desktop.
- **Install problems** (the commands don't show up, Python is not found, FreshBooks doesn't open): see [INSTALL.md](INSTALL.md#8-common-problems).

## Uninstall

1. Remove the daily run and the local data:

   | System | Commands |
   |---|---|
   | macOS | `launchctl bootout gui/$(id -u)/com.timesheet-automation`<br>`rm ~/Library/LaunchAgents/com.timesheet-automation.plist`<br>`security delete-generic-password -s timesheet-freshbooks`<br>`rm -rf ~/.config/timesheet ~/Library/Logs/timesheet*.log` |
   | Linux | `systemctl --user disable --now timesheet-automation.timer`<br>`rm ~/.config/systemd/user/timesheet-automation.*`<br>`systemctl --user daemon-reload`<br>`rm -rf ~/.config/timesheet ~/.local/state/timesheet.log` |
   | Windows (PowerShell) | `Unregister-ScheduledTask -TaskName timesheet-automation -Confirm:$false`<br>`Remove-Item -Recurse "$env:APPDATA\timesheet"` |

2. In Claude Code: `/plugin uninstall freshbooks-timesheet`.

If you installed without the plugin, in step 2 run `claude mcp remove -s user timesheet` and delete the cloned repo. With the cloned repo you can also remove the daily run with `python3 scripts/setup.py --uninstall`.

## Advanced

### Without the plugin (MCP only)

Instead of installing the plugin and running `/freshbooks-timesheet:setup`:

```bash
git clone https://github.com/josuebass09/timesheet-automation.git
python3 timesheet-automation/scripts/setup.py --with-mcp   # on Windows: py timesheet-automation\scripts\setup.py --with-mcp
```

It creates the config, installs the daily run and registers the MCP in Claude Code. On macOS, clone the repo outside Documents, Desktop and Downloads: the system's privacy protection stops scheduled tasks from reading those folders.

Then sign in with `python3 timesheet-automation/mcp/freshbooks.py login` and ask Claude to set up the timesheet: it shows your businesses, projects and services and saves what you pick.

The MCP also works in Claude Desktop and other MCP clients: see [mcp/README.md](mcp/README.md).

### How sign-in to FreshBooks works

FreshBooks only gives tokens to apps that send a *client secret*, and a plugin installed from a public repo can't keep one. So sign-in goes through a small relay on Cloudflare ([worker/](worker/README.md)). The relay keeps the secret of the plugin's app and stores nothing. It sends your browser to FreshBooks, returns the code to your computer, and adds the secret when the token is exchanged or renewed. The tokens stay only on your computer, and an intercepted code is useless without the PKCE verifier, which never leaves it.

### With your own FreshBooks app

If you'd rather not use the relay:

1. At https://my.freshbooks.com/#/developer, create an app with *Redirect URI* `https://localhost/callback` and the scopes `user:profile:read`, `user:time_entries:read`, `user:time_entries:write`, `user:projects:read`, `user:billable_items:read` and `user:clients:read`.
2. After the setup, run this in a terminal:

   ```bash
   python3 "$(cat ~/.config/timesheet/app-root.txt)/mcp/freshbooks.py" auth                    # macOS and Linux
   py "$(Get-Content $env:APPDATA\timesheet\app-root.txt)\mcp\freshbooks.py" auth          # Windows (PowerShell)
   ```

   Paste the *Client ID* and the *Client Secret*, open the URL it shows and approve access. The browser fails to open `https://localhost/callback`: copy that full URL and paste it in the terminal.

Those tokens are renewed directly with FreshBooks, without going through the relay.

### From the terminal

The setup leaves a fixed launcher, `run.py`, in the config folder. Use it with your Python command, for example `python3 ~/.config/timesheet/run.py confirm` on macOS and Linux, or `py "$env:APPDATA\timesheet\run.py" confirm` on Windows.

| Command | What it does |
|---|---|
| `run.py` | Missing days and today, with confirmation (what the daily task runs) |
| `run.py confirm [DATE]` | Opens the confirmation again for pending drafts |
| `run.py regen DATE` | Throws away the draft or the Skip for that day and writes a new one |
| `run.py draft [DATE]` | Shows the note and the payload, without posting |
| `run.py hours [FROM] [TO]` | Hours per day |
| `run.py undo [DATE]` | Deletes the entries the tool created that day |

### How it works inside

| Part | Role |
|---|---|
| `mcp/` | MCP server, the core: session digest, FreshBooks client, confirmation window and daily schedule. See [mcp/README.md](mcp/README.md) |
| `skills/` | The `/freshbooks-timesheet:*` commands |
| `scripts/setup.py` | Creates the config, the `run.py` launcher and the daily run |
| `worker/` | Sign-in relay on Cloudflare. See [worker/README.md](worker/README.md) |
| `.claude-plugin/` | Plugin manifest, the `python_command` option and the marketplace |

Each plugin version lives in its own folder, so the daily task runs `run.py`, which reads from `app-root.txt` where the installed version is. The MCP server updates that file each time it starts. The daily run builds the digest in Python and asks `claude -p` for the note; if there were no sessions that day, it doesn't call Claude.

| System | Daily run | Confirmation window | Notifications |
|---|---|---|---|
| macOS | launchd agent `com.timesheet-automation` | AppleScript (`osascript`) | Notification Center |
| Linux | systemd user timer `timesheet-automation.timer` | GTK (`python3-gi`), else `zenity`; without both, the draft is kept as pending | `notify-send` |
| Windows | Task Scheduler task `timesheet-automation` | Windows Forms (PowerShell) | Windows notification |

A diagram of the whole flow is at [How it works](https://josuebass09.github.io/timesheet-automation/architecture.html) (source: [docs/architecture.html](docs/architecture.html)). The diagram at the top of this README is made from [docs/flow.html](docs/flow.html).

### Tests

```bash
python3 -m unittest discover -s mcp/tests && python3 -m unittest discover -s tests
node --test worker/test/*.test.js
claude plugin validate .
```

On every push, GitHub Actions runs the tests on macOS, Linux and Windows with Python 3.9 and 3.13 ([`.github/workflows/tests.yml`](.github/workflows/tests.yml)). Integration tests with the real system also run there: Keychain, DPAPI, PowerShell, launchd, Task Scheduler, systemd and the confirmation windows. They create keychains and scheduled tasks, so on your computer they only run if you set `TIMESHEET_NATIVE_TESTS=1`.

### AI review on pull requests

[CodeRabbit](https://coderabbit.ai) reviews every pull request, including pull requests from forks. It's free for public repositories, and its comments are advice: the tests decide whether a pull request can be merged. Its settings are in [`.coderabbit.yaml`](.coderabbit.yaml).

The repository also has a review by two Claude models (Sonnet reviews, Opus checks that review and the test results). It's off by default because it needs Anthropic API credits. The details, and how to turn it on, are in [docs/ai-review.md](docs/ai-review.md).

## Contributing

Bug reports, ideas and pull requests are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md) and the [Code of Conduct](CODE_OF_CONDUCT.md). What changed in each version is in [CHANGELOG.md](CHANGELOG.md).

## License

[MIT](LICENSE)

The icon uses `clock-check` from [Tabler Icons](https://tabler.io/icons) (MIT, © Paweł Kuna; see [.claude-plugin/icon-LICENSE.txt](.claude-plugin/icon-LICENSE.txt)).
