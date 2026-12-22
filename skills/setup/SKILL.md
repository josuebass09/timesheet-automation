---
name: setup
description: One-time setup of the timesheet plugin - local config, FreshBooks sign-in in the browser, project and services, and the daily schedule (macOS, Linux, Windows).
disable-model-invocation: true
---

# Timesheet setup

This plugin only works in Claude Code. If the `timesheet_status` tool is not available, tell the user to run this command in Claude Code (on macOS, Linux or Windows).

Walk the user through these steps in order. Skip any step `timesheet_status` already reports as done.

1. **Check the state.** Call `timesheet_status`. If the call fails because Python is not found, the `python_command` plugin option is wrong: on Windows it is usually `py` or `python`. Ask the user to change it in `/config` (Timesheet for FreshBooks → Python command), restart Claude Code and run this command again.

2. **Local config and schedule.** Ask what the daily standup entry should be called (default "Daily Standup") and on which weekdays the team has it (default every workday). Then run:

   ```bash
   "${user_config.python_command}" "${CLAUDE_PLUGIN_ROOT}/scripts/setup.py" --standup "<name>"
   ```

   If the standup is only on some weekdays, add them, for example `--standup-days "Tue,Thu"`. The other days get one General entry with all the hours.

   It creates the config folder (`~/.config/timesheet` on macOS and Linux, `%APPDATA%\timesheet` on Windows) with config.env, style.md and holidays.txt, writes the launcher `run.py`, and installs the daily schedule: launchd on macOS, a systemd user timer on Linux, Task Scheduler on Windows. Running it again is safe. Report any line that starts with ✗, and any • warning about `zenity`, `notify-send` or the graphical session (Linux): explain how to fix it and offer to run the command again afterwards.

3. **Sign in to FreshBooks.** Tell the user a FreshBooks tab is about to open in their browser, where they sign in and press **Allow**. Call `timesheet_login`. If it returns "waiting", show the link in case no tab opened, wait until they say they finished and call it again. Never ask for passwords, codes or tokens in the chat.

   Only if `timesheet_login` says browser sign-in is not available: the user needs their own app from https://my.freshbooks.com/#/developer with redirect URI `https://localhost/callback`. Ask them to run this in a terminal, because it asks for the client secret, and wait until they say it finished:

   ```bash
   "${user_config.python_command}" "${CLAUDE_PLUGIN_ROOT}/mcp/freshbooks.py" auth
   ```

   On Windows, show the PowerShell form: the same command with `& ` in front, because PowerShell needs it to run a quoted path.

4. **Business, project and services.** Call `timesheet_discover`. Show the businesses, and for the chosen one its projects and services. Ask which project to log time to, which service the standup uses and which the General entry uses. Call `timesheet_configure` with those ids; it checks them against the account and saves them.

5. **Verify.** Call `timesheet_status` again; it should report `"ready": true` and `"schedule_installed": true`.

6. **Personalize (optional).** Mention that `style.md` in the same folder holds example notes the drafts imitate, and `holidays.txt` holds days off.

7. **Try it.** Offer `/freshbooks-timesheet:draft` to draft today's note in the confirmation window; pressing Later tests it without publishing.
