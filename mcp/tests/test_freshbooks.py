import io
import json
import sys
import tempfile
import time
import unittest
import urllib.error
from argparse import Namespace
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import freshbooks as fb  # noqa: E402

STANDUP = "Acme Standup"
CFG = dict(fb.DEFAULTS, STANDUP_NOTE=STANDUP, FB_BUSINESS_ID="111", FB_IDENTITY_ID="222", FB_PROJECT_ID="333",
           FB_SERVICE_MEETING_ID="10", FB_SERVICE_GENERAL_ID="20")


class MemoryStore(fb.TokenStore):
    def __init__(self, data):
        self.data = dict(data)
        self.saves = 0

    def load(self):
        return dict(self.data)

    def save(self, data):
        self.data = dict(data)
        self.saves += 1


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeAPI:
    """Records requests; answers token refreshes and time-entry calls."""

    def __init__(self, existing=None, fail_first_401=False):
        self.requests = []
        self.existing = existing or []
        self.fail_first_401 = fail_first_401
        self.refresh_count = 0
        self.next_id = 500

    def __call__(self, req, timeout=None):
        body = json.loads(req.data) if req.data else None
        self.requests.append((req.get_method(), req.full_url, body, req.get_header("Authorization")))
        if req.full_url == fb.TOKEN_URL:
            self.refresh_count += 1
            return FakeResponse(json.dumps({"access_token": f"acc{self.refresh_count}",
                                            "refresh_token": f"ref{self.refresh_count}",
                                            "expires_in": 43200}).encode())
        if self.fail_first_401:
            self.fail_first_401 = False
            raise urllib.error.HTTPError(req.full_url, 401, "unauth", {}, io.BytesIO(b"expired"))
        if req.get_method() == "GET" and "time_entries" in req.full_url:
            if "identity_id=" in req.full_url and "team=true" not in req.full_url:  # what FreshBooks answers
                raise urllib.error.HTTPError(req.full_url, 422, "Unprocessable", {}, io.BytesIO(
                    b'{"errorCode": 1001, "message": "team must be true in order to use identity_id filter"}'))
            return FakeResponse(json.dumps({"time_entries": self.existing, "meta": {}}).encode())
        if req.get_method() == "POST":
            self.next_id += 1
            return FakeResponse(json.dumps({"time_entry": dict(body["time_entry"], id=self.next_id)}).encode())
        if req.get_method() == "DELETE":
            return FakeResponse(b"")
        raise AssertionError(f"unexpected {req.get_method()} {req.full_url}")


def tokens(**extra):
    return dict(client_id="cid", client_secret="sec", redirect_uri="https://localhost/callback",
                refresh_token="ref0", **extra)


class BaseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        patches = [mock.patch.object(fb, "CONFIG_DIR", d), mock.patch.object(fb, "LOCK_FILE", d / "lock"),
                   mock.patch.object(fb, "STATE_FILE", d / "state.json")]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)


class BuildEntriesTest(unittest.TestCase):
    def test_durations_services_and_times(self):
        standup, general = fb.build_entries(CFG, date(2026, 12, 1), "  Worked on PROJ-1.  ")
        self.assertEqual((standup["duration"], general["duration"]), (1800, 27000))
        self.assertEqual((standup["service_id"], general["service_id"]), (10, 20))
        self.assertEqual(standup["note"], STANDUP)
        self.assertEqual(general["note"], "Worked on PROJ-1.")
        self.assertEqual(standup["identity_id"], 222)
        self.assertEqual(standup["project_id"], 333)
        self.assertNotIn("client_id", standup)
        local_nine = datetime(2026, 12, 1, 9, 0).astimezone().astimezone(timezone.utc)
        self.assertEqual(standup["started_at"], local_nine.strftime("%Y-%m-%dT%H:%M:%S.000Z"))
        self.assertTrue(general["started_at"] > standup["started_at"])

    def test_pending_entries_idempotency(self):
        planned = fb.build_entries(CFG, date(2026, 12, 1), "note")
        self.assertEqual(len(fb.pending_entries(planned, [], STANDUP)), 2)
        only_standup = fb.pending_entries(planned, [{"note": STANDUP}], STANDUP)
        self.assertEqual([e["kind"] for e in only_standup], ["general"])
        both = [{"note": STANDUP}, {"note": "manual entry"}]
        self.assertEqual(fb.pending_entries(planned, both, STANDUP), [])


class ClientTest(BaseTest):
    def test_refresh_rotates_and_persists_token(self):
        store, api = MemoryStore(tokens()), FakeAPI()
        client = fb.Client(CFG, store, opener=api)
        self.assertEqual(client.access_token(), "acc1")
        self.assertEqual(store.data["refresh_token"], "ref1")
        self.assertEqual(api.requests[0][2]["refresh_token"], "ref0")
        # cached access token is reused, no second refresh
        self.assertEqual(client.access_token(), "acc1")
        self.assertEqual(api.refresh_count, 1)

    def test_401_forces_one_refresh_and_retries(self):
        store = MemoryStore(tokens(access_token="old", expires_at=time.time() + 9999))
        api = FakeAPI(fail_first_401=True)
        fb.Client(CFG, store, opener=api).entries("111", "222", date(2026, 12, 1))
        self.assertEqual(api.refresh_count, 1)
        self.assertEqual(api.requests[-1][3], "Bearer acc1")

    def test_missing_tokens_is_clear_error(self):
        with self.assertRaisesRegex(fb.FreshBooksError, "not signed in"):
            fb.Client(CFG, MemoryStore({}), opener=FakeAPI()).access_token()


class CommandsTest(BaseTest):
    def run_post(self, api, **kw):
        client = fb.Client(CFG, MemoryStore(tokens()), opener=api)
        args = Namespace(date=date(2026, 12, 1), note="Reviewed #12.", note_file=None, dry_run=False)
        vars(args).update(kw)
        with mock.patch("sys.stdout", new=io.StringIO()) as out:
            fb.cmd_post(CFG, client, args)
        return out.getvalue()

    def test_dry_run_makes_no_requests(self):
        api = FakeAPI()
        out = json.loads(self.run_post(api, dry_run=True))
        self.assertEqual(api.requests, [])
        self.assertEqual([e["duration"] for e in out["entries"]], [1800, 27000])

    def test_post_creates_two_entries_and_undo_deletes_them(self):
        api = FakeAPI()
        out = json.loads(self.run_post(api))
        self.assertEqual([c["kind"] for c in out["created"]], ["standup", "general"])
        posts = [r for r in api.requests if r[0] == "POST" and "time_entries" in r[1]]
        self.assertEqual(posts[1][2]["time_entry"]["note"], "Reviewed #12.")
        self.assertNotIn("kind", posts[0][2]["time_entry"])
        client = fb.Client(CFG, MemoryStore(tokens()), opener=api)
        with mock.patch("sys.stdout", new=io.StringIO()):
            fb.cmd_undo(CFG, client, Namespace(date=date(2026, 12, 1)))
        deletes = [r[1] for r in api.requests if r[0] == "DELETE"]
        self.assertEqual(len(deletes), 2)
        self.assertEqual(fb.load_state(), {})

    def test_post_skips_when_already_logged(self):
        api = FakeAPI(existing=[{"note": STANDUP}, {"note": "General work"}])
        out = json.loads(self.run_post(api))
        self.assertEqual(out["created"], [])
        self.assertEqual(sorted(out["skipped"]), ["general", "standup"])


if __name__ == "__main__":
    unittest.main()
