"""Tests for My Day. All use a temporary database - never the real one."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta

from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

TK = ZoneInfo("Asia/Kolkata")

import my_day.db as db_module
from my_day.db import (Database, DB_PATH, SETTINGS_PATH, local_now, now_str,
                       parse_date, occurrence_dates, reminder_fire_at)
from my_day.quick_add import parse
from my_day.reminders import run_checker, _check_briefs

REAL_SETTINGS_PATH = SETTINGS_PATH


def make_db():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    sfd, spath = tempfile.mkstemp(suffix=".json")
    os.close(sfd)
    os.unlink(spath)
    db_module.SETTINGS_PATH = spath
    return Database(path)


class FakeSender:
    """Captures notify-send calls; can be configured to fail."""

    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def __call__(self, title, body):
        self.calls.append((title, body))
        if self.fail:
            raise RuntimeError("notify-send: boom")
        return True, ""


class PathsTests(unittest.TestCase):
    def test_default_paths(self):
        self.assertEqual(
            DB_PATH,
            os.path.expanduser("~/.local/share/my-day/my-day.db"))
        self.assertEqual(
            SETTINGS_PATH,
            os.path.expanduser("~/.config/my-day/settings.json"))


class QuickAddTests(unittest.TestCase):
    def fixed(self, iso):
        return datetime.fromisoformat(iso).replace(tzinfo=TK)

    def test_call_tomorrow_reminder(self):
        r = parse("Call someone tomorrow 11 AM remind 10 min before",
                  now=self.fixed("2026-12-29 10:00:00"))
        self.assertTrue(r.ok, r.problems)
        self.assertEqual(r.task_type, "Call")
        self.assertEqual(r.call_person, "someone")
        self.assertEqual(r.due_date, date(2026, 12, 30))
        self.assertEqual(r.start_time, "11:00")
        self.assertEqual(r.reminder_mode, "10min")

    def test_pay_bill_important(self):
        r = parse("Pay bill today 6 PM important",
                  now=self.fixed("2026-12-29 10:00:00"))
        self.assertTrue(r.ok)
        self.assertEqual(r.task_type, "Task")
        self.assertEqual(r.due_date, date(2026, 12, 29))
        self.assertEqual(r.start_time, "18:00")
        self.assertTrue(r.important)

    def test_gym_daily(self):
        r = parse("Gym daily 7 AM", now=self.fixed("2026-12-29 10:00:00"))
        self.assertTrue(r.ok)
        self.assertEqual(r.repeat_mode, "daily")
        self.assertEqual(r.start_time, "07:00")
        self.assertEqual(r.due_date, date(2026, 12, 29))

    def test_team_meeting_friday(self):
        r = parse("Team meeting Friday 10:30 AM remind 1 hour before",
                  now=self.fixed("2026-12-29 10:00:00"))
        self.assertTrue(r.ok)
        # Only Call is auto-detected from the word "call"; "meeting" stays
        # in the title, type defaults to Task (user fixes it in the preview).
        self.assertEqual(r.task_type, "Task")
        self.assertEqual(r.title, "Team meeting")
        self.assertEqual(r.due_date.weekday(), 4)  # Friday
        self.assertEqual(r.start_time, "10:30")
        self.assertEqual(r.reminder_mode, "1hour")

    def test_no_date_task(self):
        r = parse("Buy milk", now=self.fixed("2026-12-29 10:00:00"))
        self.assertTrue(r.ok)
        self.assertEqual(r.title, "Buy milk")
        self.assertEqual(r.due_date, date(2026, 12, 29))
        self.assertIsNone(r.start_time)

    def test_bad_input_asks(self):
        r = parse("", now=self.fixed("2026-12-29 10:00:00"))
        self.assertFalse(r.ok)
        self.assertTrue(r.problems)
        r2 = parse("   ", now=self.fixed("2026-12-29 10:00:00"))
        self.assertFalse(r2.ok)


class RepeatTests(unittest.TestCase):
    def setUp(self):
        self.db = make_db()

    def tearDown(self):
        self.db.close()

    def _add(self, **kw):
        fields = dict(title="Task", notes="", due_date="2026-12-29",
                      start_time=None, priority="normal", important=0,
                      task_type="Task", call_person="", call_phone="",
                      repeat_mode="once", reminder_mode="none",
                      custom_minutes=0)
        fields.update(kw)
        return self.db.add_task(fields)

    def test_daily_complete_today_tomorrow_open(self):
        tid = self._add(repeat_mode="daily", start_time="09:00",
                        reminder_mode="none")
        today = date(2026, 12, 29)
        tom = date(2026, 12, 30)
        self.db.set_instance(tid, today, "done",
                             "2026-12-29 09:00:00")
        self.assertEqual(self.db.instance_status(tid, today), "done")
        self.assertEqual(self.db.instance_status(tid, tom), "pending")

    def test_weekday_absent_sat_sun(self):
        tid = self._add(repeat_mode="weekdays", start_time="09:00",
                        due_date="2026-12-25")  # a Friday
        mon = date(2026, 12, 28)   # Monday
        sat = date(2026, 1, 3)     # Saturday
        sun = date(2026, 1, 4)     # Sunday
        self.assertEqual(self.db.instance_status(tid, mon), "pending")
        self.assertIsNone(self.db.instance_status(tid, sat))
        self.assertIsNone(self.db.instance_status(tid, sun))

    def test_skip_one_day_keeps_series(self):
        tid = self._add(repeat_mode="daily", start_time="09:00")
        d1 = date(2026, 12, 29)
        d2 = date(2026, 12, 30)
        d3 = date(2026, 12, 31)
        self.db.set_instance(tid, d2, "skipped")
        self.assertEqual(self.db.instance_status(tid, d1), "pending")
        self.assertEqual(self.db.instance_status(tid, d2), "skipped")
        self.assertEqual(self.db.instance_status(tid, d3), "pending")


class CalendarTZTests(unittest.TestCase):
    """Asia/Kolkata grouping: 00:30 and 23:30 stay on their local date."""
    def setUp(self):
        self.db = make_db()

    def tearDown(self):
        self.db.close()

    def test_same_local_date_across_midnight(self):
        t1 = self.db.add_task(dict(title="Early", due_date="2026-12-29",
                                   start_time="00:30", priority="normal",
                                   important=0, task_type="Task",
                                   call_person="", call_phone="",
                                   repeat_mode="once", reminder_mode="none",
                                   custom_minutes=0))
        t2 = self.db.add_task(dict(title="Late", due_date="2026-12-29",
                                   start_time="23:30", priority="normal",
                                   important=0, task_type="Task",
                                   call_person="", call_phone="",
                                   repeat_mode="once", reminder_mode="none",
                                   custom_minutes=0))
        d = date(2026, 12, 29)
        tasks = self.db.tasks_for_date(d)
        titles = [t["title"] for t in tasks]
        self.assertIn("Early", titles)
        self.assertIn("Late", titles)
        self.assertEqual(self.db.instance_status(t1, d), "pending")
        self.assertEqual(self.db.instance_status(t2, d), "pending")
        self.assertIsNone(self.db.instance_status(t1, date(2026, 12, 28)))
        self.assertIsNone(self.db.instance_status(t2, date(2026, 12, 30)))

    def test_open_task_count_and_completion_mark(self):
        tid = self.db.add_task(dict(title="X", due_date="2026-12-29",
                                    start_time=None, priority="normal",
                                    important=0, task_type="Task",
                                    call_person="", call_phone="",
                                    repeat_mode="once", reminder_mode="none",
                                    custom_minutes=0))
        d = date(2026, 12, 29)
        self.assertEqual(self.db.open_task_count(d), 1)
        self.assertFalse(self.db.date_fully_completed(d))
        self.db.set_instance(tid, d, "done", "2026-12-29 20:00:00")
        self.assertEqual(self.db.open_task_count(d), 0)
        self.assertTrue(self.db.date_fully_completed(d))


class ReminderCheckerTests(unittest.TestCase):
    def setUp(self):
        self.db = make_db()
        self.sender = FakeSender()
        # Briefs off so real clock time (>= 08:00) doesn't fire briefs here.
        self.db.update_settings({"notifications_on": True,
                                 "morning_brief": {"on": False},
                                 "evening_brief": {"on": False}})

    def tearDown(self):
        self.db.close()

    def _add_due_reminder(self, title, due="2026-12-29", start="07:00",
                          minutes_ago=2, important=0):
        fields = dict(title=title, notes="", due_date=due,
                      start_time=start, priority="normal", important=important,
                      task_type="Task", call_person="", call_phone="",
                      repeat_mode="once", reminder_mode="none",
                      custom_minutes=0)
        tid = self.db.add_task(fields)
        fire = (local_now() - timedelta(minutes=minutes_ago)).strftime(
            "%Y-%m-%d %H:%M:%S")
        self.db.conn.execute(
            "INSERT INTO reminder_schedule (task_id, occurrence_date, fire_at, kind, fired)"
            " VALUES (?, ?, ?, 'reminder', 0)",
            (tid, due, fire))
        self.db.conn.commit()
        return tid

    def test_due_fires_once(self):
        tid = self._add_due_reminder("Wake up")
        res = run_checker(send_notification=self.sender, db_path=self.db.path)
        sent = [r for r in res if r["status"] == "Sent"]
        self.assertEqual(len(sent), 1)
        self.assertEqual(self.sender.calls[0][0], "Wake up")

    def test_second_run_dedupes(self):
        tid = self._add_due_reminder("Wake up")
        run_checker(send_notification=self.sender, db_path=self.db.path)
        self.sender.calls.clear()
        res = run_checker(send_notification=self.sender, db_path=self.db.path)
        self.assertEqual([r for r in res if r["status"] == "Sent"], [])
        self.assertEqual(self.sender.calls, [])

    def test_snooze_refires(self):
        tid = self._add_due_reminder("Wake up")
        run_checker(send_notification=self.sender, db_path=self.db.path)
        self.sender.calls.clear()
        # Snooze row not yet due
        self.db.insert_schedule(tid, "2026-12-29",
                                (local_now() + timedelta(minutes=5))
                                .strftime("%Y-%m-%d %H:%M:%S"),
                                kind="snooze")
        run_checker(send_notification=self.sender, db_path=self.db.path)
        self.assertEqual(self.sender.calls, [])
        # Snooze time arrives -> it fires again
        self.db.conn.execute(
            "UPDATE reminder_schedule SET fire_at=? WHERE kind='snooze'",
            ((local_now() - timedelta(minutes=1))
             .strftime("%Y-%m-%d %H:%M:%S"),))
        self.db.conn.commit()
        self.sender.calls.clear()
        run_checker(send_notification=self.sender, db_path=self.db.path)
        self.assertEqual(len(self.sender.calls), 1)

    def test_important_repeats_after_10_min(self):
        tid = self._add_due_reminder("Important call", important=1)
        run_checker(send_notification=self.sender, db_path=self.db.path)
        self.assertEqual(len(self.sender.calls), 1)
        # A repeat row should have been scheduled 10 minutes later
        rows = self.db.conn.execute(
            "SELECT fire_at FROM reminder_schedule WHERE task_id=? AND fired=0",
            (tid,)).fetchall()
        self.assertTrue(any(
            datetime.strptime(r["fire_at"], "%Y-%m-%d %H:%M:%S")
            > local_now().replace(tzinfo=None)
            for r in rows), "no repeat row scheduled")
        # Make that repeat row overdue and run again -> fires again
        self.db.conn.execute(
            "UPDATE reminder_schedule SET fire_at=? WHERE task_id=? AND fired=0",
            ((local_now() - timedelta(minutes=1)).strftime("%Y-%m-%d %H:%M:%S"),
             tid))
        self.db.conn.commit()
        self.sender.calls.clear()
        run_checker(send_notification=self.sender, db_path=self.db.path)
        self.assertEqual(len(self.sender.calls), 1)

    def test_done_never_fires(self):
        tid = self._add_due_reminder("Wake up")
        self.db.set_instance(tid, date(2026, 12, 29), "done",
                             "2026-12-29 06:00:00")
        run_checker(send_notification=self.sender, db_path=self.db.path)
        self.assertEqual(self.sender.calls, [])
        run_checker(send_notification=self.sender, db_path=self.db.path)
        self.assertEqual(self.sender.calls, [])

    def test_notifications_off_records_skipped(self):
        self.db.update_settings({"notifications_on": False})
        tid = self._add_due_reminder("Wake up")
        res = run_checker(send_notification=self.sender, db_path=self.db.path)
        self.assertEqual(self.sender.calls, [])
        skipped = [r for r in res if r["status"] == "Skipped"]
        self.assertEqual(len(skipped), 1)
        self.assertEqual(skipped[0]["reason"], "notifications disabled")
        hist = self.db.history(5)
        self.assertEqual(hist[0]["status"], "Skipped")
        self.assertEqual(hist[0]["reason"], "notifications disabled")
        # Row remains unconsumed: turning ON fires it exactly once
        self.db.update_settings({"notifications_on": True})
        self.sender.calls.clear()
        run_checker(send_notification=self.sender, db_path=self.db.path)
        self.assertEqual(len(self.sender.calls), 1)
        self.assertEqual(self.sender.calls[0][0], "Wake up")

    def test_notify_send_failure_records_failed(self):
        self.sender.fail = True
        tid = self._add_due_reminder("Wake up")
        run_checker(send_notification=self.sender, db_path=self.db.path)
        self.assertEqual(self.sender.calls, [("Wake up", "07:00")])
        hist = self.db.history(5)
        self.assertEqual(hist[0]["status"], "Failed")
        self.assertIn("boom", hist[0]["reason"])

    def test_call_task_body(self):
        fields = dict(title="Call Mom", due_date="2026-12-29",
                      start_time="11:00", priority="normal", important=0,
                      task_type="Call", call_person="Mom",
                      call_phone="+1234567890", repeat_mode="once",
                      reminder_mode="none", custom_minutes=0)
        tid = self.db.add_task(fields)
        fire = (local_now() - timedelta(minutes=2)).strftime(
            "%Y-%m-%d %H:%M:%S")
        self.db.conn.execute(
            "INSERT INTO reminder_schedule (task_id, occurrence_date, fire_at, kind, fired)"
            " VALUES (?, ?, ?, 'reminder', 0)", (tid, "2026-12-29", fire))
        self.db.conn.commit()
        run_checker(send_notification=self.sender, db_path=self.db.path)
        self.assertEqual(self.sender.calls[0], ("Call Mom", "Call Mom"))


class BriefTests(unittest.TestCase):
    def setUp(self):
        self.db = make_db()
        self.sender = FakeSender()

    def tearDown(self):
        self.db.close()

    def test_morning_brief_once_per_day(self):
        now = datetime(2026, 12, 29, 8, 0, tzinfo=TK)
        self.db.update_settings({"morning_brief": {"on": True, "time": "08:00"}})
        _check_briefs(self.db, now, self.db.load_settings(), self.sender)
        self.assertEqual(len(self.sender.calls), 1)
        _check_briefs(self.db, now + timedelta(hours=1),
                      self.db.load_settings(), self.sender)
        self.assertEqual(len(self.sender.calls), 1)

    def test_missed_brief_shows_once_on_first_login(self):
        now = datetime(2026, 12, 29, 9, 0, tzinfo=TK)
        self.db.set_brief_state("morning", "2026-12-28")
        self.db.update_settings({"morning_brief": {"on": True, "time": "08:00"}})
        _check_briefs(self.db, now, self.db.load_settings(), self.sender)
        self.assertEqual(len(self.sender.calls), 1)
        _check_briefs(self.db, now + timedelta(minutes=5),
                      self.db.load_settings(), self.sender)
        self.assertEqual(len(self.sender.calls), 1)

    def test_brief_off_does_not_fire(self):
        now = datetime(2026, 12, 29, 8, 0, tzinfo=TK)
        self.db.update_settings({"morning_brief": {"on": False, "time": "08:00"}})
        _check_briefs(self.db, now, self.db.load_settings(), self.sender)
        self.assertEqual(self.sender.calls, [])


class PendingMoveTests(unittest.TestCase):
    def setUp(self):
        self.db = make_db()
        self.sender = FakeSender()

    def tearDown(self):
        self.db.close()

    def test_move_only_on_choice(self):
        tid = self.db.add_task(dict(title="Old task", due_date="2026-12-28",
                                    start_time="09:00", priority="normal",
                                    important=0, task_type="Task",
                                    call_person="", call_phone="",
                                    repeat_mode="once", reminder_mode="none",
                                    custom_minutes=0))
        pending = self.db.overdue_pending()
        self.assertEqual(len(pending), 1)
        # User chooses Move to today
        self.db.set_instance(tid, date(2026, 12, 28), "skipped")
        self.db.set_instance(tid, date(2026, 12, 29), "pending")
        self.assertEqual(self.db.instance_status(tid, date(2026, 12, 28)),
                         "skipped")
        self.assertEqual(self.db.instance_status(tid, date(2026, 12, 29)),
                         "pending")
        # Nothing auto-moves: a checker run doesn't touch instances
        before = self.db.instance_status(tid, date(2026, 12, 29))
        run_checker(send_notification=self.sender, db_path=self.db.path)
        self.assertEqual(self.db.instance_status(tid, date(2026, 12, 29)),
                         before)


class TemplateTests(unittest.TestCase):
    def setUp(self):
        self.db = make_db()

    def tearDown(self):
        self.db.close()

    def test_apply_twice_no_duplicate(self):
        from my_day.templates import add_template, apply_template
        add_template(self.db, "Workday", __import__("json").dumps([
            {"title": "Standup", "start_time": "09:00",
             "repeat_mode": "once", "reminder_mode": "none",
             "task_type": "Meeting", "offset_days": 0}]))
        today = date.today()
        r1 = apply_template(self.db, self.db.list_templates()[0], today)
        self.assertEqual(r1["applied"], 1)
        r2 = apply_template(self.db, self.db.list_templates()[0], today)
        self.assertEqual(r2["applied"], 0)
        self.assertEqual(r2["skipped"], ["Standup"])


class SettingsMergeTests(unittest.TestCase):
    def setUp(self):
        self.db = make_db()

    def tearDown(self):
        self.db.close()

    def test_partial_save_merges(self):
        self.db.update_settings({"notifications_on": False})
        s = self.db.load_settings()
        self.assertFalse(s["notifications_on"])
        self.assertIn("morning_brief", s)
        self.db.update_settings({"morning_brief": {"on": False}})
        s = self.db.load_settings()
        self.assertFalse(s["notifications_on"])
        self.assertFalse(s["morning_brief"]["on"])
        self.assertEqual(s["evening_brief"]["on"], True)


if __name__ == "__main__":
    unittest.main()
