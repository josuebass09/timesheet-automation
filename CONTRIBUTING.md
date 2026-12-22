# Contributing

Thanks for wanting to help. Bug reports, ideas and pull requests are all welcome.

- **Found a bug?** [Open a bug report](https://github.com/josuebass09/timesheet-automation/issues/new?template=bug_report.yml). Check [Common problems](INSTALL.md#8-common-problems) first.
- **Have an idea?** [Suggest a feature](https://github.com/josuebass09/timesheet-automation/issues/new?template=feature_request.yml).
- **Found a security problem?** Don't open an issue. See [SECURITY.md](SECURITY.md).

By taking part you agree to follow the [Code of Conduct](CODE_OF_CONDUCT.md).

## Set up

You need Python 3.9 or later, Node.js 20 or later (only for the sign-in relay's tests) and Claude Code.

```bash
git clone https://github.com/josuebass09/timesheet-automation.git
cd timesheet-automation
```

There is nothing to install: the MCP server uses only the Python standard library.

To try your changes in Claude Code without installing the plugin from GitHub, start it with the plugin folder:

```bash
claude --plugin-dir .
```

Use **Later** in the confirmation window while you test, so nothing is posted to FreshBooks.

## Run the tests

```bash
python3 -m unittest discover -s mcp/tests && python3 -m unittest discover -s tests
node --test worker/test/*.test.js
claude plugin validate .
```

Tests that touch the real system (Keychain, DPAPI, launchd, Task Scheduler, systemd, the confirmation windows) create keychains and scheduled tasks, so they only run with `TIMESHEET_NATIVE_TESTS=1`. GitHub Actions runs them on macOS, Linux and Windows on every push.

## Guidelines

- **It must keep working on macOS, Linux and Windows.** If you change something that depends on the system (paths, the schedule, the window, tokens), check the three code paths and add a test.
- **Standard library only** in `mcp/` and `scripts/`. The plugin runs with whatever Python the user has, so it can't install packages.
- **Nothing is posted without the user's confirmation.** Every path that writes to FreshBooks goes through the confirmation window or an explicit confirm command.
- **Plain English in the docs.** The README, INSTALL.md and the other docs are written for anyone who uses FreshBooks, not only developers. Short sentences, no jargon.
- **No real data.** Don't commit real client names, ticket keys, repository names, tokens or notes from your own timesheet. Use made-up examples like `PROJ-1423`.
- **User-facing changes** add a line to [CHANGELOG.md](CHANGELOG.md) under *Unreleased*. The maintainer bumps the version in `.claude-plugin/plugin.json` when releasing.

## Pull requests

1. Create a branch from `main` and keep the pull request to one change.
2. Write commit messages in the imperative and say why, for example *Fetch time entries without the identity_id filter*.
3. Make sure the tests pass, and fill in the pull request template.

Every pull request runs the tests on macOS, Linux and Windows, and gets a review from CodeRabbit, also when it comes from a fork ([docs/ai-review.md](docs/ai-review.md)). Its comments are advice; answer them or fix them, and comment `@coderabbitai review` to get a new review. The maintainer also reviews every pull request by hand.
