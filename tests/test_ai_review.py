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


class FakeGitHub:
    def __init__(self, reject_inline=False, post_status=None, app=APP):
        self.reject_inline, self.post_status, self.app = reject_inline, post_status, app
        self.posted, self.calls = [], []

    def request(self, method, path, body=None, accept=None):
        self.calls.append((method, path))
        if method == "POST":
            if self.post_status:
                raise urllib.error.HTTPError(path, self.post_status, "Forbidden", {}, None)
            if self.reject_inline and body.get("comments"):
                raise urllib.error.HTTPError(path, 422, "Unprocessable Entity", {}, None)
            self.posted.append(body)
            return {}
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


ENV = {"FAIL_ON": "critical"}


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
    def replies(self, peer_reply=None):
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
        ]}
        return {REVIEWER: message(first, model=REVIEWER), PEER: peer_reply or message(peer, model=PEER)}

    def test_posts_verified_review(self):
        gh, client, log = FakeGitHub(), FakeClient(self.replies()), []
        code = ai.run("o/r", 7, False, ENV, gh=gh, client=client, out=log.append)
        self.assertEqual(code, 1)  # a verified critical finding fails the check
        self.assertIn("1 verified finding(s) at critical", log[-1])
        self.assertEqual([c["model"] for c in client.calls], [REVIEWER, PEER])
        self.assertIn('<first_review model="claude-sonnet-5-5">', client.calls[1]["messages"][0]["content"])
        self.assertIn('"id": "R4"', client.calls[1]["messages"][0]["content"])

        review, = gh.posted
        self.assertEqual((review["event"], review["commit_id"]), ("COMMENT", "abc1234def"))
        first, second = review["comments"]
        self.assertEqual((first["path"], first["line"], first["side"]), ("app.py", 4, "RIGHT"))
        self.assertNotIn("start_line", first)
        self.assertIn("```suggestion\n    return sum(i.price or 0 for i in items)\n```", first["body"])
        self.assertIn("confirmed by `claude-opus-5-5`", first["body"])
        self.assertEqual((second["start_line"], second["line"]), (11, 12))
        self.assertIn("````suggestion\n", second["body"])
        self.assertIn("Missed by `claude-sonnet-5-5`, found by `claude-opus-5-5`", second["body"])

        body = review["body"]
        self.assertIn("Peer summary.", body)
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
            {"id": "R2", "verdict": "rejected", "reason": "no", "finding": first["findings"][1]}]}
        client = FakeClient({REVIEWER: message(first), PEER: message(peer)})
        gh, log = FakeGitHub(), []
        self.assertEqual(ai.run("o/r", 7, False, ENV, gh=gh, client=client, out=log.append), 1)
        self.assertIn("The peer gave no verdict for 1 finding(s) at critical", log[-1])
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

    def test_fail_on_none_passes(self):
        gh = FakeGitHub()
        self.assertEqual(ai.run("o/r", 7, False, {"FAIL_ON": "none"}, gh=gh, client=FakeClient(self.replies()), out=lambda _: None), 0)

    def test_peer_failure_posts_unverified_findings_only(self):
        gh, log = FakeGitHub(), []
        client = FakeClient(self.replies(peer_reply=RuntimeError("overloaded")))
        self.assertEqual(ai.run("o/r", 7, False, ENV, gh=gh, client=client, out=log.append), 1)
        review, = gh.posted
        self.assertEqual(review["comments"], [])
        self.assertIn("The peer review failed", review["body"])
        self.assertIn("<details open><summary>Not verified by the peer (4)", review["body"])
        self.assertIn("::error::The peer review failed", log[-1])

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
        client = FakeClient({})
        self.assertEqual(ai.run("o/r", 7, False, {"MAX_PROMPT_CHARS": "50"}, gh=gh, client=client), 0)
        self.assertIn("Skipped: the diff is", gh.posted[0]["body"])
        self.assertEqual(client.calls, [])

    def test_dry_run_prints_instead_of_posting(self):
        gh, log = FakeGitHub(), []
        ai.run("o/r", 7, True, {"FAIL_ON": "none"}, gh=gh, client=FakeClient(self.replies()), out=log.append)
        self.assertEqual(gh.posted, [])
        self.assertEqual(json.loads(log[-1])["event"], "COMMENT")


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
        client = FakeClient({REVIEWER: ok(), PEER: message({"summary": "s", "verdicts": [], "missed": []})})
        with mock.patch.object(ai.urllib.request, "urlopen", self.fake_urlopen):
            code = ai.run("o/r", 7, True, dict(self.env, FAIL_ON="none"), gh=FakeGitHub(), client=client,
                          out=lambda _: None)
        self.assertEqual((code, len(self.issued), len(client.calls)), (0, 2, 2))


class WorkflowTest(unittest.TestCase):
    def test_workflow_runs_the_script_with_two_models(self):
        text = (ROOT / ".github" / "workflows" / "ai-review.yml").read_text(encoding="utf-8")
        self.assertIn("python .github/scripts/ai_review.py", text)
        self.assertIn("pull-requests: write", text)
        self.assertIn("id-token: write", text)
        self.assertIn("github.actor == github.repository_owner", text)  # the federation rule accepts only the owner
        for name in ("FEDERATION_RULE_ID", "ORGANIZATION_ID", "SERVICE_ACCOUNT_ID", "WORKSPACE_ID", "IDENTITY_TOKEN_FILE"):
            self.assertIn(f"ANTHROPIC_{name}:", text)
        self.assertNotIn("ANTHROPIC_API_KEY:", text)  # an API key, even empty, would win over federation
        self.assertNotIn("pull_request_target", text)  # would hand secrets to code from forks
        models = [line.split(":", 1)[1].split("#")[0].strip() for line in text.splitlines()
                  if line.strip().startswith(("REVIEWER_MODEL:", "PEER_MODEL:"))]
        self.assertEqual(len(models), 2)
        self.assertNotEqual(models[0], models[1])


if __name__ == "__main__":
    unittest.main()
