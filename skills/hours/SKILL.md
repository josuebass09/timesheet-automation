---
name: hours
description: Shows the hours logged in FreshBooks per day and which workdays are missing or partial. Use when the user asks how many hours they have logged, which days are missing, or for a weekly hours summary.
argument-hint: "[FROM] [TO]"
---

# Hours per day

This plugin only works in Claude Code. If the `timesheet_hours` tool is not available, say so and stop.

1. Call `timesheet_hours`. Pass `from` and `to` (YYYY-MM-DD) when the user gives them; by default it covers the current week up to today.
2. Show a compact table: date, weekday, hours, status. Then the total.
3. For days with status `missing` or `partial`, offer `/freshbooks-timesheet:draft <date> post` to fill them.

If the tool fails, call `timesheet_status` and relay its `next_steps`.
