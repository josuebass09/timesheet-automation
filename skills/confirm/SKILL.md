---
name: confirm
description: Reviews timesheet drafts that the scheduled run left pending and sends each one to the confirmation dialog. Use when the user wants to confirm, publish or review pending timesheet drafts.
---

# Confirm pending drafts

1. Call `timesheet_pending`. If there are none, say so and stop.
2. For each date, oldest first: show the date and note, then call `timesheet_submit` with that date and note. It opens the confirmation dialog, where the user can edit, publish, leave it for later or skip the day.
3. Summarize what happened to each date.

On Linux there is no dialog: if `timesheet_submit` answers that the draft was left pending, tell the user to run this in a terminal:

```bash
"${CLAUDE_PLUGIN_ROOT}/run.sh" confirm
```
