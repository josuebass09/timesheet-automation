"""Checks for the two-model pull request review (.github/scripts/ai_review.py), with fake GitHub and Claude."""
import contextlib
import importlib.util
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from unittest import mock
from pathlib import Path
from types import SimpleNamespace as NS

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("ai_review", ROOT / ".github" / "scripts" / "ai_review.py")
ai = importlib.util.module_from_spec(_spec)
sys.modules["ai_review"] = ai
_spec.loader.exec_module(ai)

REVIEWER, PEER = "claude-sonnet-5-5", "claude-opus-5-5"
PATCH = "\n".join([
    "@@ -1,4 +1,5 @@",
    " def total(items):",
    "-    return sum(items)",
    "+    if not items:",
    "+        return 0",
    "+    return sum(i.price for i in items)",
    " ",
    "@@ -10,3 +11,3 @@ def other():",
    "     a = 1",
    "-    b = 2",
    "+    b = 3",
    "     return a + b",
])
APP = "\n".join([
    "def total(items):", "    if not items:", "        return 0", "    return sum(i.price for i in items)", "",
    "", "def other():", "    # helper", "", "", "    a = 1", "    b = 3", "    return a + b",
]) + "\n"
FILES = [
    {"filename": "app.py", "status": "modified", "patch": PATCH},
    {"filename": "logo.png", "status": "added"},
    {"filename": "old.py", "status": "removed", "patch": "@@ -1 +0,0 @@\n-x = 1"},
]


def finding(line, severity="minor", start=None, title="t", suggestion="", file="app.py"):
    return {"file": file, "start_line": start or line, "line": line, "severity": severity,
            "category": "correctness", "title": title, "explanation": f"{title} explained", "suggestion": suggestion}


def message(payload=None, stop="end_turn", blocks=None, model="served"):
    if blocks is None:
        blocks = [NS(type="thinking", thinking=""), NS(type="text", text=json.dumps(payload))]
    details = NS(category="cyber") if stop == "refusal" else None
    return NS(content=blocks, stop_reason=stop, stop_details=details, model=model,
              usage=NS(input_tokens=10, output_tokens=5))


class FakeClient:
    def __init__(self, replies):
        self.replies, self.calls = replies, []
        self.beta = NS(messages=NS(stream=self._stream))

    @contextlib.contextmanager
    def _stream(self, **kwargs):
        self.calls.append(kwargs)
        reply = self.replies[kwargs["model"]]
        if isinstance(reply, Exception):
            raise reply
        yield NS(get_final_message=lambda: reply)


JOBS = {"jobs": [
    {"name": "ubuntu-latest · Python 3.13", "status": "completed", "conclusion": "success", "steps": []},
    {"name": "windows-latest · Python 3.9", "status": "completed", "conclusion": "failure", "steps": [
        {"name": "MCP tests", "conclusion": "success"}, {"name": "Plugin tests", "conclusion": "failure"}]},
    {"name": "Plugin manifest", "status": "completed", "conclusion": "success", "steps": []},
    {"name": "Two-model review", "status": "in_progress", "conclusion": None, "steps": []},
]}


class FakeGitHub:
    def __init__(self, reject_inline=False, post_status=None, app=APP, refuse_events=(), reviews=(), jobs=JOBS):
        self.reject_inline, self.post_status, self.app = reject_inline, post_status, app
        self.refuse_events, self.reviews, self.jobs = set(refuse_events), list(reviews), jobs
        self.posted, self.calls, self.dismissed = [], [], []

    def request(self, method, path, body=None, accept=None):
        self.calls.append((method, path))
        if method == "POST":
            if self.post_status:
                raise urllib.error.HTTPError(path, self.post_status, "Forbidden", {}, None)
            if self.reject_inline and body.get("comments"):
                raise urllib.error.HTTPError(path, 422, "Unprocessable Entity", {}, None)
            if body["event"] in self.refuse_events:  # "GitHub Actions is not permitted to approve pull requests"
                raise urllib.error.HTTPError(path, 422, "Unprocessable Entity", {}, None)
            self.posted.append(body)
            state = {"APPROVE": "APPROVED", "REQUEST_CHANGES": "CHANGES_REQUESTED"}.get(body["event"], "COMMENTED")
            review = {"id": 100 + len(self.posted), "state": state, "user": {"login": "github-actions[bot]"},
                      "html_url": f"https://github.com/o/r/pull/7#pullrequestreview-{100 + len(self.posted)}"}
            self.reviews.append(review)
            return review
        if method == "PUT" and path.endswith("/dismissals"):
            self.dismissed.append(int(path.split("/")[-2]))
            return {}
        if "/pulls/7/reviews?" in path:
            return self.reviews if "page=1" in path else []
        if "/actions/runs/55/attempts/2/jobs" in path:
            if isinstance(self.jobs, Exception):
                raise self.jobs
            return self.jobs
        if path.endswith("/pulls/7"):
            return {"title": "Price totals", "body": "Sum prices.", "head": {"sha": "abc1234def"}}
        if "/pulls/7/files" in path:
            return FILES if "page=1" in path else []
        if "/contents/app.py" in path:
            if isinstance(self.app, Exception):
                raise self.app
            return self.app
        if "/contents/logo.png" in path:
            return "\x89PNG\x00"
        raise AssertionError(f"unexpected request {method} {path}")


def ok(model=None):
    return message({"summary": "nothing", "findings": []}, model=model or REVIEWER)


def judged(decision="approve", works=True, covered=True, changes=()):
    """The decision fields the peer adds to its review."""
    return {"functionality_correct": works, "functionality_note": "total() handles an empty list",
            "tests_cover_changes": covered, "tests_note": "tests/test_app.py::test_total",
            "decision": decision, "required_changes": list(changes)}


PASSED = {"TESTS_RESULT": "success", "VALIDATE_RESULT": "success"}
ENV = dict(PASSED, FAIL_ON="critical")


class PatchTest(unittest.TestCase):
    def test_commentable_lines_and_hunks(self):
        self.assertEqual(ai.parse_patch(PATCH), {1: 0, 2: 0, 3: 0, 4: 0, 5: 0, 11: 1, 12: 1, 13: 1})
        self.assertEqual(ai.parse_patch(""), {})

    def test_lines_are_split_on_newline_only(self):
        patch = "@@ -1,2 +1,3 @@\n a\x0cb\n+c\u2028d\n e"
        self.assertEqual(ai.parse_patch(patch), {1: 0, 2: 0, 3: 0})
        self.assertEqual(ai.split_lines("a\x0cb\r\nc\n"), ["a\x0cb\r", "c"])
        self.assertEqual(ai.split_lines("a\n\n"), ["a", ""])

    def test_clean_strips_dot_slash_and_orders_lines(self):
        f = ai.clean(finding(2, start=4, file="./app.py"))
        self.assertEqual((f["file"], f["start_line"], f["line"]), ("app.py", 2, 4))
        self.assertEqual(ai.clean(finding(3, file=".github/x.yml"))["file"], ".github/x.yml")


class ContextTest(unittest.TestCase):
    def test_numbered_files_and_skips(self):
        gh, pr = FakeGitHub(), None
        pr = ai.load_pull_request(gh, "o/r", 7)
        text, omitted = ai.build_context(gh, pr, 10**6)
        self.assertEqual(omitted, [])
        self.assertIn('<file path="app.py">', text)
        self.assertIn("    4      return sum(i.price for i in items)\n", text)
        self.assertIn("--- logo.png (added)\n(no text diff: binary or too large)", text)
        self.assertNotIn('<file path="logo.png">', text)  # binary
        self.assertNotIn('<file path="old.py">', text)    # removed
        self.assertFalse(any("/contents/old.py" in p for _, p in gh.calls))

        odd = FakeGitHub(app="x = 1\x0c\r\ny = 2\n")
        odd_text, _ = ai.build_context(odd, ai.load_pull_request(odd, "o/r", 7), 10**6)
        self.assertIn('<file path="app.py">\n    1  x = 1\x0c\n    2  y = 2\n</file>', odd_text)
        down = FakeGitHub(app=urllib.error.URLError("connection reset"))
        down_text, omitted = ai.build_context(down, ai.load_pull_request(down, "o/r", 7), 10**6)
        self.assertNotIn('<file path="app.py">', down_text)  # a network error leaves the file out, no crash
        self.assertEqual(omitted, [])

        _, omitted = ai.build_context(gh, pr, text.index('\n<file path="app.py">') + 5)
        self.assertEqual(omitted, ["app.py"])
        with self.assertRaises(ai.ReviewError):
            ai.build_context(gh, pr, 50)


class AskTest(unittest.TestCase):
    def test_request_shape(self):
        client = FakeClient({REVIEWER: ok()})
        data, served = ai.ask(client, REVIEWER, "high", "sys", "prompt", ai.REVIEW_SCHEMA, log=lambda _: None)
        self.assertEqual((data["findings"], served), ([], REVIEWER))
        call = client.calls[0]
        self.assertEqual(call["model"], REVIEWER)
        self.assertEqual(call["betas"], ["server-side-fallback-2026-07-01"])
        self.assertEqual(call["fallbacks"], "default")
        self.assertEqual(call["thinking"], {"type": "adaptive"})
        self.assertEqual(call["output_config"]["effort"], "high")
        self.assertEqual(call["output_config"]["format"], {"type": "json_schema", "schema": ai.REVIEW_SCHEMA})
        self.assertNotIn("tool_choice", call)  # forced tool use is rejected by these models

    def test_text_after_a_fallback_switch(self):
        fallback = NS(type="fallback")
        restarted = [NS(type="text", text='{"summ'), fallback, NS(type="text", text='{"summary": "s", "findings": []}')]
        continued = [NS(type="text", text='{"summary": "s", '), fallback, NS(type="text", text='"findings": []}')]
        for blocks in (restarted, continued):
            client = FakeClient({REVIEWER: message(blocks=blocks, model="claude-opus-4-8")})
            data, served = ai.ask(client, REVIEWER, "high", "s", "p", ai.REVIEW_SCHEMA, log=lambda _: None)
            self.assertEqual((data["summary"], served), ("s", "claude-opus-4-8"))

    def test_unusable_answers_raise(self):
        cases = {
            "declined to review (category: cyber)": message(stop="refusal", blocks=[]),
            "ran out of output tokens": message(stop="max_tokens", blocks=[NS(type="text", text='{"s')]),
            "did not return valid JSON": message(blocks=[NS(type="text", text="no json")]),
            "returned JSON without valid findings": message({"summary": "s", "findings": "none"}),
            "returned JSON without valid summary, findings": message({}),
            "returned JSON without valid (the reply is not a JSON object)": message([1, 2]),
            "returned JSON without valid findings[0].line, findings[0].severity": message(
                {"summary": "s", "findings": [dict(finding(3), line="3", severity="blocker")]}),
            "returned JSON without valid findings[1].file": message(
                {"summary": "s", "findings": [finding(3), {k: v for k, v in finding(4).items() if k != "file"}]}),
            "findings[0].category and 3 more": message({"summary": "s", "findings": [{}]}),  # 8 missing, 5 named
            "request failed: overloaded": RuntimeError("overloaded"),
        }
        for expected, reply in cases.items():
            with self.assertRaises(ai.ReviewError) as caught:
                ai.ask(FakeClient({REVIEWER: reply}), REVIEWER, "high", "s", "p", ai.REVIEW_SCHEMA, log=lambda _: None)
            self.assertIn(expected, str(caught.exception))


class CombineTest(unittest.TestCase):
    def test_verdicts(self):
        findings = [dict(finding(n, title=f"f{n}"), id=f"R{n}") for n in (1, 2, 3, 4)]
        peer = {"summary": "s", "missed": [finding(5, "critical", title="new")], "verdicts": [
            {"id": "R1", "verdict": "confirmed", "reason": "", "finding": finding(1, "major", title="reworded")},
            {"id": "R2", "verdict": "rejected", "reason": "handled above", "finding": findings[1]},
            {"id": "R3", "verdict": "corrected", "reason": "wrong line", "finding": finding(9, title="f3")},
            {"id": "R3", "verdict": "rejected", "reason": "dup", "finding": findings[2]},
            {"id": "R99", "verdict": "confirmed", "reason": "", "finding": finding(1)},
        ]}
        posted, rejected, unverified = ai.combine(findings, peer)
        self.assertEqual([(f["title"], how) for f, how, _ in posted],
                         [("new", "added"), ("f1", "confirmed"), ("f3", "corrected")])
        self.assertEqual(posted[2][0]["line"], 9)
        self.assertEqual([(f["id"], why) for f, why in rejected], [("R2", "handled above")])
        self.assertEqual([f["id"] for f in unverified], ["R4"])
        posted, rejected, unverified = ai.combine(findings, None)
        self.assertEqual((posted, rejected, len(unverified)), ([], [], 4))


class RunTest(unittest.TestCase):
    def replies(self, peer_reply=None, **decision):
        first = {"summary": "first summary", "findings": [
            finding(4, "critical", title="price may be missing", suggestion="    return sum(i.price or 0 for i in items)\n"),
            finding(12, "major", title="b changed"),
            finding(8, title="comment is stale"),
            finding(4, start=2, title="unchecked"),
        ]}
        peer = {"summary": "Peer summary.", "missed": [
            finding(12, start=11, title="use a constant", suggestion="    a = 1\n    b = THREE  # not ``` here"),
        ], "verdicts": [
            {"id": "R1", "verdict": "confirmed", "reason": "", "finding": first["findings"][0]},
            {"id": "R2", "verdict": "rejected", "reason": "intended change", "finding": first["findings"][1]},
            {"id": "R3", "verdict": "corrected", "reason": "more serious", "finding": finding(8, "major", title="comment is stale")},
        ], **judged(**decision)}
        return {REVIEWER: message(first, model=REVIEWER), PEER: peer_reply or message(peer, model=PEER)}

    def test_posts_verified_review(self):
        gh, client, log = FakeGitHub(), FakeClient(self.replies()), []
        code = ai.run("o/r", 7, False, ENV, gh=gh, client=client, out=log.append)
        self.assertEqual(code, 1)  # a verified critical finding fails the check
        self.assertIn("1 verified finding(s) at critical", "\n".join(log))
        self.assertIn("<test_results>\nOverall: test jobs success, validate jobs success\n</test_results>",
                      client.calls[1]["messages"][0]["content"])
        self.assertEqual([c["model"] for c in client.calls], [REVIEWER, PEER])
        self.assertIn('<first_review model="claude-sonnet-5-5">', client.calls[1]["messages"][0]["content"])
        self.assertIn('"id": "R4"', client.calls[1]["messages"][0]["content"])

        review, = gh.posted  # the peer approved, but a verified critical finding withholds the approval
        self.assertEqual((review["event"], review["commit_id"]), ("REQUEST_CHANGES", "abc1234def"))
        first, second = review["comments"]
        self.assertEqual((first["path"], first["line"], first["side"]), ("app.py", 4, "RIGHT"))
        self.assertNotIn("start_line", first)
        self.assertIn("```suggestion\n    return sum(i.price or 0 for i in items)\n```", first["body"])
        self.assertIn("confirmed by `claude-opus-5-5`", first["body"])
        self.assertEqual((second["start_line"], second["line"]), (11, 12))
        self.assertIn("````suggestion\n", second["body"])
        self.assertIn("Missed by `claude-sonnet-5-5`, found by `claude-opus-5-5`", second["body"])

        body = review["body"]
        self.assertIn("### Decision: ❌ Changes requested\n\nPeer summary.", body)
        self.assertIn("approval was withheld: 1 verified finding(s) at FAIL_ON severity or above.", body)
        self.assertEqual(body.count("Peer summary."), 1)
        self.assertIn("| Rejected by the peer | 1 |", body)
        self.assertIn("### Findings outside the changed lines", body)
        self.assertIn("comment is stale (`app.py:8`, corrected)", body)
        self.assertIn("**Why rejected:** intended change", body)
        self.assertIn("Not verified by the peer (1)", body)
        self.assertIn("The peer gave no verdict for 1 finding(s)", body)
        self.assertIn("<details open><summary>Not verified by the peer (1)", body)

    def test_peer_skipping_a_severe_finding_fails_the_check(self):
        first = {"summary": "s", "findings": [finding(4, "critical", title="severe"), finding(2, title="small")]}
        peer = {"summary": "p", "missed": [], "verdicts": [
            {"id": "R2", "verdict": "rejected", "reason": "no", "finding": first["findings"][1]}], **judged()}
        client = FakeClient({REVIEWER: message(first), PEER: message(peer)})
        gh, log = FakeGitHub(), []
        self.assertEqual(ai.run("o/r", 7, False, ENV, gh=gh, client=client, out=log.append), 1)
        self.assertIn("The peer gave no verdict for 1 finding(s) at critical", "\n".join(log))
        self.assertEqual(gh.posted[0]["event"], "REQUEST_CHANGES")
        self.assertEqual(gh.posted[0]["comments"], [])

    def test_job_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "summary.md")
            env = {"FAIL_ON": "none", "GITHUB_STEP_SUMMARY": path}
            ai.run("o/r", 7, False, env, gh=FakeGitHub(), client=FakeClient(self.replies()), out=lambda _: None)
            text = Path(path).read_text(encoding="utf-8")
            self.assertTrue(text.startswith("## AI peer review"))
            self.assertIn("### Inline comments", text)
            self.assertIn("**`app.py:4`**", text)
            self.assertIn("**`app.py:11-12`**", text)
            self.assertIn("Posted to [pull request #7](https://github.com/o/r/pull/7).", text)

            os.remove(path)  # written before posting, so a failed POST still leaves the review on the run page
            with self.assertRaises(urllib.error.HTTPError):
                ai.run("o/r", 7, False, env, gh=FakeGitHub(post_status=403), client=FakeClient(self.replies()),
                       out=lambda _: None)
            self.assertIn("## AI peer review", Path(path).read_text(encoding="utf-8"))

            os.remove(path)
            ai.run("o/r", 7, False, dict(env, MAX_PROMPT_CHARS="50"), gh=FakeGitHub(), client=FakeClient({}),
                   out=lambda _: None)
            self.assertIn("Skipped: the diff is", Path(path).read_text(encoding="utf-8"))

    def test_unknown_fail_on_fails_before_any_work(self):
        gh, client, log = FakeGitHub(), FakeClient({}), []
        self.assertEqual(ai.run("o/r", 7, False, {"FAIL_ON": "critcal"}, gh=gh, client=client, out=log.append), 1)
        self.assertEqual(log, ["::error::FAIL_ON is 'critcal'; use one of critical, major, minor or none."])
        self.assertEqual((gh.calls, client.calls), ([], []))
        self.assertEqual(ai.run("o/r", 7, False, {"FAIL_ON": " Major "}, gh=FakeGitHub(),
                                client=FakeClient(self.replies()), out=lambda _: None), 1)  # case and spaces are fine

    def test_fail_on_none_leaves_the_decision_to_the_peer(self):
        gh = FakeGitHub()
        env = dict(PASSED, FAIL_ON="none")
        self.assertEqual(ai.run("o/r", 7, False, env, gh=gh, client=FakeClient(self.replies()), out=lambda _: None), 0)
        self.assertEqual(gh.posted[0]["event"], "APPROVE")

    def test_peer_failure_posts_unverified_findings_only(self):
        gh, log = FakeGitHub(), []
        client = FakeClient(self.replies(peer_reply=RuntimeError("overloaded")))
        self.assertEqual(ai.run("o/r", 7, False, ENV, gh=gh, client=client, out=log.append), 1)
        review, = gh.posted
        self.assertEqual(review["event"], "COMMENT")  # no decision without the peer
        self.assertNotIn("### Decision", review["body"])
        self.assertEqual(review["comments"], [])
        self.assertIn("The peer review failed", review["body"])
        self.assertIn("<details open><summary>Not verified by the peer (4)", review["body"])
        self.assertIn("::error::The peer review failed", log[-1])

    def test_peer_reply_without_the_decision_fields_is_a_peer_failure(self):
        for reply in ({}, {"summary": "s", "verdicts": [], "missed": []}):  # an empty reply, then one with no decision
            gh, log = FakeGitHub(), []
            client = FakeClient(self.replies(peer_reply=message(reply, model=PEER)))
            self.assertEqual(ai.run("o/r", 7, False, ENV, gh=gh, client=client, out=log.append), 1)
            self.assertEqual(gh.posted[0]["event"], "COMMENT")
            self.assertIn("The peer review failed", gh.posted[0]["body"])
            self.assertIn("returned JSON without valid", log[-1])

    def test_malformed_verdict_is_a_peer_failure(self):
        replies = self.replies()
        peer = json.loads(replies[PEER].content[1].text)
        del peer["verdicts"][0]["finding"]["line"]  # a verdict whose finding has no line
        peer["verdicts"][1]["verdict"] = "maybe"     # and one with a verdict outside the enum
        replies[PEER] = message(peer, model=PEER)
        gh, log = FakeGitHub(), []
        self.assertEqual(ai.run("o/r", 7, False, ENV, gh=gh, client=FakeClient(replies), out=log.append), 1)
        self.assertEqual(gh.posted[0]["event"], "COMMENT")
        self.assertIn("The peer review failed", gh.posted[0]["body"])
        self.assertIn("without valid verdicts[0].finding.line, verdicts[1].verdict", log[-1])

    def test_first_review_failure(self):
        gh, client = FakeGitHub(), FakeClient({REVIEWER: message(stop="refusal", blocks=[])})
        self.assertEqual(ai.run("o/r", 7, False, ENV, gh=gh, client=client, out=lambda _: None), 1)
        self.assertIn("The first review failed", gh.posted[0]["body"])
        self.assertEqual(len(client.calls), 1)

    def test_inline_rejected_by_github_moves_to_body(self):
        gh = FakeGitHub(reject_inline=True)
        ai.run("o/r", 7, False, {"FAIL_ON": "none"}, gh=gh, client=FakeClient(self.replies()), out=lambda _: None)
        review, = gh.posted
        self.assertNotIn("comments", review)
        self.assertIn("### Inline comments GitHub did not accept", review["body"])
        self.assertIn("`app.py:4`", review["body"])

    def test_skips(self):
        gh = FakeGitHub()
        self.assertEqual(ai.run("o/r", 7, False, {}, gh=gh, out=lambda _: None), 0)  # no credentials
        self.assertEqual(gh.calls, [])
        with mock.patch.object(ai, "make_client", side_effect=AssertionError("stop here")):
            with self.assertRaises(AssertionError):  # federation settings count as credentials
                ai.run("o/r", 7, False, {"ANTHROPIC_FEDERATION_RULE_ID": "fdrl_x"}, gh=gh, out=lambda _: None)
        gh.calls.clear()
        client, log = FakeClient({}), []
        self.assertEqual(ai.run("o/r", 7, False, {"MAX_PROMPT_CHARS": "50"}, gh=gh, client=client, out=log.append), 1)
        self.assertIn("Skipped: the diff is", gh.posted[0]["body"])
        self.assertIn("The pull request is not approved", gh.posted[0]["body"])
        self.assertTrue(log[-1].startswith("::error::Not reviewed: the diff is"))  # the required check must not pass
        self.assertEqual(client.calls, [])

    def test_a_newer_push_is_left_to_its_own_run(self):
        gh, client, log = FakeGitHub(reviews=[{"id": 5, "state": "CHANGES_REQUESTED",
                                               "user": {"login": "github-actions[bot]"}}]), FakeClient({}), []
        env = dict(ENV, HEAD_SHA="0ld5ha0000")  # the fake pull request's head is abc1234def
        self.assertEqual(ai.run("o/r", 7, False, env, gh=gh, client=client, out=log.append), 1)
        self.assertEqual((gh.posted, gh.dismissed, client.calls), ([], [], []))
        self.assertIn("moved to abc1234 after this run tested 0ld5ha0", log[-1])
        self.assertEqual(ai.run("o/r", 7, True, dict(ENV, HEAD_SHA="abc1234def", FAIL_ON="none"), gh=FakeGitHub(),
                                client=FakeClient(self.replies()), out=lambda _: None), 0)  # same commit: reviewed

    def test_no_changed_files_is_not_an_approval(self):
        gh, log = FakeGitHub(), []
        with mock.patch.object(ai, "load_pull_request", return_value=ai.PullRequest("o/r", 7, "t", "", "abc1234def")):
            self.assertEqual(ai.run("o/r", 7, False, ENV, gh=gh, client=FakeClient({}), out=log.append), 1)
        self.assertIn("not approved", log[-1])

    def test_dry_run_prints_instead_of_posting(self):
        gh, log = FakeGitHub(), []
        ai.run("o/r", 7, True, {"FAIL_ON": "none"}, gh=gh, client=FakeClient(self.replies()), out=log.append)
        self.assertEqual(gh.posted, [])
        printed = next(line for line in log if line.startswith("{"))
        self.assertEqual(json.loads(printed)["event"], "REQUEST_CHANGES")  # no test results outside the workflow
        self.assertFalse(any(method != "GET" or "/reviews" in path for method, path in gh.calls))


class DecisionTest(unittest.TestCase):
    replies = RunTest.replies

    def run_review(self, env=None, gh=None, **decision):
        gh, log = gh or FakeGitHub(), []
        client = FakeClient(self.replies(**decision))
        code = ai.run("o/r", 7, False, dict(PASSED, FAIL_ON="none", **(env or {})), gh=gh, client=client,
                      out=log.append)
        return code, gh, client, log

    def test_approves_when_the_tests_pass_and_the_peer_approves(self):
        code, gh, _, _ = self.run_review()
        self.assertEqual(code, 0)
        review, = gh.posted
        self.assertEqual(review["event"], "APPROVE")
        body = review["body"]
        self.assertIn("Peer review and decision: `claude-opus-5-5`", body)
        self.assertIn("### Decision: ✅ Approved", body)
        self.assertIn("| Regression tests (this run) | ✅ passed |", body)
        self.assertIn("| Functionality | ✅ total() handles an empty list |", body)
        self.assertIn("| Tests cover the change | ✅ tests/test_app.py::test_total |", body)
        self.assertNotIn("withheld", body)

    def test_failing_tests_withhold_the_approval(self):
        env = {"TESTS_RESULT": "failure", "GITHUB_RUN_ID": "55", "GITHUB_RUN_ATTEMPT": "2"}
        code, gh, client, log = self.run_review(env)
        self.assertEqual(code, 1)
        prompt = client.calls[1]["messages"][0]["content"]
        self.assertIn("Overall: test jobs failure, validate jobs success", prompt)
        self.assertIn("- windows-latest · Python 3.9: failure (failed step: Plugin tests)", prompt)
        self.assertNotIn("Two-model review", prompt)  # the review job itself is still running
        review, = gh.posted
        self.assertEqual(review["event"], "REQUEST_CHANGES")
        self.assertIn("| Regression tests (this run) | ❌ failed: windows-latest · Python 3.9 (Plugin tests) |",
                      review["body"])
        self.assertIn("approval was withheld: the regression tests failed: windows-latest · Python 3.9 (Plugin tests).",
                      review["body"])
        self.assertEqual(log[-1], "::error::claude-opus-5-5 approved, but the approval was withheld:%0A"
                                  "- the regression tests failed: windows-latest · Python 3.9 (Plugin tests)%0A"
                                  "Full review: https://github.com/o/r/pull/7#pullrequestreview-101")

    def test_job_list_failure_falls_back_to_the_overall_result(self):
        gh = FakeGitHub(jobs=urllib.error.URLError("timeout"))
        code, gh, _, log = self.run_review({"GITHUB_RUN_ID": "55", "GITHUB_RUN_ATTEMPT": "2"}, gh=gh)
        self.assertEqual((code, gh.posted[0]["event"]), (0, "APPROVE"))
        self.assertTrue(any("Could not list the test jobs" in line for line in log))

    def test_peer_requests_changes(self):
        code, gh, _, log = self.run_review(decision="request_changes", works=False,
                                           changes=["Return 0 for a missing price in app.py:4."])
        self.assertEqual(code, 1)
        review, = gh.posted
        self.assertEqual(review["event"], "REQUEST_CHANGES")
        self.assertIn("| Functionality | ❌ total() handles an empty list |", review["body"])
        self.assertIn("**Required changes:**\n\n1. Return 0 for a missing price in app.py:4.", review["body"])
        self.assertNotIn("withheld", review["body"])
        self.assertEqual(log[-1], "::error::claude-opus-5-5 requested changes:%0A"
                                  "- the peer found the functionality incorrect%0A"
                                  "- Required: Return 0 for a missing price in app.py:4.%0A"
                                  "Full review: https://github.com/o/r/pull/7#pullrequestreview-101")

    def test_the_error_names_failing_tests_when_the_peer_requests_changes(self):
        code, gh, _, log = self.run_review({"TESTS_RESULT": "cancelled", "GITHUB_RUN_ID": "55",
                                            "GITHUB_RUN_ATTEMPT": "2"}, decision="request_changes")
        self.assertEqual(code, 1)
        self.assertNotIn("withheld", gh.posted[0]["body"])  # the peer decided; the code did not overrule it
        self.assertIn("requested changes:%0A- the regression tests failed: windows-latest · Python 3.9 (Plugin tests)",
                      log[-1])

    def test_peer_checks_withhold_its_own_approval(self):
        code, gh, _, _ = self.run_review(works=False, covered=False)
        self.assertEqual((code, gh.posted[0]["event"]), (1, "REQUEST_CHANGES"))
        self.assertIn("withheld: the peer found the functionality incorrect; the peer found the change not covered "
                      "by tests.", gh.posted[0]["body"])

    def test_missing_test_results_withhold_the_approval(self):
        code, gh, _, _ = self.run_review({"TESTS_RESULT": "", "VALIDATE_RESULT": ""})
        self.assertEqual((code, gh.posted[0]["event"]), (1, "REQUEST_CHANGES"))
        self.assertIn("| Regression tests (this run) | ⚠️ results not available |", gh.posted[0]["body"])

    def test_falls_back_to_a_comment_when_actions_may_not_approve(self):
        code, gh, _, log = self.run_review(gh=FakeGitHub(refuse_events={"APPROVE"}))
        self.assertEqual(code, 0)  # the check still follows the decision
        review, = gh.posted
        self.assertEqual(review["event"], "COMMENT")
        self.assertEqual(len(review["comments"]), 2)
        self.assertIn("GitHub did not accept the approval from this workflow", review["body"])
        self.assertTrue(any("Allow GitHub Actions to create and approve pull requests" in line for line in log))

    def test_earlier_change_requests_from_the_workflow_are_dismissed(self):
        earlier = [{"id": 5, "state": "CHANGES_REQUESTED", "user": {"login": "github-actions[bot]"}},
                   {"id": 6, "state": "CHANGES_REQUESTED", "user": {"login": "josuebass09"}},
                   {"id": 7, "state": "APPROVED", "user": {"login": "github-actions[bot]"}}]
        _, gh, _, _ = self.run_review(gh=FakeGitHub(reviews=earlier), decision="request_changes")
        self.assertEqual(gh.dismissed, [5, 7])  # not a person's review, and not the one just posted (101)

    def test_an_earlier_approval_is_dismissed_when_the_new_run_does_not_approve(self):
        earlier = [{"id": 7, "state": "APPROVED", "user": {"login": "github-actions[bot]"}}]
        gh = FakeGitHub(reviews=earlier)
        code = ai.run("o/r", 7, False, dict(PASSED, MAX_PROMPT_CHARS="50"), gh=gh, client=FakeClient({}),
                      out=lambda _: None)
        self.assertEqual((code, gh.posted[0]["event"], gh.dismissed), (1, "COMMENT", [7]))

    def test_footer_points_to_the_tests_workflow(self):
        _, gh, _, _ = self.run_review()
        self.assertIn("Posted by the Two-model review job in .github/workflows/tests.yml.", gh.posted[0]["body"])


class IdentityTokenTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "jwt")
        self.env = {"ACTIONS_ID_TOKEN_REQUEST_URL": "https://gh.example/token?api-version=2.0",
                    "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "req-token", "ANTHROPIC_IDENTITY_TOKEN_FILE": self.path}
        self.issued = []

    def tearDown(self):
        self.dir.cleanup()

    def fake_urlopen(self, req, timeout=None):
        self.issued.append(req)
        body = json.dumps({"value": f"jwt-{len(self.issued)}"}).encode()
        return contextlib.closing(NS(read=lambda: body, close=lambda: None))

    def test_writes_a_fresh_token_with_the_anthropic_audience(self):
        with mock.patch.object(ai.urllib.request, "urlopen", self.fake_urlopen):
            ai.refresh_identity_token(self.env)
            ai.refresh_identity_token(self.env)
        self.assertEqual(Path(self.path).read_text(), "jwt-2")
        self.assertEqual(self.issued[0].full_url,
                         "https://gh.example/token?api-version=2.0&audience=https%3A%2F%2Fapi.anthropic.com")
        self.assertEqual(self.issued[0].get_header("Authorization"), "Bearer req-token")
        if os.name == "posix":
            self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o600)

    def test_does_nothing_outside_actions_or_with_an_api_key(self):
        with mock.patch.object(ai.urllib.request, "urlopen", self.fake_urlopen):
            ai.refresh_identity_token({"ANTHROPIC_IDENTITY_TOKEN_FILE": self.path})
            ai.refresh_identity_token(dict(self.env, ANTHROPIC_API_KEY="sk-ant-x"))
        self.assertEqual(self.issued, [])
        self.assertFalse(os.path.exists(self.path))

    def test_failure_is_a_review_error(self):
        def broken(req, timeout=None):
            raise urllib.error.URLError("no route")
        with mock.patch.object(ai.urllib.request, "urlopen", broken):
            with self.assertRaises(ai.ReviewError):
                ai.refresh_identity_token(self.env)

    def test_each_stage_gets_its_own_token(self):
        client = FakeClient({REVIEWER: ok(), PEER: message({"summary": "s", "verdicts": [], "missed": [], **judged()})})
        with mock.patch.object(ai.urllib.request, "urlopen", self.fake_urlopen):
            code = ai.run("o/r", 7, True, dict(self.env, FAIL_ON="none", **PASSED), gh=FakeGitHub(), client=client,
                          out=lambda _: None)
        self.assertEqual((code, len(self.issued), len(client.calls)), (0, 2, 2))


class WorkflowTest(unittest.TestCase):
    def test_changes_to_ci_and_the_review_gate_need_the_owner(self):
        # The gate runs the script and workflow from the pull request it judges, so changes to them need a
        # code owner's review, which an author cannot give to their own pull request.
        owners = (ROOT / ".github" / "CODEOWNERS").read_text(encoding="utf-8").splitlines()
        self.assertIn("/.github/ @josuebass09", owners)

    def test_coderabbit_reviews_pull_requests(self):
        config = (ROOT / ".coderabbit.yaml").read_text(encoding="utf-8")
        auto_review = config[config.index("  auto_review:"):config.index("  path_instructions:")]
        self.assertIn("enabled: true", auto_review)
        self.assertIn("drafts: false", auto_review)  # same as the two-model review: drafts wait
        self.assertIn("Standard library only", config)  # the rule from CONTRIBUTING.md it checks Python against

    def test_review_runs_after_the_regression_tests(self):
        workflows = ROOT / ".github" / "workflows"
        self.assertFalse((workflows / "ai-review.yml").exists())  # the review lives in the tests workflow
        text = (workflows / "tests.yml").read_text(encoding="utf-8")
        review = text[text.index("\n  review:"):]
        self.assertIn("python .github/scripts/ai_review.py", review)
        self.assertIn("name: Two-model review", review)  # main's branch protection requires this check name
        self.assertIn("needs: [test, validate]", review)
        self.assertIn("!cancelled()", review)  # still runs, and reports, when tests fail
        self.assertIn("TESTS_RESULT: ${{ needs.test.result }}", review)
        self.assertIn("VALIDATE_RESULT: ${{ needs.validate.result }}", review)
        for permission in ("pull-requests: write", "id-token: write", "actions: read"):
            self.assertIn(permission, review)
        self.assertIn("ready_for_review", text)  # a draft that becomes ready gets reviewed
        gate = review[review.index("    if: >-"):review.index("    runs-on:")]
        self.assertNotIn("repository_owner", gate)  # a skipped required check would count as passing
        self.assertNotIn("head.repo", gate)
        self.assertIn("vars.TWO_MODEL_REVIEW == 'on'", gate)  # off by default: CodeRabbit reviews instead
        check = review[review.index("Check that this run can be reviewed"):review.index("uses: actions/checkout")]
        self.assertIn("github.actor == github.repository_owner", check)  # the federation rule accepts only the owner
        self.assertIn("github.event.pull_request.head.repo.full_name != github.repository", check)
        self.assertEqual(check.count("exit 1"), 2)  # fork or someone else: fail, not skip
        self.assertIn("HEAD_SHA: ${{ github.event.pull_request.head.sha }}", review)
        for name in ("FEDERATION_RULE_ID", "ORGANIZATION_ID", "SERVICE_ACCOUNT_ID", "WORKSPACE_ID", "IDENTITY_TOKEN_FILE"):
            self.assertIn(f"ANTHROPIC_{name}:", review)
        self.assertNotIn("ANTHROPIC_API_KEY:", text)  # an API key, even empty, would win over federation
        self.assertNotIn("pull_request_target", text)  # would hand secrets to code from forks
        models = [line.split(":", 1)[1].split("#")[0].strip() for line in review.splitlines()
                  if line.strip().startswith(("REVIEWER_MODEL:", "PEER_MODEL:"))]
        self.assertEqual(len(models), 2)
        self.assertNotEqual(models[0], models[1])


if __name__ == "__main__":
    unittest.main()
