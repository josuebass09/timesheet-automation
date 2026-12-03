---
name: timesheet
description: Drafts the daily FreshBooks timesheet note from the day's Claude Code sessions (tickets worked, PRs and peer reviews, research, ticket refinement, on-call) and sends it for confirmation. Use when the user runs /timesheet or asks to fill, draft or submit their timesheet / FreshBooks hours.
argument-hint: "[YYYY-MM-DD] [post]"
---

# Timesheet

Uses the `timesheet` MCP server.

1. Call `timesheet_digest` with the date (first argument, default today).
2. Write the note exactly as the returned `instructions` say: one line per category, in the digest's `note_language`.
3. Show the note to the user.
4. With the `post` argument, or when the user asks to submit, call `timesheet_submit` with the date and note. It opens a confirmation dialog; nothing is posted unless the user presses Publish. Report the result.

If a tool fails, call `timesheet_status` and relay its `next_steps`.
