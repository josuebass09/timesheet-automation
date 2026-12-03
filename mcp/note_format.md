# Timesheet note format

Turn the activity digest into the note for the FreshBooks "General" entry.

## Categories

Sort the day's **work** into these categories, in this order, and leave out empty ones:

| Line label | What goes there |
|---|---|
| `Tickets:` | Implementation and bug fixes: ticket key + what was done (tests, PR opened) |
| `PR reviews:` | PRs reviewed or peer reviewed: `#N (focus)` |
| `On-call:` | Alerts, incidents, production debugging, described generically |
| `Refinement:` | Ticket refinement, acceptance criteria, estimates, planning |
| `Research:` | Investigations, spikes, comparing approaches, reading docs |
| `Other:` | Work that fits nowhere else (deploys, docs, meetings) |

## Rules

- Write in the digest's `note_language`.
- One line per category: `Label: item; item`. Items are short fragments, not sentences, with no final period.
- Each line stays under about 120 characters; merge or trim minor items.
- Ticket keys as `PROJ-123`, PRs as `#123`, details in parentheses: `#805 (error handling)`.
- Weight topics by `active_minutes`; drop trivial items.
- Only work sessions. Ignore personal projects, personal tool setup, games, banking and similar.
- **Never include** secrets, tokens, credentials, internal URLs, hostnames, customer names or data, or incident details beyond a generic description.
- Never invent work that is not in the digest.
- If there is no work activity, the day is skipped (no note).
