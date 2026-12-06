---
name: edit
description: Edits a timesheet note before it is published, with the user's own text or the changes they describe, and saves it as the day's draft. Use when the user wants to change, fix, adjust or rewrite a pending or new timesheet note.
argument-hint: "[YYYY-MM-DD]"
---

# Edit a draft

This plugin only works in Claude Code. If the `timesheet_save_draft` tool is not available, say so and stop.

This command never publishes. Publishing always happens in the confirmation dialog.

1. **Pick the date.** Use the argument if there is one. Otherwise call `timesheet_pending`: with one draft, use it; with several, ask which one; with none, use today.
2. **Get the current note.**
   - If `timesheet_pending` has a draft for that date, show it.
   - If not, write one: call `timesheet_digest` for that date and write the note exactly as its instructions say. Keep this first version unchanged; it is the `original` for step 5. If the digest has no activity, tell the user and stop.
3. **Ask what to change.** The user can describe changes ("add the call with the client", "shorter", "drop the research line") or paste their own version.
4. **Apply only what they asked.** Keep the rules from the instructions: the format of the style examples, no secrets or customer names, nothing that is not in their work. When they paste their own version, use it as is. Show the result and ask if it is right; repeat steps 3 and 4 until they agree.
5. **Save.** Call `timesheet_save_draft` with the date and the final note. If you wrote the note in step 2, also pass that first version as `original`.
6. **Tell the user:**
   - The draft is saved with their changes and is not published yet.
   - To publish it now, run `/freshbooks-timesheet:confirm`. Otherwise the dialog shows it at the next scheduled run.
   - When they publish an edited note, the plugin keeps the change as an example, so future notes come out closer to how they write.
