# Install guide

This guide takes you from zero to your first note in FreshBooks with the **Timesheet for FreshBooks** plugin (`freshbooks-timesheet`). It takes about 10 minutes and works on macOS, Linux and Windows.

When you finish, you will have:
- A daily run, Monday to Friday at 17:30, that writes the day's note from your Claude Code sessions.
- A window where you review and edit the note before posting it. Nothing reaches FreshBooks until you press **Publish**.
- The `/freshbooks-timesheet:*` commands in Claude Code, to draft any day, see your hours or undo a post.

Contents:
1. [Before you start](#1-before-you-start)
2. [Prepare your system](#2-prepare-your-system)
3. [Install the plugin](#3-install-the-plugin)
4. [Set up the plugin](#4-set-up-the-plugin)
5. [Try it](#5-try-it)
6. [Adjust the style of your notes](#6-adjust-the-style-of-your-notes-optional)
7. [Update the plugin](#7-update-the-plugin)
8. [Common problems](#8-common-problems)

## 1. Before you start

You need:

| Requirement | Details |
|---|---|
| Claude Code | Signed in, on the computer where you work: the terminal, an IDE extension or the Code tab of the desktop app. Version 2.1.275 or later is recommended (`claude update`). It does not work in the claude.ai chat or in Cowork. |
| Python | 3.9 or later. The plugin installs no extra packages. |
| FreshBooks | An account with access to the project where you log your hours. You don't need to create anything in FreshBooks. |
| Desktop | The confirmation window needs a desktop session. On Linux, you also need GTK for Python or `zenity`, and systemd. |

Have this FreshBooks information ready; the setup asks you to pick it from a list:
- The **business** and the **project** where you log hours.
- The **service** for the daily meeting, for example *Meetings*.
- The **service** for the day's work, for example *General*.
- The name you want for the standup entry, for example *Acme Standup*.

If you don't know which ones to use, ask the person who manages FreshBooks on your team.

**What data it uses.** The plugin reads the Claude Code sessions saved on your computer. From them it builds a summary (projects, branches, tickets, PRs and your messages, cut short) and sends it to Claude to write the note. That call uses Sonnet and counts toward your Claude plan, a few thousand tokens per day. Sign-in to FreshBooks goes through a relay on Cloudflare that stores nothing, and your FreshBooks tokens stay on your computer.

## 2. Prepare your system

### macOS

In Terminal:

```bash
python3 --version   # 3.9 or later
claude --version
```

If `python3` doesn't exist, install it with `xcode-select --install` (it brings 3.9) or with `brew install python`.

### Linux

Install Python, GTK for Python (the confirmation window), `zenity` (the window when GTK for Python is missing) and `notify-send` (the notifications):

```bash
sudo apt install python3 python3-gi gir1.2-gtk-3.0 zenity libnotify-bin   # Debian, Ubuntu, Linux Mint
sudo dnf install python3 python3-gobject gtk3 zenity libnotify            # Fedora
sudo pacman -S python python-gobject gtk3 zenity libnotify                # Arch
```

Check `python3 --version` and `claude --version`. Ubuntu 20.04 comes with Python 3.8, which is too old.

### Windows

The commands are for **PowerShell**. The Windows version has not been tested on a real computer yet; if something fails, open an [issue](https://github.com/josuebass09/timesheet-automation/issues) with the log.

Install Python 3.9 or later from [python.org](https://www.python.org/downloads/), with *py launcher* checked, or with:

```powershell
winget install Python.Python.3.12
```

Open a new PowerShell window and check `py --version` and `claude --version`. Avoid the Microsoft Store Python: it saves what it writes to `%APPDATA%` in a different folder.

## 3. Install the plugin

In Claude Code:

```
/plugin install freshbooks-timesheet --marketplace josuebass09/timesheet-automation
```

When it asks for **Python command**, keep `python3` on macOS and Linux. On Windows, type `py`: there, `python3` is usually only a shortcut to the Microsoft Store, and the plugin would not start.

If your Claude Code is older than 2.1.275, install in two steps:

```
/plugin marketplace add josuebass09/timesheet-automation
/plugin install freshbooks-timesheet@timesheet-automation
```

Restart Claude Code. When you type `/freshbooks-timesheet:` you should see the plugin's commands.

## 4. Set up the plugin

In Claude Code:

```
/freshbooks-timesheet:setup
```

On Linux, run it from a terminal on your desktop, not over SSH: the daily run saves your desktop session's variables so it can open the window.

The setup has three parts. You can run it again at any time; it skips what is already done.

**Local config.** It asks for the name of the standup entry. Then it creates the config folder and installs the daily run:

| System | Config folder | Daily run |
|---|---|---|
| macOS | `~/.config/timesheet` | launchd agent `com.timesheet-automation` |
| Linux | `~/.config/timesheet` | systemd user timer `timesheet-automation.timer` |
| Windows | `%APPDATA%\timesheet` | Task Scheduler task `timesheet-automation` |

If it shows warnings (lines with ✗ or •), Claude explains how to fix them.

**Sign in to FreshBooks.** FreshBooks opens in your browser. Sign in with your account and press **Allow**. If no tab opens, Claude shows you the link. Never type your password or codes in the chat. The tokens stay only on your computer:

| System | Where the tokens are kept |
|---|---|
| macOS | Keychain, as `timesheet-freshbooks` |
| Linux | `~/.config/timesheet/tokens.json`, with permissions 600. They are not encrypted, so an encrypted disk is a good idea. |
| Windows | `%APPDATA%\timesheet\tokens.dpapi`, encrypted with DPAPI for your user |

**Business, project and services.** Claude shows your FreshBooks businesses, projects and services. Pick the project, the standup service and the service for the day's work. The plugin checks that they exist in your account and saves them.

At the end, Claude confirms that everything is ready. To check again later, ask "is the timesheet ready?".

## 5. Try it

In Claude Code:

```
/freshbooks-timesheet:draft
```

Claude writes today's note and opens it in a system window. To test without posting, press **Later**. The buttons are:
- **Publish**: creates the two entries in FreshBooks, the standup (30 min) and the day's work (7.5 h). You can change the standup's note and both lengths in the window, in hours such as 1 or 1.5.
- **Later**: saves the draft, with your changes, without posting. Pick it up again with `/freshbooks-timesheet:confirm`.
- **Skip**: that day is not logged.

For another day, add the date: `/freshbooks-timesheet:draft 2026-12-04`. If that day has no Claude Code sessions on this computer, no window opens.

To also test the daily run right now:

| System | Command |
|---|---|
| macOS | `launchctl kickstart -k gui/$(id -u)/com.timesheet-automation` |
| Linux | `systemctl --user start --no-block timesheet-automation.service` |
| Windows (PowerShell) | `Start-ScheduledTask -TaskName timesheet-automation` |

The first time on macOS, the system may ask to let `osascript` control *System Events*: allow it, or the window won't open.

If you posted by mistake, `/freshbooks-timesheet:undo DATE` deletes the entries the plugin created that day.

## 6. Adjust the style of your notes (optional)

In the config folder:
- **`style.md`**: paste one or two of your own notes. Claude copies their format, their sections and the way you write, never their content.
- **`holidays.txt`**: your holidays and vacation days, one date per line (`2026-12-25`). Those days are not logged.
- **`config.env`**: times, lengths, the language of the note and other options. The full list is in the [README](README.md#customize).

Open them with `nano` on macOS and Linux (for example `nano ~/.config/timesheet/style.md`), or with `notepad` on Windows. On macOS, avoid TextEdit: it can change the quotes and break the file.

Also, each time you post a note with changes, the plugin saves your version and uses it as an example for the next ones.

## 7. Update the plugin

In Claude Code:

1. Get the latest list from the marketplace:

   ```
   /plugin marketplace update timesheet-automation
   ```

2. Open `/plugin`, find **freshbooks-timesheet** among the installed plugins and update it.
3. Restart Claude Code.

Your config, your drafts and your FreshBooks sign-in are not touched: they live in the config folder, outside the plugin. The daily run picks up the new version on its own.

## 8. Common problems

**The `/freshbooks-timesheet:*` commands don't show up.** Restart Claude Code. If they still don't show up, install in two steps (see [step 3](#3-install-the-plugin)).

**The plugin doesn't start, its tools are missing, or it says it can't find Python.** The **Python command** option doesn't match your system. Change it in `/config` (Timesheet for FreshBooks → Python command): `python3` on macOS and Linux, `py` or `python` on Windows. Then restart Claude Code.

**The browser doesn't open for sign-in.** Open the link Claude shows. To switch FreshBooks accounts, use `/freshbooks-timesheet:login`.

**FreshBooks shows an error when you press Allow, or your business or project is missing.** Make sure you signed in with the account that has access to the project. It has been tested with business owner accounts; team member accounts and accounts from other businesses have not been confirmed yet. If it fails with one of them, open an [issue](https://github.com/josuebass09/timesheet-automation/issues) with the error message.

**The window doesn't open.**
- macOS: in System Settings → Privacy & Security → Automation, make sure the permission for *System Events* is turned on.
- Linux: GTK for Python and `zenity` are both missing, or you ran the setup over SSH. Run `/freshbooks-timesheet:setup` again from a terminal on your desktop. Meanwhile, confirm drafts with `/freshbooks-timesheet:confirm`.
- Windows: if the screen is locked, the window waits until you unlock it.

**"No work found" for a day.** There were no Claude Code sessions that day on this computer. The plugin only sees work done in Claude Code on the same machine.

**The note comes out in a different format.** Paste one or two of your own notes into `style.md` (see [step 6](#6-adjust-the-style-of-your-notes-optional)). If your Claude Code is old, update it with `claude update`: the plugin uses the newest Sonnet your version has.

More help, such as logs, the state of the daily run and how to uninstall, is in the [README](README.md#troubleshooting).
