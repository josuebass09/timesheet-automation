---
name: draft
description: Drafts a day's FreshBooks timesheet note from that day's Claude Code sessions (tickets worked, PRs and peer reviews, research, ticket refinement, on-call) and opens it in a confirmation window to edit and publish. Use when the user asks to fill, draft or submit their timesheet or FreshBooks hours for a day.
argument-hint: "[YYYY-MM-DD]"
---

# Draft a day's timesheet

Uses the `timesheet` MCP server bundled with this plugin.

This plugin only works in Claude Code. If the `timesheet_draft_window` tool is not available, say so and stop.

1. Tell the user the note is being drafted and a confirmation window will open on their screen.
2. Call `timesheet_draft_window` with the date: the first argument, default today. It drafts the note the same way as the daily run and opens the window, where the user edits it and chooses Publish, Later or Skip. Nothing is posted unless they press Publish.
3. Report the result in one line.

Only when the user asks to see or write the note in the chat instead of a window: call `timesheet_digest`, write the note exactly as its `instructions` say, show it, and call `timesheet_submit` if they want to send it.

If no window can open (for example a Linux machine without GTK for Python or `zenity`), the draft stays pending: suggest `/freshbooks-timesheet:confirm` or the terminal command it gives. If a tool fails, call `timesheet_status` and relay its `next_steps`. If setup is not done, suggest `/freshbooks-timesheet:setup`.
