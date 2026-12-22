import io
import json
import sys
import tempfile
import time
import unittest
import urllib.error
from argparse import Namespace
from datetime import date, datetime, timedelta, timezone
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

    def test_times_chosen_in_the_window(self):
        times = {"meeting_note": "Sprint planning", "meeting_minutes": 90, "general_minutes": 360}
        standup, general = fb.build_entries(CFG, date(2026, 12, 1), "note", times)
        self.assertEqual((standup["note"], standup["duration"], general["duration"]), ("Sprint planning", 5400, 21600))
        self.assertEqual((standup["service_id"], general["service_id"]), (10, 20))
        start = datetime.fromisoformat(standup["started_at"].replace("Z", "+00:00"))
        self.assertEqual(datetime.fromisoformat(general["started_at"].replace("Z", "+00:00")) - start,
                         timedelta(minutes=90))  # General starts when the longer Meetings entry ends
        day = date(2026, 12, 1)
        self.assertEqual(fb.day_times(CFG, day), fb.day_times(CFG, day, {"meeting_note": ""}))

    def test_a_day_without_the_meeting_has_only_general(self):
        cfg = dict(CFG, STANDUP_DAYS="Tue,Thu", STANDUP_MINUTES="60", GENERAL_MINUTES="420")
        tue, wed = date(2026, 12, 1), date(2026, 12, 2)
        self.assertEqual([(e["kind"], e["duration"]) for e in fb.build_entries(cfg, tue, "note")],
                         [("standup", 3600), ("general", 25200)])
        general, = fb.build_entries(cfg, wed, "note")
        self.assertEqual((general["kind"], general["duration"], general["service_id"]), ("general", 28800, 20))
        local_nine = datetime(2026, 12, 2, 9, 0).astimezone().astimezone(timezone.utc)
        self.assertEqual(general["started_at"], local_nine.strftime("%Y-%m-%dT%H:%M:%S.000Z"))  # from DAY_START
        # The window wins over the setting, both ways.
        times = {"meeting_note": "Retro", "meeting_minutes": 30, "general_minutes": 450}
        self.assertEqual([e["duration"] for e in fb.build_entries(cfg, wed, "note", times)], [1800, 27000])
        times = {"meeting_note": STANDUP, "meeting_minutes": 0, "general_minutes": 480}
        self.assertEqual([e["duration"] for e in fb.build_entries(cfg, tue, "note", times)], [28800])

    def test_a_set_of_meeting_notes_marks_the_meetings_entry(self):
        planned = fb.build_entries(CFG, date(2026, 12, 1), "note")
        marks = {STANDUP, "Sprint planning"}
        self.assertEqual([e["kind"] for e in fb.pending_entries(planned, [{"note": "Sprint planning"}], marks)],
                         ["general"])
        self.assertTrue(fb.day_complete([{"note": "Sprint planning"}, {"note": "work"}], marks))
        self.assertFalse(fb.day_complete([{"note": "Sprint planning"}, {"note": "work"}], STANDUP))
        self.assertFalse(fb.day_complete([{"note": "Sprint planning"}], marks))

    def test_a_day_without_the_meeting_is_complete_with_general(self):
        self.assertTrue(fb.day_complete([{"note": "work"}], STANDUP, meeting=False))
        self.assertFalse(fb.day_complete([{"note": "work"}], STANDUP, meeting=True))
        self.assertFalse(fb.day_complete([], STANDUP, meeting=False))
        self.assertFalse(fb.day_complete([{"note": STANDUP}], STANDUP, meeting=False))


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

    def test_post_with_another_meetings_note_is_recognized_later_and_undone(self):
        day = date(2026, 12, 1)
        times = {"meeting_note": "Sprint planning", "meeting_minutes": 60, "general_minutes": 420}
        api = FakeAPI()
        client = fb.Client(CFG, MemoryStore(tokens()), opener=api)
        out = fb.post_day(CFG, client, day, "Reviewed #12.", times)
        self.assertEqual([(c["kind"], c["duration"]) for c in out["created"]], [("standup", 3600), ("general", 25200)])
        self.assertEqual(fb.meeting_notes(CFG, day), {STANDUP, "Sprint planning"})
        # FreshBooks now lists both: the day is complete, and posting again creates nothing.
        api.existing = [{"note": "Sprint planning"}, {"note": "Reviewed #12."}]
        self.assertTrue(fb.day_complete(api.existing, fb.meeting_notes(CFG, day)))
        self.assertEqual(fb.post_day(CFG, client, day, "Reviewed #12.")["created"], [])
        # Only the General entry was deleted by hand: posting adds General, not a second Meetings entry.
        api.existing = [{"note": "Sprint planning"}]
        self.assertEqual([c["kind"] for c in fb.post_day(CFG, client, day, "Again")["created"]], ["general"])
        fb.undo_day(CFG, client, day)
        self.assertEqual(fb.load_state(), {})
        self.assertEqual(fb.meeting_notes(CFG, day), {STANDUP})

    def test_a_meetings_note_with_lines_is_recognized_however_freshbooks_breaks_them(self):
        day = date(2026, 12, 1)
        client = fb.Client(CFG, MemoryStore(tokens()), opener=FakeAPI())
        fb.post_day(CFG, client, day, "Work.", {"meeting_note": "Daily Standup\nRetro", "meeting_minutes": 60,
                                                "general_minutes": 420})
        existing = [{"note": "Daily Standup\r\nRetro "}, {"note": "Work."}]
        self.assertTrue(fb.day_complete(existing, fb.meeting_notes(CFG, day)))
        planned = fb.build_entries(CFG, day, "Work.")
        self.assertEqual(fb.pending_entries(planned, existing[:1], fb.meeting_notes(CFG, day))[0]["kind"], "general")

    def test_post_with_the_configured_note_keeps_no_extra_state(self):
        client = fb.Client(CFG, MemoryStore(tokens()), opener=FakeAPI())
        fb.post_day(CFG, client, date(2026, 12, 1), "Reviewed #12.",
                    {"meeting_note": STANDUP, "meeting_minutes": 60, "general_minutes": 420})
        self.assertNotIn(fb.MEETING_NOTES, fb.load_state())

    def test_zero_meetings_hours_are_remembered_for_the_day_and_undone(self):
        day, other = date(2026, 12, 1), date(2026, 12, 3)
        none = {"meeting_note": STANDUP, "meeting_minutes": 0, "general_minutes": 480}
        client = fb.Client(CFG, MemoryStore(tokens()), opener=FakeAPI())
        self.assertTrue(fb.needs_meeting(CFG, day))
        for d in (day, other):
            self.assertEqual([c["kind"] for c in fb.post_day(CFG, client, d, "Work.", none)["created"]], ["general"])
        self.assertEqual((fb.needs_meeting(CFG, day), fb.needs_meeting(CFG, other)), (False, False))
        fb.undo_day(CFG, client, day)
        self.assertEqual((fb.needs_meeting(CFG, day), fb.needs_meeting(CFG, other)), (True, False))
        # Posting the meeting after all forgets it too.
        fb.post_day(CFG, client, other, "Work.", dict(none, meeting_minutes=30))
        self.assertTrue(fb.needs_meeting(CFG, other))
        self.assertNotIn(fb.NO_MEETING, fb.load_state())

    def test_a_failed_post_without_a_meeting_is_offered_again(self):
        class Down(FakeAPI):
            def __call__(self, req, timeout=None):
                if req.get_method() == "POST" and "time_entries" in req.full_url:
                    raise urllib.error.HTTPError(req.full_url, 500, "down", {}, io.BytesIO(b"down"))
                return super().__call__(req, timeout)
        day = date(2026, 12, 1)
        client = fb.Client(CFG, MemoryStore(tokens()), opener=Down())
        with self.assertRaises(fb.FreshBooksError):
            fb.post_day(CFG, client, day, "Work.", {"meeting_minutes": 0, "general_minutes": 480})
        self.assertFalse(fb.day_complete([], fb.meeting_notes(CFG, day), fb.needs_meeting(CFG, day)))

    def test_post_skips_when_already_logged(self):
        api = FakeAPI(existing=[{"note": STANDUP}, {"note": "General work"}])
        out = json.loads(self.run_post(api))
        self.assertEqual(out["created"], [])
        self.assertEqual(sorted(out["skipped"]), ["general", "standup"])


if __name__ == "__main__":
    unittest.main()
