# Changelog

All notable changes to Timesheet for FreshBooks are listed here. The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html). The version is the one in [`.claude-plugin/plugin.json`](.claude-plugin/plugin.json).

## [Unreleased]

### Fixed

- Windows: the setup stopped with `UnicodeEncodeError` when Claude ran it, before it created the launcher and the daily run. The setup and the commands now always print in UTF-8.
- Windows: the daily run no longer opens an empty console window while Claude writes the note.
- Windows: when another process is renewing the FreshBooks sign-in, the plugin waits for it, as on macOS and Linux, instead of failing after about 10 seconds.
- A system error in the daily run, such as a file that can't be opened, now reaches the log and the notification.

### Changed

- Windows: the setup explains what to do when the plugin doesn't start because the Python command is `python3`, gives the command for PowerShell, and warns about the Microsoft Store Python.

## [1.5.1] - 2026-12-17

### Fixed

- When a prompt starts with a wrapper tag, the day's digest now drops it also when the tag is in upper case or its end tag has spaces or attributes (`</tag >`). Before, such a wrapper could end up in the note. This closes the CodeQL alert `py/bad-tag-filter`.

## [1.5.0] - 2026-12-07

### Added

- The confirmation window shows both entries of the day in one place. The Meetings note and the General note can both be edited and take several lines, and each one has its length in hours on the right. Hours take values such as `1` or `1.5` (`1,5` works too). If a value isn't valid, the window opens again with your changes and says what to fix.
- Linux: the window is a GTK 3 window, opened through the system Python (`python3-gi`). Without GTK, or if the GTK window fails, it falls back to zenity in two steps (the note, then a form).

### Changed

- When you change the Meetings note for a day, the plugin remembers it for that day, so later runs recognize the entry and never add a second one. Undo forgets it.
- Setup warns only when neither GTK for Python nor zenity can open the window.

## [1.4.1] - 2026-12-05

### Fixed

- Reading the day's entries failed with HTTP 422, because FreshBooks accepts the `identity_id` filter only together with `team=true`. The plugin no longer sends the filter: without it, FreshBooks already returns only your own entries.

### Added

- [INSTALL.md](INSTALL.md), a step-by-step guide from zero to a first note on macOS, Linux and Windows.
- A flow diagram at the top of the README.
- Every pull request is reviewed by two Claude models after the tests pass. See [docs/ai-review.md](docs/ai-review.md).

### Changed

- All documentation is now in plain English.

## [1.4.0] - 2026-12-05

### Added

- `/freshbooks-timesheet:draft [YYYY-MM-DD]` drafts that day's note the same way as the daily run and opens the confirmation window, where you can edit, publish, leave it for later or skip it. Days already logged, days without work, weekends and holidays are reported without opening a window.

## [1.3.1] - 2026-12-05

### Changed

- The daily note is written with Sonnet (the `sonnet` alias, so each install uses the newest Sonnet its Claude Code knows). In a test with the real prompt, Sonnet was the cheapest model that matched the style example every time. Set `CLAUDE_MODEL` to an empty value to use your default model.
- The call that writes the note runs without tools, MCP servers, hooks or a saved session, with a short system prompt: about 4k input tokens instead of about 40k. Older Claude Code versions that reject a flag get the plain call.

## [1.3.0] - 2026-12-05

### Changed

- The default General note is written in sections (Ticket Work, Reviews, On-Call, Refinement, Investigation, Others), each with bullet items. Reviews lists the numbers of the reviewed pull requests.
- Your examples in `style.md` set the layout and the wording. The built-in rules only cover what to include, the order, and hard rules: plain text, no secrets or customer data, never invent work.

### Fixed

- Bullets and the blank lines between sections are kept in the published note.

## [1.2.0] - 2026-12-05

### Added

- Sign in to FreshBooks from the browser. Setup opens FreshBooks, you press **Allow**, and then you pick your business, project and services. You no longer need to create a FreshBooks app. Sign-in goes through a small relay on Cloudflare that stores nothing; see [SECURITY.md](SECURITY.md#how-the-plugin-handles-your-data).
- `/freshbooks-timesheet:login` to sign in again.
- Signing in with your own FreshBooks app (`freshbooks.py auth`) still works and skips the relay.

## [1.1.0] - 2026-12-03

### Added

- `/freshbooks-timesheet:edit` saves your version of a day's note as the draft, without publishing it.
- The plugin learns from your edits. When you publish a note with changes, the drafted and the published versions are saved, and the latest pairs guide the next notes. `TIMESHEET_LEARN=false` turns it off.
- Tests run in GitHub Actions on macOS, Linux and Windows with Python 3.9 and 3.13, including tests against the real Keychain, DPAPI, launchd, Task Scheduler and confirmation windows.

### Changed

- Pressing **Later** keeps your edits in the pending draft.

## [1.0.0] - 2026-12-03

First release as a Claude Code plugin.

### Added

- Install from this repository: `/plugin install freshbooks-timesheet --marketplace josuebass09/timesheet-automation`, then `/freshbooks-timesheet:setup`.
- Commands `draft`, `hours`, `confirm`, `undo` and `setup`.
- A daily run, Monday to Friday at 17:30, on macOS (launchd), Linux (systemd user timer) and Windows (Task Scheduler).
- A confirmation window on each system (AppleScript, zenity, Windows Forms) with **Publish**, **Later** and **Skip**. Nothing is posted until you confirm.
- FreshBooks tokens kept in the macOS Keychain, in a DPAPI-encrypted file on Windows, or in a file only you can read on Linux.
- Your files (settings, style examples, holidays) live outside the plugin, so updates never touch them.

[Unreleased]: https://github.com/josuebass09/timesheet-automation/compare/v1.5.1...HEAD
[1.5.1]: https://github.com/josuebass09/timesheet-automation/compare/v1.5.0...v1.5.1
[1.5.0]: https://github.com/josuebass09/timesheet-automation/compare/v1.4.1...v1.5.0
[1.4.1]: https://github.com/josuebass09/timesheet-automation/compare/v1.4.0...v1.4.1
[1.4.0]: https://github.com/josuebass09/timesheet-automation/compare/v1.3.1...v1.4.0
[1.3.1]: https://github.com/josuebass09/timesheet-automation/compare/v1.3.0...v1.3.1
[1.3.0]: https://github.com/josuebass09/timesheet-automation/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/josuebass09/timesheet-automation/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/josuebass09/timesheet-automation/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/josuebass09/timesheet-automation/releases/tag/v1.0.0
