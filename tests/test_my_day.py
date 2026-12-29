"""Automated test suite for My Day (strictly uses temporary databases, never live user DB)."""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from my_day.constants import (
    PRIORITY_HIGH,
    REMINDER_10M,
    REMINDER_1D,
    REMINDER_1H,
    REMINDER_AT_START,
    REMINDER_NONE,
    REPEAT_DAILY,
    REPEAT_ONCE,
    REPEAT_WEEKDAYS,
    TYPE_CALL,
    TYPE_MEETING,
    TYPE_TASK,
)
from my_day.db import Database
from my_day.notify import NotifyResult
from my_day.quick_add import format_reminder_preview, parse_quick_add
from my_day.reminders import (
    dismiss_reminder,
    run_reminder_check,
    snooze_reminder,
)
from my_day.settings import SettingsStore
from my_day.timeutil import LOCAL_TZ, date_for_dt


class TempEnvMixin:
    """Provides isolated temporary DB and config paths for every test."""

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmpdir.name)
        self.db_path = self.tmp_path / "my-day.db"
        self.config_dir = self.tmp_path / "config"
        self.settings_path = self.config_dir / "settings.json"
        self.db = Database(self.db_path)
        self.settings = SettingsStore(self.settings_path)

    def tearDown(self) -> None:
        self._tmpdir.cleanup()


class QuickAddTests(unittest.TestCase):
    def setUp(self) -> None:
        # Tuesday 2026-12-29 10:59 Asia/Kolkata
        self.now = datetime(2026, 12, 29, 10, 59, tzinfo=LOCAL_TZ)

    def test_four_required_examples(self) -> None:
        r1 = parse_quick_add("Call someone tomorrow 11 AM remind 10 min before", now=self.now)
        self.assertTrue(r1.ok)
        self.assertFalse(r1.needs_clarification)
        self.assertEqual(r1.title, "Call someone")
        self.assertEqual(r1.due_date, "2026-12-30")
        self.assertEqual(r1.start_time, "11:00")
        self.assertEqual(r1.task_type, TYPE_CALL)
        self.assertEqual(r1.call_person, "someone")
        self.assertEqual(r1.reminder_mode, REMINDER_10M)
        self.assertIn("10:50", r1.preview_reminder_time or "")
        self.assertIn("10:50", format_reminder_preview(r1))

        r2 = parse_quick_add("Pay bill today 6 PM important", now=self.now)
        self.assertTrue(r2.ok)
        self.assertEqual(r2.title, "Pay bill")
        self.assertEqual(r2.due_date, "2026-12-29")
        self.assertEqual(r2.start_time, "18:00")
        self.assertTrue(r2.important)
        self.assertEqual(r2.task_type, TYPE_TASK)

        r3 = parse_quick_add("Gym daily 7 AM", now=self.now)
        self.assertTrue(r3.ok)
        self.assertEqual(r3.title, "Gym")
        self.assertEqual(r3.due_date, "2026-12-29")
        self.assertEqual(r3.start_time, "07:00")
        self.assertEqual(r3.repeat_mode, REPEAT_DAILY)

        r4 = parse_quick_add("Team meeting Friday 10:30 AM remind 1 hour before", now=self.now)
        self.assertTrue(r4.ok)
        self.assertEqual(r4.title, "Team meeting")
        self.assertEqual(r4.due_date, "2027-01-01")  # Next Friday after Tue Dec 29 2026
        self.assertEqual(r4.start_time, "10:30")
        self.assertEqual(r4.task_type, TYPE_MEETING)
        self.assertEqual(r4.reminder_mode, REMINDER_1H)
        self.assertIn("09:30", r4.preview_reminder_time or "")

    def test_no_date_task_defaults_with_notice(self) -> None:
        r = parse_quick_add("Buy milk", now=self.now)
        self.assertTrue(r.ok)
        self.assertFalse(r.needs_clarification)
        self.assertEqual(r.title, "Buy milk")
        self.assertEqual(r.due_date, "2026-12-29")
        self.assertIsNone(r.start_time)
        self.assertFalse(r.explicit_date)
        self.assertTrue(len(r.warnings) >= 1)

    def test_bad_inputs_ask_instead_of_guessing(self) -> None:
        bad_inputs = [
            "",
            "   ",
            "???",
            "tomorrow 11 AM important",
            "Call someone 25:99",
            "Meeting 14:00 PM",
            "Call someone at 10",
            "Pay bill 2026-02-30 11 AM",
            "Call someone tomorrow remind 10 min before",
            "Pay bill today tomorrow 6 PM",
            "Pay bill today 6 PM remind someday",
        ]
        for text in bad_inputs:
            with self.subTest(text=text):
                res = parse_quick_add(text, now=self.now)
                self.assertFalse(res.ok, f"Expected bad input {text!r} not to be ok")
                self.assertTrue(res.needs_clarification)
                self.assertTrue(len(res.questions) > 0)

    def test_24h_time_and_explicit_date(self) -> None:
        r = parse_quick_add("Dentist 2027-01-05 14:30", now=self.now)
        self.assertTrue(r.ok)
        self.assertEqual(r.due_date, "2027-01-05")
        self.assertEqual(r.start_time, "14:30")


class RecurrenceAndCalendarTests(TempEnvMixin, unittest.TestCase):
    def test_daily_complete_today_leaves_tomorrow_open(self) -> None:
        today = date(2026, 12, 29)
        tomorrow = today + timedelta(days=1)
        task = self.db.create_task(
            title="Gym",
            due_date=today,
            start_time="07:00",
            repeat_mode=REPEAT_DAILY,
        )

        self.db.set_occurrence_done(task.id, today, done=True, now=datetime(2026, 12, 29, 7, 45, tzinfo=LOCAL_TZ))

        today_occs = self.db.get_tasks_for_date(today)
        tmrw_occs = self.db.get_tasks_for_date(tomorrow)
        self.assertEqual(len(today_occs), 1)
        self.assertTrue(today_occs[0].is_done)
        self.assertEqual(len(tmrw_occs), 1)
        self.assertTrue(tmrw_occs[0].is_open)

        # Unticking undoes completion cleanly
        self.db.set_occurrence_done(task.id, today, done=False)
        self.assertTrue(self.db.get_tasks_for_date(today)[0].is_open)

    def test_weekday_task_absent_on_saturday_and_sunday(self) -> None:
        # 2026-12-28 is Monday
        self.db.create_task(
            title="Standup",
            due_date="2026-12-28",
            start_time="09:30",
            repeat_mode=REPEAT_WEEKDAYS,
        )
        # Mon-Fri (Dec 28..Jan 1) present; Sat Jan 2 & Sun Jan 3 absent; Mon Jan 4 present
        for offset in range(0, 5):
            d = date(2026, 12, 28) + timedelta(days=offset)
            self.assertEqual(len(self.db.get_tasks_for_date(d)), 1, f"Expected present on {d}")
        self.assertEqual(len(self.db.get_tasks_for_date(date(2027, 1, 2))), 0)  # Saturday
        self.assertEqual(len(self.db.get_tasks_for_date(date(2027, 1, 3))), 0)  # Sunday
        self.assertEqual(len(self.db.get_tasks_for_date(date(2027, 1, 4))), 1)  # Monday

    def test_skip_one_day_keeps_series(self) -> None:
        task = self.db.create_task(
            title="Read",
            due_date="2026-12-29",
            repeat_mode=REPEAT_DAILY,
        )
        self.db.skip_occurrence(task.id, "2026-12-29")

        dec29 = self.db.get_tasks_for_date("2026-12-29")
        dec30 = self.db.get_tasks_for_date("2026-12-30")
        self.assertEqual(len(dec29), 1)
        self.assertTrue(dec29[0].is_skipped)
        self.assertEqual(len(dec30), 1)
        self.assertTrue(dec30[0].is_open)

    def test_calendar_grouping_asia_kolkata_no_utc_shift(self) -> None:
        dt_early = datetime(2026, 12, 29, 0, 30, tzinfo=LOCAL_TZ)
        dt_late = datetime(2026, 12, 29, 23, 30, tzinfo=LOCAL_TZ)
        self.assertEqual(date_for_dt(dt_early).isoformat(), "2026-12-29")
        self.assertEqual(date_for_dt(dt_late).isoformat(), "2026-12-29")

        t1 = self.db.create_task(title="Early check", due_date=date_for_dt(dt_early), start_time="00:30")
        t2 = self.db.create_task(title="Late check", due_date=date_for_dt(dt_late), start_time="23:30")

        summary = self.db.get_month_summary(2026, 12)
        self.assertEqual(summary["2026-12-29"], {"open": 2, "done": 0})
        self.assertEqual(summary["2026-12-28"], {"open": 0, "done": 0})

        self.db.set_occurrence_done(t1.id, "2026-12-29", done=True, now=dt_early)
        self.db.set_occurrence_done(t2.id, "2026-12-29", done=True, now=dt_late)
        summary_after = self.db.get_month_summary(2026, 12)
        self.assertEqual(summary_after["2026-12-29"], {"open": 0, "done": 2})


class ReminderCheckerTests(TempEnvMixin, unittest.TestCase):
    def setUp(self) -> None:
        super().setUp()
        # Disable morning/evening briefs in isolated reminder tests unless testing briefs
        self.settings.save_full(
            {
                "notifications_on": True,
                "morning_brief": {"on": False, "time": "08:00"},
                "evening_brief": {"on": False, "time": "20:30"},
            }
        )

    def test_due_fires_once_and_second_run_dedupes(self) -> None:
        calls: list[tuple[str, str, str]] = []

        def fake_sender(title: str, body: str, **kwargs) -> NotifyResult:
            calls.append((title, body, kwargs.get("urgency", "normal")))
            return NotifyResult(True)

        self.db.create_task(
            title="Call Alex",
            due_date="2026-12-29",
            start_time="11:00",
            task_type=TYPE_CALL,
            call_person="Alex",
            reminder_mode=REMINDER_10M,
        )

        # At 10:49 -> not due yet
        s0 = run_reminder_check(
            self.db,
            self.settings,
            now=datetime(2026, 12, 29, 10, 49, tzinfo=LOCAL_TZ),
            sender=fake_sender,
        )
        self.assertEqual(s0.sent, 0)
        self.assertEqual(len(calls), 0)

        # At 10:50 -> fires once with "Call Alex" in body
        s1 = run_reminder_check(
            self.db,
            self.settings,
            now=datetime(2026, 12, 29, 10, 50, tzinfo=LOCAL_TZ),
            sender=fake_sender,
        )
        self.assertEqual(s1.sent, 1)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], "Call Alex")
        self.assertIn("Call Alex", calls[0][1])

        # Second run in same minute -> deduped
        s2 = run_reminder_check(
            self.db,
            self.settings,
            now=datetime(2026, 12, 29, 10, 50, 30, tzinfo=LOCAL_TZ),
            sender=fake_sender,
        )
        self.assertEqual(s2.sent, 0)
        self.assertEqual(len(calls), 1)

    def test_snooze_refires_without_altering_task_date_time(self) -> None:
        sent_titles: list[str] = []

        def fake_sender(title: str, body: str, **kwargs) -> NotifyResult:
            sent_titles.append(title)
            return NotifyResult(True)

        task = self.db.create_task(
            title="Submit report",
            due_date="2026-12-29",
            start_time="11:00",
            reminder_mode=REMINDER_AT_START,
        )
        t0 = datetime(2026, 12, 29, 11, 0, tzinfo=LOCAL_TZ)
        run_reminder_check(self.db, self.settings, now=t0, sender=fake_sender)
        self.assertEqual(len(sent_titles), 1)

        # Snooze 10 minutes at 11:01 -> fire_at becomes 11:11, task start_time stays 11:00
        snooze_reminder(self.db, task.id, "2026-12-29", "10m", now=datetime(2026, 12, 29, 11, 1, tzinfo=LOCAL_TZ))
        unchanged = self.db.get_task(task.id)
        assert unchanged is not None
        self.assertEqual(unchanged.due_date, "2026-12-29")
        self.assertEqual(unchanged.start_time, "11:00")

        # 11:10 -> not yet due
        run_reminder_check(self.db, self.settings, now=datetime(2026, 12, 29, 11, 10, tzinfo=LOCAL_TZ), sender=fake_sender)
        self.assertEqual(len(sent_titles), 1)

        # 11:11 -> re-fires once
        run_reminder_check(self.db, self.settings, now=datetime(2026, 12, 29, 11, 11, tzinfo=LOCAL_TZ), sender=fake_sender)
        self.assertEqual(len(sent_titles), 2)

    def test_important_repeats_every_10_min_until_done_or_dismissed(self) -> None:
        sent_count = 0

        def fake_sender(title: str, body: str, **kwargs) -> NotifyResult:
            nonlocal sent_count
            sent_count += 1
            return NotifyResult(True)

        task = self.db.create_task(
            title="Take medicine",
            due_date="2026-12-29",
            start_time="10:00",
            important=True,
            reminder_mode=REMINDER_AT_START,
        )
        run_reminder_check(self.db, self.settings, now=datetime(2026, 12, 29, 10, 0, tzinfo=LOCAL_TZ), sender=fake_sender)
        self.assertEqual(sent_count, 1)

        # 9 min later -> no repeat yet
        run_reminder_check(self.db, self.settings, now=datetime(2026, 12, 29, 10, 9, tzinfo=LOCAL_TZ), sender=fake_sender)
        self.assertEqual(sent_count, 1)

        # 10 min later -> repeats
        run_reminder_check(self.db, self.settings, now=datetime(2026, 12, 29, 10, 10, tzinfo=LOCAL_TZ), sender=fake_sender)
        self.assertEqual(sent_count, 2)

        # Dismiss stops repeat; Done also stops repeat
        dismiss_reminder(self.db, task.id, "2026-12-29")
        run_reminder_check(self.db, self.settings, now=datetime(2026, 12, 29, 10, 25, tzinfo=LOCAL_TZ), sender=fake_sender)
        self.assertEqual(sent_count, 2)

        # Task 2 marked done before due never fires
        t2 = self.db.create_task(
            title="Pay tax",
            due_date="2026-12-29",
            start_time="12:00",
            important=True,
            reminder_mode=REMINDER_AT_START,
        )
        self.db.set_occurrence_done(t2.id, "2026-12-29", done=True)
        run_reminder_check(self.db, self.settings, now=datetime(2026, 12, 29, 12, 0, tzinfo=LOCAL_TZ), sender=fake_sender)
        self.assertEqual(sent_count, 2)

    def test_notifications_off_records_skipped_and_turning_on_fires_once(self) -> None:
        sent_count = 0

        def fake_sender(title: str, body: str, **kwargs) -> NotifyResult:
            nonlocal sent_count
            sent_count += 1
            return NotifyResult(True)

        self.settings.save_partial({"notifications_on": False})
        self.db.create_task(
            title="Check gas",
            due_date="2026-12-29",
            start_time="11:00",
            reminder_mode=REMINDER_AT_START,
        )

        s1 = run_reminder_check(self.db, self.settings, now=datetime(2026, 12, 29, 11, 0, tzinfo=LOCAL_TZ), sender=fake_sender)
        self.assertEqual(s1.sent, 0)
        self.assertEqual(s1.skipped, 1)
        self.assertEqual(sent_count, 0)

        hist = self.db.get_reminder_history()
        self.assertEqual(hist[0]["status"], "Skipped")
        self.assertIn("OFF", hist[0]["reason"])

        # Turn notifications ON while already due -> fires ONCE, not repeatedly
        self.settings.save_partial({"notifications_on": True})
        s2 = run_reminder_check(self.db, self.settings, now=datetime(2026, 12, 29, 11, 2, tzinfo=LOCAL_TZ), sender=fake_sender)
        s3 = run_reminder_check(self.db, self.settings, now=datetime(2026, 12, 29, 11, 3, tzinfo=LOCAL_TZ), sender=fake_sender)
        self.assertEqual(s2.sent, 1)
        self.assertEqual(s3.sent, 0)
        self.assertEqual(sent_count, 1)

    def test_notify_send_failure_records_failed(self) -> None:
        def failing_sender(title: str, body: str, **kwargs) -> NotifyResult:
            return NotifyResult(False, "D-Bus daemon unavailable")

        self.db.create_task(
            title="Backup check",
            due_date="2026-12-29",
            start_time="11:00",
            reminder_mode=REMINDER_AT_START,
        )
        summary = run_reminder_check(
            self.db,
            self.settings,
            now=datetime(2026, 12, 29, 11, 0, tzinfo=LOCAL_TZ),
            sender=failing_sender,
        )
        self.assertEqual(summary.failed, 1)
        hist = self.db.get_reminder_history()
        self.assertEqual(hist[0]["status"], "Failed")
        self.assertIn("D-Bus", hist[0]["reason"])

    def test_one_day_before_and_missed_on_login(self) -> None:
        sent: list[str] = []

        def fake_sender(title: str, body: str, **kwargs) -> NotifyResult:
            sent.append(title)
            return NotifyResult(True)

        # Tomorrow 10:00 with 1 day before -> fires today at 10:00
        self.db.create_task(
            title="Flight",
            due_date="2026-12-30",
            start_time="10:00",
            reminder_mode=REMINDER_1D,
        )
        # Laptop was off at 10:00; user logs in at 13:00 -> fires once on login
        s = run_reminder_check(
            self.db,
            self.settings,
            now=datetime(2026, 12, 29, 13, 0, tzinfo=LOCAL_TZ),
            sender=fake_sender,
        )
        self.assertEqual(s.sent, 1)
        self.assertEqual(sent, ["Flight"])


class BriefPendingTemplateTests(TempEnvMixin, unittest.TestCase):
    def test_morning_and_evening_briefs_once_per_day_missed_login(self) -> None:
        popups: list[tuple[str, str]] = []

        def fake_sender(title: str, body: str, **kwargs) -> NotifyResult:
            popups.append((title, body))
            return NotifyResult(True)

        self.db.create_task(
            title="Call Priya",
            due_date="2026-12-29",
            start_time="11:00",
            task_type=TYPE_CALL,
            call_person="Priya",
            important=True,
        )
        self.db.create_task(title="Past pending task", due_date="2026-12-28")

        # Laptop was off at 08:00; turns on at 10:15 -> morning brief fires once
        s1 = run_reminder_check(self.db, self.settings, now=datetime(2026, 12, 29, 10, 15, tzinfo=LOCAL_TZ), sender=fake_sender)
        s2 = run_reminder_check(self.db, self.settings, now=datetime(2026, 12, 29, 10, 16, tzinfo=LOCAL_TZ), sender=fake_sender)
        self.assertEqual(s1.briefs_sent, 1)
        self.assertEqual(s2.briefs_sent, 0)
        self.assertEqual(len(popups), 1)
        self.assertIn("Morning brief", popups[0][0])
        self.assertIn("Call Priya", popups[0][1])

        # Evening review at 20:30 -> fires once even if checked repeatedly
        s3 = run_reminder_check(self.db, self.settings, now=datetime(2026, 12, 29, 21, 0, tzinfo=LOCAL_TZ), sender=fake_sender)
        s4 = run_reminder_check(self.db, self.settings, now=datetime(2026, 12, 29, 21, 5, tzinfo=LOCAL_TZ), sender=fake_sender)
        self.assertEqual(s3.briefs_sent, 1)
        self.assertEqual(s4.briefs_sent, 0)
        self.assertEqual(len(popups), 2)
        self.assertIn("Evening review", popups[1][0])

    def test_pending_carryover_never_auto_moves(self) -> None:
        task = self.db.create_task(title="Old unfinished", due_date="2026-12-27")
        run_reminder_check(self.db, self.settings, now=datetime(2026, 12, 29, 11, 0, tzinfo=LOCAL_TZ), sender=lambda *a, **k: NotifyResult(True))
        pending = self.db.get_pending_past_tasks(date(2026, 12, 29))
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0].task.due_date, "2026-12-27")

        # Explicit user move to today
        self.db.move_task_to_date(task.id, "2026-12-29")
        self.assertEqual(len(self.db.get_pending_past_tasks(date(2026, 12, 29))), 0)
        self.assertEqual(len(self.db.get_tasks_for_date("2026-12-29")), 1)

    def test_template_apply_twice_does_not_duplicate(self) -> None:
        tid = self.db.save_template(
            name="Workday",
            category="Workday",
            items=[
                {"title": "Standup", "start_time": "09:30", "task_type": "Meeting", "repeat_mode": "once"},
                {"title": "Inbox zero", "start_time": "17:00", "task_type": "Task", "repeat_mode": "once"},
            ],
        )
        res1 = self.db.apply_template(tid, target_date="2026-12-30")
        self.assertEqual(len(res1.created_titles), 2)
        self.assertEqual(len(res1.skipped_titles), 0)

        res2 = self.db.apply_template(tid, target_date="2026-12-30")
        self.assertEqual(len(res2.created_titles), 0)
        self.assertEqual(len(res2.skipped_titles), 2)
        self.assertEqual(len(self.db.get_tasks_for_date("2026-12-30")), 2)

        # Weekdays mode applied twice also skips duplicates
        tid_w = self.db.save_template(
            name="Weekday Routine",
            category="Workday",
            items=[{"title": "Check logs", "start_time": "10:00", "task_type": "Task", "repeat_mode": "once"}],
        )
        rw1 = self.db.apply_template(tid_w, target_date="2026-12-28", weekdays_mode=True)
        self.assertEqual(len(rw1.created_titles), 1)
        rw2 = self.db.apply_template(tid_w, target_date="2026-12-29", weekdays_mode=True)
        self.assertEqual(len(rw2.created_titles), 0)
        self.assertEqual(len(rw2.skipped_titles), 1)

    def test_evening_move_unfinished_to_tomorrow(self) -> None:
        now_e = datetime(2026, 12, 29, 20, 45, tzinfo=LOCAL_TZ)
        done_t = self.db.create_task(title="Done item", due_date="2026-12-29")
        open_t = self.db.create_task(title="Open item", due_date="2026-12-29", reminder_mode=REMINDER_10M, start_time="17:00")
        self.db.set_occurrence_done(done_t.id, "2026-12-29", done=True, now=now_e)

        moved, _ = self.db.move_unfinished_to_tomorrow(now=now_e)
        self.assertEqual(len(moved), 1)
        self.assertEqual(moved[0].id, open_t.id)
        self.assertEqual(moved[0].due_date, "2026-12-30")
        self.assertEqual(len([o for o in self.db.get_tasks_for_date("2026-12-29") if o.is_open]), 0)
        self.assertEqual(len(self.db.get_tasks_for_date("2026-12-30")), 1)

    def test_settings_partial_save_merges_without_wiping(self) -> None:
        self.settings.save_full(
            {
                "notifications_on": True,
                "theme": "dark",
                "morning_brief": {"on": True, "time": "08:00"},
                "evening_brief": {"on": True, "time": "20:30"},
            }
        )
        merged = self.settings.save_partial({"morning_brief": {"time": "07:15"}})
        self.assertTrue(merged["notifications_on"])
        self.assertEqual(merged["theme"], "dark")
        self.assertTrue(merged["morning_brief"]["on"])
        self.assertEqual(merged["morning_brief"]["time"], "07:15")
        self.assertEqual(merged["evening_brief"]["time"], "20:30")

    def test_backup_and_completed_history_and_schema_migration(self) -> None:
        t = self.db.create_task(title="Finish taxes", due_date="2026-12-29", priority=PRIORITY_HIGH)
        self.db.set_occurrence_done(t.id, "2026-12-29", done=True)

        hist = self.db.get_completed_history(search="taxes")
        self.assertEqual(len(hist), 1)

        backup_dir = self.tmp_path / "backups"
        db_bak, json_bak = self.db.backup_to_folder(backup_dir, settings_snapshot=self.settings.load())
        self.assertTrue(db_bak.exists())
        self.assertTrue(json_bak.exists())
        exported = json.loads(json_bak.read_text(encoding="utf-8"))
        self.assertEqual(len(exported["tasks"]), 1)

        # Verify reopening same DB persists data across restarts
        reopened = Database(self.db_path)
        self.assertEqual(len(reopened.get_tasks_for_date("2026-12-29")), 1)
        self.assertTrue(reopened.get_tasks_for_date("2026-12-29")[0].is_done)

        # Verify migrating an older-schema SQLite DB without data loss
        legacy_path = self.tmp_path / "legacy.db"
        with closing(sqlite3.connect(str(legacy_path))) as c:
            with c:
                c.executescript(
                    """
                    CREATE TABLE tasks (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        title TEXT NOT NULL,
                        notes TEXT NOT NULL DEFAULT '',
                        due_date TEXT NOT NULL,
                        start_time TEXT,
                        priority TEXT NOT NULL DEFAULT 'normal',
                        important INTEGER NOT NULL DEFAULT 0,
                        task_type TEXT NOT NULL DEFAULT 'Task',
                        call_person TEXT NOT NULL DEFAULT '',
                        call_phone TEXT NOT NULL DEFAULT '',
                        repeat_mode TEXT NOT NULL DEFAULT 'once',
                        reminder_mode TEXT NOT NULL DEFAULT 'none',
                        custom_minutes INTEGER NOT NULL DEFAULT 0,
                        created_at TEXT NOT NULL,
                        series_id TEXT
                    );
                    CREATE TABLE reminder_history (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        task_id INTEGER,
                        occurrence_date TEXT,
                        status TEXT NOT NULL,
                        reason TEXT,
                        fired_at TEXT NOT NULL
                    );
                    CREATE TABLE templates (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        tasks_json TEXT NOT NULL
                    );
                    CREATE TABLE brief_state (
                        kind TEXT PRIMARY KEY,
                        last_shown TEXT NOT NULL
                    );
                    CREATE TABLE briefs (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        kind TEXT NOT NULL,
                        shown_at TEXT NOT NULL,
                        content_json TEXT NOT NULL
                    );
                    INSERT INTO tasks (title, due_date, created_at) VALUES ('Legacy task', '2026-12-29', '2026-12-29T09:00:00+05:30');
                    INSERT INTO reminder_history (task_id, occurrence_date, status, reason, fired_at) VALUES (NULL, NULL, 'Sent', '', '2026-12-29 10:13:11');
                    INSERT INTO brief_state (kind, last_shown) VALUES ('morning', '2026-12-29');
                    INSERT INTO briefs (kind, shown_at, content_json) VALUES ('morning', '2026-12-29 10:13:11', '{"title":"Old"}');
                    """
                )
        migrated = Database(legacy_path)
        occs = migrated.get_tasks_for_date("2026-12-29")
        self.assertEqual(len(occs), 1)
        self.assertEqual(occs[0].task.title, "Legacy task")
        self.assertEqual(len(migrated.get_reminder_history()), 1)
        run_reminder_check(migrated, self.settings, now=datetime(2026, 12, 29, 11, 0, tzinfo=LOCAL_TZ), sender=lambda *a, **k: NotifyResult(True))


class CLICheckerAndGuiSmokeTests(TempEnvMixin, unittest.TestCase):
    def test_headless_checker_cli_avoids_pyside6_and_persists(self) -> None:
        self.settings.save_full(
            {
                "notifications_on": False,
                "morning_brief": {"on": False, "time": "08:00"},
                "evening_brief": {"on": False, "time": "20:30"},
            }
        )
        self.db.create_task(
            title="CLI check task",
            due_date="2020-01-01",
            start_time="09:00",
            reminder_mode=REMINDER_AT_START,
        )
        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                (
                    "import sys; from my_day.main import main; "
                    f"rc = main(['--check-reminders', '--db', {str(self.db_path)!r}, '--config-dir', {str(self.config_dir)!r}]); "
                    "assert 'PySide6' not in sys.modules, 'Headless checker must not import PySide6'; "
                    "sys.exit(rc)"
                ),
            ],
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("skipped=1", proc.stdout)

    def test_pyside6_gui_starts_creates_db_and_survives_restart(self) -> None:
        env = dict(os.environ)
        env["QT_QPA_PLATFORM"] = "offscreen"
        script = f"""
import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from datetime import timedelta
from PySide6.QtWidgets import QApplication
from my_day.db import Database
from my_day.dialogs import (
    ApplyTemplateDialog,
    QuickAddPreviewDialog,
    SettingsDialog,
    TaskEditorDialog,
    TemplateEditorDialog,
)
from my_day.quick_add import parse_quick_add
from my_day.settings import SettingsStore
from my_day.app import MyDayMainWindow
from my_day.timeutil import now_local, today_local
from my_day.widgets import build_app_stylesheet

assert "background-color:" in build_app_stylesheet("light")
assert "background-color:" in build_app_stylesheet("dark")

app = QApplication([])
db = Database({str(self.db_path)!r})
st = SettingsStore({str(self.settings_path)!r})
win = MyDayMainWindow(db, st)
assert win.windowTitle() == "My Day"
assert len(win.tab_buttons) == 4
assert [b.text() for b in win.tab_buttons] == ["Today", "Calendar", "Daily tasks", "Completed"]
assert not any("QtWebEngine" in m for m in sys.modules), "QtWebEngine must never be imported"

today_d = today_local()
# Past pending task, today call task with reminder, completed task, and sample day
db.create_task(title="Past pending", due_date=today_d - timedelta(days=1))
call_t = db.create_task(
    title="Call Ramesh",
    due_date=today_d,
    start_time="00:01",
    important=True,
    task_type="Call",
    call_person="Ramesh",
    call_phone="+91-98000-00001",
    reminder_mode="at_start",
)
db.create_task(title="Persisted GUI task", due_date=today_d, start_time="15:00")
db.set_occurrence_done(call_t.id, today_d, done=False)
db.load_sample_day(now=now_local())
win.refresh_all()

# Instantiate all dialogs cleanly without runtime errors
ed = TaskEditorDialog(default_date=today_d.isoformat(), parent=win)
assert ed.values()["due_date"] == today_d.isoformat()
ed.close()

qa_good = QuickAddPreviewDialog(parse_quick_add("Call someone tomorrow 11 AM remind 10 min before"), parent=win)
assert qa_good.save_btn.isEnabled()
qa_good.close()

qa_bad = QuickAddPreviewDialog(parse_quick_add("tomorrow 11 AM"), parent=win)
assert not qa_bad.save_btn.isEnabled()
qa_bad.close()

sd = SettingsDialog(db, st, theme_name="dark", parent=win)
assert "Fedora screen notifications" in sd.settings_list.item(0).text()
sd.close()

te = TemplateEditorDialog(parent=win)
te.close()

at = ApplyTemplateDialog(db, default_date=today_d.isoformat(), parent=win)
at.close()

for i in (1, 2, 3, 0):
    win.switch_tab(i)
win.close()

# Simulate restart with fresh DB & window
db2 = Database({str(self.db_path)!r})
win2 = MyDayMainWindow(db2, st)
assert any(o.task.title == "Persisted GUI task" for o in db2.get_tasks_for_date(today_d))
win2.close()
"""
        proc = subprocess.run(
            [sys.executable, "-c", script],
            cwd=str(PROJECT_ROOT),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        self.assertTrue(self.db_path.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
