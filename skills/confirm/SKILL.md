---
name: confirm
description: Reviews timesheet drafts that the scheduled run left pending and sends each one to the confirmation dialog. Use when the user wants to confirm, publish or review pending timesheet drafts.
---

# Confirm pending drafts

This plugin only works in Claude Code. If the `timesheet_pending` tool is not available, say so and stop.

1. Call `timesheet_pending`. If there are none, say so and stop.
2. For each date, oldest first: show the date and note, then call `timesheet_submit` with that date and note. It opens the confirmation dialog, where the user can edit, publish, leave it for later or skip the day.
3. Summarize what happened to each date.

If no dialog can open (for example a Linux machine without GTK for Python or `zenity`), `timesheet_submit` leaves the draft pending. In that case tell the user to run this in a terminal, where it asks in text mode:

```bash
"${user_config.python_command}" "${CLAUDE_PLUGIN_ROOT}/mcp/timesheet.py" confirm
```

On Windows, show it with `& ` in front for PowerShell.
