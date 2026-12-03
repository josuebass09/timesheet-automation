---
name: timesheet
description: Writes the daily FreshBooks "General" timesheet note from the day's Claude Code sessions (tickets worked, PRs and peer reviews, research, ticket refinement, on-call investigations), one line per category. Use when the user runs /timesheet, asks to fill or draft their timesheet / FreshBooks hours, or when the timesheet flow calls it headless.
argument-hint: "[YYYY-MM-DD] [post]"
allowed-tools: Bash(python3:*), Read
---

# Timesheet

Turn one day of Claude Code activity into the note for the FreshBooks "General" entry.

## Arguments
- First argument: date `YYYY-MM-DD`. Default: today (local).
- `post`: after writing the note, submit it for the user's confirmation (interactive use only).

## Steps

1. Build the digest (never read raw transcripts yourself):
   ```bash
   python3 ~/.claude/skills/timesheet/scripts/digest.py --date <DATE>
   ```
2. Read `~/.claude/skills/timesheet/style.md` for wording examples.
3. Sort the day's **work** into these categories, in this order, and leave out empty ones:

   | Line label | What goes there |
   |---|---|
   | `Tickets:` | Implementation and bug fixes: ticket key + what was done (tests, PR opened) |
   | `PR reviews:` | PRs reviewed or peer reviewed: `#N (focus)` |
   | `On-call:` | Alerts, incidents, production debugging, described generically |
   | `Refinement:` | Ticket refinement, acceptance criteria, estimates, planning |
   | `Research:` | Investigations, spikes, comparing approaches, reading docs |
   | `Other:` | Work that fits nowhere else (deploys, docs, meetings) |

4. Write the note in `note_language` from the digest (English by default):
   - One line per category: `Label: item; item`. Items are short fragments, not sentences, with no final period.
   - Each line stays under about 120 characters; merge or trim minor items.
   - Ticket keys as `PROJ-123`, PRs as `#123`, details in parentheses: `#805 (error handling)`.
   - Weight by `active_minutes`; drop trivial items.
   - Only work sessions. Ignore personal projects, personal tool setup, games, banking and similar.
   - **Never include** secrets, tokens, credentials, internal URLs, hostnames, customer names or data, or incident details beyond a generic description.
   - Never invent work that is not in the digest.
5. If the digest has no work activity, return `skip: true` with a short reason.

## Output

Return **only** this JSON object, with no code fence and no other text. Separate lines with `\n`:

{"note": "Tickets: ...\nPR reviews: ...", "skip": false, "reason": ""}

With the `post` argument and `skip: false`, show the note to the user, then run:
```bash
python3 ~/.claude/skills/timesheet/scripts/timesheet.py submit <DATE> --note "<note>"
```
This opens the confirmation dialog; nothing is posted unless the user presses Publish. Report what it printed (`publish`, `later` or `skip`).
