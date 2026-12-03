---
name: setup
description: One-time setup of the timesheet plugin - local config, FreshBooks authorization, entry ids and the daily schedule.
disable-model-invocation: true
---

# Timesheet setup

Walk the user through these steps in order. Skip any step `timesheet_status` already reports as done.

1. **Check the state.** Call `timesheet_status`.

2. **Local config and schedule.** Ask what the daily standup entry should be called (default "Daily Standup"). Then run:

   ```bash
   STANDUP_NOTE="<name>" bash "${CLAUDE_PLUGIN_ROOT}/scripts/setup.sh"
   ```

   It creates `~/.config/timesheet/` (config.env, style.md, holidays.txt), links `~/.config/timesheet/app` to this plugin, and on macOS installs the launchd job (Monday–Friday 17:30). Running it again is safe.

3. **FreshBooks authorization (interactive).** The user needs an app from https://my.freshbooks.com/#/developer with redirect URI `https://localhost/callback`. Ask them to run this in a terminal, because it asks for the client secret:

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/mcp/freshbooks.py" auth
   ```

   Wait until they say it finished.

4. **Entry ids.** Run:

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/mcp/freshbooks.py" discover
   ```

   Show the businesses, projects and services it lists, and ask which ones to use for the business, the project, the standup service and the General service. Write `FB_BUSINESS_ID`, `FB_IDENTITY_ID`, `FB_PROJECT_ID`, `FB_SERVICE_MEETING_ID` and `FB_SERVICE_GENERAL_ID` into `~/.config/timesheet/config.env`. Change only those lines.

5. **Verify.** Call `timesheet_status` again; it should report `"ready": true`.

6. **Personalize (optional).** Mention that `~/.config/timesheet/style.md` holds example notes the drafts imitate, and `~/.config/timesheet/holidays.txt` holds days off.

7. **Try it.** Offer `/freshbooks-timesheet:draft` to preview today's note.
