# Security

## Supported versions

Only the latest release gets fixes. To update, see [INSTALL.md](INSTALL.md#7-update-the-plugin).

| Version | Supported |
|---|---|
| 1.5.x | Yes |
| Older | No |

## Report a vulnerability

Please don't open a public issue for a security problem. Report it privately through GitHub: **[Report a vulnerability](https://github.com/josuebass09/timesheet-automation/security/advisories/new)**.

Include what you found, how to reproduce it, the plugin version (in `/plugin`) and your system. This is a one-person project, so replies are best effort, but security reports come before anything else. Once a fix is released, the advisory is published with credit to you, unless you'd rather stay anonymous.

These are in scope: the plugin and its MCP server (`mcp/`, `skills/`, `scripts/`), the sign-in relay (`worker/`), and the GitHub Actions workflows (`.github/`).

## How the plugin handles your data

| What | Where it goes |
|---|---|
| **Your Claude Code sessions** | Read on your computer, from `~/.claude/projects`. The plugin builds a short summary of the day (sessions, prompts, tickets, pull requests, tools used) and sends it to Claude through your own Claude Code (`claude -p`), the same way as any other Claude Code request, to write the note. It doesn't go anywhere else. |
| **Your time entries** | Sent to the FreshBooks API over HTTPS, and only after you press **Publish**: the standup entry and the General entry of that day. |
| **FreshBooks tokens** | Kept on your computer: in the Keychain on macOS, in a file encrypted with DPAPI on Windows, and in a file only you can read (permissions `600`) on Linux. They never appear in the chat: the MCP tools don't return them. |
| **The sign-in relay** | FreshBooks only gives tokens to apps that send a *client secret*, and a plugin installed from a public repository can't keep one. A small Cloudflare Worker ([worker/](worker/README.md)) keeps that secret and adds it when a token is created or renewed. It stores nothing and doesn't log the content of requests. Tokens pass through it on their way to your computer. A code someone intercepts is useless without the PKCE verifier, which never leaves your computer. To avoid the relay, [sign in with your own FreshBooks app](README.md#with-your-own-freshbooks-app). |
| **Your settings and history** | In `~/.config/timesheet` (`%APPDATA%\timesheet` on Windows): settings, style examples, holidays, pending drafts, and the pairs of drafted and published notes the plugin learns from. The log is in `~/Library/Logs` on macOS, `~/.local/state` on Linux and the same folder on Windows. None of it is sent anywhere. |

The plugin has no analytics or telemetry. Besides Claude, through your own Claude Code, it only talks to FreshBooks and to the sign-in relay.

The note instructions tell Claude never to include secrets, tokens, credentials, internal URLs, host names or customer data, and never to invent work. You still see and can edit every note before it's posted.

## The FreshBooks permissions it asks for

`user:profile:read`, `user:time_entries:read`, `user:time_entries:write`, `user:projects:read`, `user:billable_items:read`, `user:clients:read`. It can read and write your time entries, and read your projects, services and clients so you can pick them in the setup. It has no access to invoices, payments or expenses.

## The repository itself

Pull requests are reviewed by the CodeRabbit GitHub App, which gets no secrets from the repository. The optional two-model review signs in to Anthropic with Workload Identity Federation, so no API key is stored in the repository or its secrets. Every change under `.github/` needs the owner's review ([CODEOWNERS](.github/CODEOWNERS)). See [docs/ai-review.md](docs/ai-review.md).
