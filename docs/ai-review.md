# AI review on pull requests

## CodeRabbit (on)

[CodeRabbit](https://coderabbit.ai) reviews every pull request that isn't a draft, including pull requests from forks. It's free for public repositories. It posts a summary and inline comments, and it answers questions you ask it in the pull request.

- Its comments are advice. They don't block a merge: the required checks are the tests.
- To review a pull request again, comment `@coderabbitai review`. For a review of every file from scratch, comment `@coderabbitai full review`.
- Its settings are in [`.coderabbit.yaml`](../.coderabbit.yaml). They pass on this repository's rules: standard library only, Python 3.9 or later, macOS, Linux and Windows, nothing posted without confirmation, and plain English in the docs.
- It works through the CodeRabbit GitHub App, installed on this repository by the owner. In your own fork, install the app on your fork to get the same reviews.

## Two-model review (off)

This review by two Claude models is off by default because it needs Anthropic API credits. To turn it on, set the repository variable `TWO_MODEL_REVIEW` to `on` in Settings → Secrets and variables → Actions → Variables. To turn it off, delete the variable or set it to anything else.

While it's off, the `Two-model review` job is skipped. A skipped required check counts as passing, so pull requests don't wait for it.

When it's on, every pull request to this repository gets a code review from two different Claude models. It runs as the last job of the [tests workflow](../.github/workflows/tests.yml), after the regression tests on macOS, Linux and Windows, and its result is the required `Two-model review` check.

### How it works

1. **Claude Sonnet reviews the change.** It does an objective code review of the pull request.
2. **Claude Opus checks that review against the code.** It confirms, corrects or rejects each finding, and adds what the first review missed.
3. **Only verified findings are posted.** They appear as inline comments on the pull request. The review also lists what was rejected and why.
4. **Claude Opus decides.** It also gets the real results of the test jobs of the same run, checks that the change works as described and that tests cover it, and then approves the pull request or requests changes, listing what the author must change.

The same review appears on the Actions run page, in the job summary.

### When it approves

The approval is only posted when the regression tests passed and no verified finding is `critical`, whatever the model says. `FAIL_ON` sets that level; `none` leaves the decision to the model. The `Two-model review` check passes only on an approval.

Some cases fail the check on purpose instead of skipping it, because a skipped required check would count as passing:

- Pull requests it can't review: from a fork, or pushed by anyone but the repository owner.
- A pull request with no changed files, or with a diff over `MAX_PROMPT_CHARS` (600,000 characters).
- A model reply that is incomplete or doesn't have the expected fields.

It reviews only the commit the tests ran on. If the pull request has moved on to a newer commit, that run posts nothing. After each review, earlier approvals and change requests from the workflow are dismissed, so an approval of an older commit never stays on the pull request.

When the checks fail, only the repository owner can merge anyway.

### Guarding the gate

The review runs the script and the workflow from the pull request it judges, so a change to them could make its own check pass. [`.github/CODEOWNERS`](../.github/CODEOWNERS) makes every change under `.github/` need the owner's review: the owner reviews it by hand and merges with the admin bypass.

### No API key in the repository

The job signs in to Anthropic with [Workload Identity Federation](https://platform.claude.com/docs/en/manage-claude/wif-providers/github-actions). GitHub gives each run a short-lived token, and the federation rule in the Claude Console only accepts pull request runs of this repository started by its owner. No API key is stored in the repository or its secrets.

### Set it up in your own fork

- For the review to show as an approval or a change request on GitHub, turn on *Allow GitHub Actions to create and approve pull requests* in Settings → Actions → General. Without it, the decision is posted as a comment and the check still follows it.
- Create a federation rule for your repository in the Claude Console, as described in the link above.

### See a review without posting it

```bash
pip install anthropic==2.12.0
ANTHROPIC_API_KEY=... python3 .github/scripts/ai_review.py --repo josuebass09/timesheet-automation --pr 12 --dry-run
```

The script is [`.github/scripts/ai_review.py`](../.github/scripts/ai_review.py) and its tests are in [`tests/test_ai_review.py`](../tests/test_ai_review.py).
