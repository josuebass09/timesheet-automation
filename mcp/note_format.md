# Timesheet note format

Turn the activity digest into the note for the FreshBooks "General" entry.

## What to cover

Sort the day's **work** into these sections, in this order, and leave out empty ones:

| Section | What goes there |
|---|---|
| Ticket Work | What was built or fixed: ticket key + what was done (tests, PR opened) |
| Reviews | Code and peer reviews, with the reviewed PR numbers: `#123, #124` |
| On-Call | Alerts, incidents, production debugging, described generically |
| Refinement | Ticket refinement, acceptance criteria, estimates, planning |
| Investigation | Research, spikes, comparing approaches, reading docs |
| Others | Work that fits nowhere else (deploys, docs, meetings) |

## How to write it

- Follow the style examples below: their layout, section names, bullets, person, wording, ticket and PR notation, and length. Where the examples and this section differ, the examples win.
- Reuse the examples' sentence for each section when it fits, and keep each item about as long as theirs. Leave out details the examples don't have, such as file names, PR titles or who asked.
- Write PR numbers as `#123`, without the repository name, unless the examples show otherwise.
- Keep each line under about 150 characters; merge or trim minor items.
- Weight topics by `active_minutes`; drop trivial items.

## Always

- Plain text only. FreshBooks shows the note exactly as typed, so no Markdown: no `**`, backticks or `#` headings.
- Write in the digest's `note_language`, even when the examples use another language.
- Only work sessions. Ignore personal projects, personal tool setup, games, banking and similar.
- **Never include** secrets, tokens, credentials, internal URLs, hostnames, customer names or data, or incident details beyond a generic description.
- Never invent work that is not in the digest. Take only the format from the examples, never their content.
- If there is no work activity, the day is skipped (no note).
