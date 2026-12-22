import io
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import freshbooks as fb  # noqa: E402
import notes  # noqa: E402
import timesheet  # noqa: E402
import ts_config  # noqa: E402
from test_freshbooks import CFG, STANDUP, FakeAPI, MemoryStore, tokens  # noqa: E402

WED = date(2026, 12, 2)
SAT = date(2026, 12, 5)
NOTE = "Tickets: PROJ-1 fix\nPR reviews: #2"


class FlowBase(unittest.TestCase):
    """Fixtures only; no tests here so subclasses in other files don't re-run them."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        for name, value in (("CONFIG_DIR", d), ("LOCK_FILE", d / "lock"), ("STATE_FILE", d / "state.json")):
            p = mock.patch.object(fb, name, value)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(ts_config, "CONFIG_DIR", d)  # style.md, adjustments.jsonl
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)
        self.cfg = dict(CFG, TIMESHEET_HOLIDAYS=str(d / "none.txt"), TIMESHEET_LOG=str(d / "log.txt"),
                        BACKFILL_DAYS="0")
        self.api = FakeAPI()
        self.generated, self.asked, self.notes = [], [], []
        self.answers = []
        self.gen_result = {"note": NOTE, "skip": False, "reason": ""}
        stderr = mock.patch("sys.stderr", new=io.StringIO())
        stderr.start()
        self.addCleanup(stderr.stop)

    def flow(self):
        def generate(cfg, day):
            self.generated.append(day)
            return dict(self.gen_result)

        def ask(day, note, cfg):
            self.asked.append((day, note))
            answer = self.answers.pop(0)
            return answer if len(answer) == 3 else (*answer, None)  # (action, note[, times])

        return timesheet.Flow(self.cfg, client=fb.Client(self.cfg, MemoryStore(tokens()), opener=self.api),
                              generate=generate, ask=ask, notify=self.notes.append)

    def posts(self):
        return [r[2]["time_entry"] for r in self.api.requests if r[0] == "POST" and "time_entries" in r[1]]


class FlowTest(FlowBase):
    def test_publish_posts_edited_note_and_clears_pending(self):
        self.answers = [("publish", "Tickets: PROJ-1 fix (edited)")]
        self.assertEqual(self.flow().process_day(WED, "run"), "publish")
        self.assertEqual([p["note"] for p in self.posts()], [STANDUP, "Tickets: PROJ-1 fix (edited)"])
        self.assertIsNone(timesheet.load_pending(WED))
        self.assertIn("logged", self.notes[-1])

    def test_publish_uses_the_meetings_note_and_hours_from_the_window(self):
        times = {"meeting_note": "Sprint planning", "meeting_minutes": 90, "general_minutes": 360}
        self.answers = [("publish", NOTE, times)]
        self.assertEqual(self.flow().process_day(WED, "run"), "publish")
        self.assertEqual([(p["note"], p["duration"]) for p in self.posts()],
                         [("Sprint planning", 5400), (NOTE, 21600)])
        # FreshBooks now lists them under the new Meetings note: the next run sees the day as logged.
        self.api.existing = [{"note": "Sprint planning"}, {"note": NOTE}]
        self.assertEqual(self.flow().process_day(WED, "run"), "complete")

    def test_zero_meetings_hours_on_a_meeting_day_are_not_offered_again(self):
        self.answers = [("publish", NOTE, {"meeting_note": STANDUP, "meeting_minutes": 0, "general_minutes": 480})]
        self.assertEqual(self.flow().process_day(WED, "run"), "publish")
        self.assertEqual([(p["note"], p["duration"]) for p in self.posts()], [(NOTE, 28800)])
        self.api.existing = [{"note": NOTE}]
        self.assertEqual(self.flow().process_day(WED, "run"), "complete")

    def test_standup_days(self):
        self.cfg["STANDUP_DAYS"] = "Tue,Thu"
        self.answers = [("publish", NOTE)]
        self.assertEqual(self.flow().process_day(WED, "run"), "publish")
        self.assertEqual([(p["note"], p["duration"]) for p in self.posts()], [(NOTE, 28800)])
        # A day logged by hand with only General is complete on Wednesday but not on Thursday.
        self.api.existing = [{"note": "logged by hand"}]
        self.assertEqual(self.flow().process_day(date(2026, 12, 9), "run"), "complete")
        self.answers = [("publish", NOTE)]
        self.assertEqual(self.flow().process_day(date(2026, 12, 3), "run"), "publish")
        self.assertEqual(self.posts()[-1]["note"], STANDUP)

    def test_wrong_standup_days_stop_before_drafting(self):
        self.cfg["STANDUP_DAYS"] = "Teu"
        with self.assertRaisesRegex(ts_config.ConfigError, "'Teu'"):
            self.flow().process_day(WED, "run")
        self.assertEqual((self.generated, self.asked, self.posts()), ([], [], []))

    def test_later_keeps_pending_and_reuses_it_without_regenerating(self):
        self.answers = [("later", NOTE + "\nResearch: x"), ("publish", NOTE + "\nResearch: x")]
        flow = self.flow()
        self.assertEqual(flow.process_day(WED, "run"), "later")
        self.assertEqual(self.posts(), [])
        self.assertEqual(timesheet.load_pending(WED), NOTE + "\nResearch: x")
        self.assertEqual(timesheet.list_pending(), [WED])
        self.assertEqual(flow.process_day(WED, "confirm"), "publish")
        self.assertEqual(len(self.generated), 1)
        self.assertEqual(self.asked[1][1], NOTE + "\nResearch: x")

    def test_skip_is_remembered(self):
        self.answers = [("skip", NOTE)]
        flow = self.flow()
        self.assertEqual(flow.process_day(WED, "run"), "skip")
        self.assertEqual(flow.process_day(WED, "run"), "skipped-before")
        self.assertEqual(len(self.asked), 1)
        self.assertEqual(self.posts(), [])

    def test_complete_day_is_not_regenerated(self):
        self.api.existing = [{"note": STANDUP}, {"note": "manual"}]
        self.assertEqual(self.flow().process_day(WED, "run"), "complete")
        self.assertEqual(self.generated, [])

    def test_weekend_and_no_work(self):
        flow = self.flow()
        self.assertEqual(flow.process_day(SAT, "run"), "off")
        self.gen_result = {"note": "", "skip": True, "reason": "no work sessions"}
        self.assertEqual(flow.process_day(WED, "run"), "no-work")
        self.assertEqual(self.asked, [])
        self.assertIn("no work", self.notes[-1])

    def test_confirm_without_draft_does_nothing(self):
        self.assertEqual(self.flow().process_day(WED, "confirm"), "no-draft")
        self.assertEqual(self.generated, [])

    def test_draft_never_asks_or_posts(self):
        with mock.patch("sys.stdout", new=io.StringIO()) as out:
            self.assertEqual(self.flow().process_day(WED, "draft"), "draft")
        self.assertIn('"dry_run": true', out.getvalue())
        self.assertEqual((self.asked, self.posts()), ([], []))
        self.assertEqual(self.api.requests, [])

    def test_run_backfills_previous_days_oldest_first(self):
        self.cfg["BACKFILL_DAYS"] = "2"
        self.answers = [("later", NOTE)] * 3
        self.flow().run(datetime(2026, 12, 2, 17, 30))
        self.assertEqual([d for d, _ in self.asked], ["2026-11-30", "2026-12-01", "2026-12-02"])

    def test_catch_up_run_before_schedule_time_leaves_today_alone(self):
        self.cfg.update(BACKFILL_DAYS="1", SCHEDULE_TIME="17:30")
        self.answers = [("later", NOTE)]
        self.flow().run(datetime(2026, 12, 2, 8, 15))  # machine was off yesterday at 17:30
        self.assertEqual([d for d, _ in self.asked], ["2026-12-01"])
        self.assertIsNone(timesheet.load_pending(WED))


class EditsTest(FlowBase):
    EDITED = "Tickets: PROJ-1 fix with retries\nPR reviews: #2 (auth)"

    def test_later_keeps_edits_and_shows_them_next_time(self):
        self.answers = [("later", self.EDITED)]
        self.assertEqual(self.flow().process_day(WED, "run"), "later")
        self.assertEqual(timesheet.load_pending(WED), self.EDITED)
        self.answers = [("later", self.EDITED)]
        self.flow().process_day(WED, "run")
        self.assertEqual(self.asked[-1], ("2026-12-02", self.EDITED))
        self.assertEqual(self.generated, [WED])  # the edited draft is reused, not regenerated

    def test_published_edits_become_corrections_for_future_notes(self):
        self.answers = [("later", self.EDITED)]
        self.flow().process_day(WED, "run")
        self.answers = [("publish", self.EDITED)]
        self.flow().process_day(WED, "confirm")
        self.assertEqual([(a["ai"], a["final"]) for a in notes.load_adjustments()], [(NOTE, self.EDITED)])
        text = notes.instructions(self.cfg)
        self.assertIn("recent corrections", text)
        self.assertIn(f"Drafted:\n{NOTE}\n\nPublished:\n{self.EDITED}", text)
        self.assertFalse(timesheet.original_path(WED).exists())

    def test_unchanged_or_disabled_learning_records_nothing(self):
        self.answers = [("publish", NOTE)]
        self.flow().process_day(WED, "run")
        self.assertEqual(notes.load_adjustments(), [])
        self.cfg["TIMESHEET_LEARN"] = "false"
        self.answers = [("publish", self.EDITED)]
        self.flow().process_day(date(2026, 12, 3), "run")
        self.assertEqual(notes.load_adjustments(), [])
        self.assertNotIn("recent corrections", notes.instructions(self.cfg))

    def test_only_recent_corrections_reach_the_prompt(self):
        for i in range(5):
            notes.record_adjustment(self.cfg, f"2026-11-2{i}", f"Tickets: draft {i}", f"Tickets: mine {i}")
        self.cfg["TIMESHEET_LEARN_EXAMPLES"] = "2"
        text = notes.instructions(self.cfg)
        self.assertLess(text.index("mine 4"), text.index("mine 3"))
        self.assertNotIn("mine 2", text)

    def test_save_draft_from_claude_code(self):
        timesheet.mark_skipped(WED)
        timesheet.save_draft(WED, self.EDITED, original=NOTE)
        self.assertFalse(timesheet.is_skipped(WED))
        self.assertEqual((timesheet.load_pending(WED), timesheet.load_original(WED)), (self.EDITED, NOTE))
        timesheet.save_draft(WED, "Tickets: second pass")  # keeps the first drafted version
        self.assertEqual(timesheet.load_original(WED), NOTE)
        self.answers = [("publish", "Tickets: second pass")]
        self.flow().process_day(WED, "confirm")
        self.assertEqual(notes.load_adjustments()[-1]["ai"], NOTE)
        with self.assertRaises(timesheet.FlowError):
            timesheet.save_draft(WED, "   ")


class HoursReportTest(FlowBase):
    def test_statuses(self):
        def entry(day, hours):
            from datetime import datetime
            started = datetime(2026, 11, int(day[-2:]), 10).astimezone()
            return {"started_at": fb.utc_iso(started), "duration": int(hours * 3600)}
        self.api.existing = [entry("2026-11-23", 0.5), entry("2026-11-23", 7.5), entry("2026-11-24", 0.5)]
        client = fb.Client(self.cfg, MemoryStore(tokens()), opener=self.api)
        rows = fb.hours_report(self.cfg, client, date(2026, 11, 23), date(2026, 11, 29), today=date(2026, 11, 26))
        self.assertEqual([r["status"] for r in rows],
                         ["ok", "partial", "missing", "missing", "future", "off", "off"])
        self.assertEqual(rows[0]["hours"], 8.0)
        self.assertIn("needs attention: 2026-11-24, 2026-11-25, 2026-11-26", fb.format_hours(rows))


if __name__ == "__main__":
    unittest.main()
