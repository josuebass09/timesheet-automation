---
name: undo
description: Deletes the FreshBooks entries this plugin created for a given day.
argument-hint: "YYYY-MM-DD"
disable-model-invocation: true
---

# Undo a day

This plugin only works in Claude Code. If the `timesheet_undo` tool is not available, say so and stop.

1. Make sure you have a date. Ask for it if the argument is missing.
2. Call `timesheet_entries` for that date and show the entries.
3. Ask the user to confirm: this deletes the standup and General entries this plugin created that day (manual entries are not touched).
4. Only after an explicit yes, call `timesheet_undo` with the date and report the result.
