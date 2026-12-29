"""Automated test suite for My Day (strictly uses temporary databases, never live user DB)."""

from __future__ import annotations

import json
import os
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from my_day.constants import (
    PRIORITY_HIGH,
    REMINDER_10M,
    REMINDER_1D,
    REMINDER_1H,
    REMINDER_AT_START,
    REMINDER_BEHAVIOR_ASK_NEXT,
    REMINDER_BEHAVIOR_ONE_TIME,
    REMINDER_STATUS_DONE,
    REMINDER_STATUS_REMOVED,
    REMINDER_STATUS_WAITING,
    REMINDER_STATUS_WAITING_CHOICE,
    REPEAT_DAILY,
    REPEAT_ONCE,
    REPEAT_WEEKDAYS,
    REPEAT_WEEKLY,
    TYPE_CALL,
    TYPE_MEETING,
    TYPE_TASK,
)
from my_day.db import Database
from my_day.notify import NotifyResult, send_desktop_notification
from my_day.quick_add import format_reminder_preview, parse_quick_add
from my_day.reminders import (
    build_morning_brief,
    mark_reminder_done,
    run_reminder_check,
    schedule_next_reminder,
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
        self.assertEqual(r4.due_date, "2027-01-01")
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


class RecurrenceAndDailyTasksTests(TempEnvMixin, unittest.TestCase):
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

        self.db.set_occurrence_done(task.id, today, done=False)
        self.assertTrue(self.db.get_tasks_for_date(today)[0].is_open)

    def test_weekday_task_absent_on_saturday_and_sunday(self) -> None:
        self.db.create_task(
            title="Standup",
            due_date="2026-12-28",
            start_time="09:30",
            repeat_mode=REPEAT_WEEKDAYS,
        )
        for offset in range(0, 5):
            d = date(2026, 12, 28) + timedelta(days=offset)
            self.assertEqual(len(self.db.get_tasks_for_date(d)), 1)
        self.assertEqual(len(self.db.get_tasks_for_date(date(2027, 1, 2))), 0)
        self.assertEqual(len(self.db.get_tasks_for_date(date(2027, 1, 3))), 0)
        self.assertEqual(len(self.db.get_tasks_for_date(date(2027, 1, 4))), 1)

    def test_skip_one_day_keeps_series(self) -> None:
        task = self.db.create_task(title="Read", due_date="2026-12-29", repeat_mode=REPEAT_DAILY)
        self.db.skip_occurrence(task.id, "2026-12-29")

        dec29 = self.db.get_tasks_for_date("2026-12-29")
        dec30 = self.db.get_tasks_for_date("2026-12-30")
        self.assertTrue(dec29[0].is_skipped)
        self.assertTrue(dec30[0].is_open)

    def test_daily_tab_excludes_normal_tasks_and_pause_resume(self) -> None:
        self.settings.save_full(
            {
                "notifications_on": True,
                "morning_brief": {"on": False, "time": "08:00"},
                "evening_brief": {"on": False, "time": "20:30"},
            }
        )
        normal = self.db.create_task(title="One-off errand", due_date="2026-12-29", repeat_mode=REPEAT_ONCE)
        daily = self.db.create_task(
            title="Stretch",
            due_date="2026-12-29",
            start_time="08:00",
            repeat_mode=REPEAT_DAILY,
            reminder_mode=REMINDER_AT_START,
            reminder_behavior=REMINDER_BEHAVIOR_ONE_TIME,
        )

        # Normal tasks NEVER appear in Daily Tasks tab
        rep_titles = [t.title for t in self.db.get_repeating_tasks()]
        self.assertEqual(rep_titles, ["Stretch"])
        self.assertNotIn(normal.title, rep_titles)

        # Pause hides from Today, Calendar, and stops reminders
        self.db.set_task_paused(daily.id, True, now=datetime(2026, 12, 29, 7, 50, tzinfo=LOCAL_TZ))
        self.assertEqual([o.task.title for o in self.db.get_tasks_for_date("2026-12-29")], ["One-off errand"])
        summary = self.db.get_month_summary(2026, 12)
        self.assertEqual(summary["2026-12-30"], {"open": 0, "done": 0})

        fired: list[str] = []
        run_reminder_check(
            self.db,
            self.settings,
            now=datetime(2026, 12, 29, 8, 5, tzinfo=LOCAL_TZ),
            sender=lambda t, b, **k: (fired.append(t), NotifyResult(True))[1],
        )
        self.assertEqual(fired, [])

        # Resume restores to Today, Calendar, and reminders
        self.db.set_task_paused(daily.id, False, now=datetime(2026, 12, 29, 8, 6, tzinfo=LOCAL_TZ))
        self.assertEqual(len(self.db.get_tasks_for_date("2026-12-29")), 2)
        self.assertEqual(self.db.get_month_summary(2026, 12)["2026-12-30"], {"open": 1, "done": 0})
        run_reminder_check(
            self.db,
            self.settings,
            now=datetime(2026, 12, 29, 8, 10, tzinfo=LOCAL_TZ),
            sender=lambda t, b, **k: (fired.append(t), NotifyResult(True))[1],
        )
        self.assertEqual(fired, ["Stretch"])

    def test_tick_daily_task_updates_overview_and_tomorrow_stays_pending(self) -> None:
        daily = self.db.create_task(title="Journal", due_date="2026-12-29", repeat_mode=REPEAT_DAILY)
        ov_before = self.db.get_daily_tasks_overview(date(2026, 12, 29))
        self.assertEqual(ov_before[0]["today_status"], "Pending")
        self.assertEqual(ov_before[0]["next_occurrence"], "2026-12-29")

        # Tick done in Daily tab -> Today sees done; overview updates next occurrence to tomorrow
        self.db.set_occurrence_done(daily.id, "2026-12-29", done=True)
        today_occs = self.db.get_tasks_for_date("2026-12-29")
        self.assertTrue(today_occs[0].is_done)
        ov_after = self.db.get_daily_tasks_overview(date(2026, 12, 29))
        self.assertEqual(ov_after[0]["today_status"], "Done")
        self.assertEqual(ov_after[0]["next_occurrence"], "2026-12-30")
        self.assertTrue(self.db.get_tasks_for_date("2026-12-30")[0].is_open)

    def test_calendar_grouping_asia_kolkata_no_utc_shift(self) -> None:
        dt_early = datetime(2026, 12, 29, 0, 30, tzinfo=LOCAL_TZ)
        dt_late = datetime(2026, 12, 29, 23, 30, tzinfo=LOCAL_TZ)
        self.assertEqual(date_for_dt(dt_early).isoformat(), "2026-12-29")
        self.assertEqual(date_for_dt(dt_late).isoformat(), "2026-12-29")

        t1 = self.db.create_task(title="Early check", due_date=date_for_dt(dt_early), start_time="00:30")
        t2 = self.db.create_task(title="Late check", due_date=date_for_dt(dt_late), start_time="23:30")
        self.assertEqual(self.db.get_month_summary(2026, 12)["2026-12-29"], {"open": 2, "done": 0})
        self.assertEqual(self.db.get_month_summary(2026, 12)["2026-12-28"], {"open": 0, "done": 0})

        self.db.set_occurrence_done(t1.id, "2026-12-29", done=True, now=dt_early)
        self.db.set_occurrence_done(t2.id, "2026-12-29", done=True, now=dt_late)
        self.assertEqual(self.db.get_month_summary(2026, 12)["2026-12-29"], {"open": 0, "done": 2})


class ReminderABAndPopupTests(TempEnvMixin, unittest.TestCase):
    def setUp(self) -> None:
        super().setUp()
        self.settings.save_full(
            {
                "notifications_on": True,
                "morning_brief": {"on": False, "time": "08:00"},
                "evening_brief": {"on": False, "time": "20:30"},
            }
        )

    def test_one_time_reminder_even_if_important_fires_once_and_removes(self) -> None:
        calls: list[tuple[str, str]] = []

        def fake_sender(title: str, body: str, **kwargs) -> NotifyResult:
            calls.append((title, body))
            return NotifyResult(True)

        # Standalone one-time reminder (no task needed!), with Important=True
        rem = self.db.create_reminder(
            title="Pay rent",
            fire_at=datetime(2026, 12, 29, 10, 0, tzinfo=LOCAL_TZ),
            behavior=REMINDER_BEHAVIOR_ONE_TIME,
            important=True,
        )
        self.assertEqual(len(self.db.list_active_reminders()), 1)

        s1 = run_reminder_check(
            self.db,
            self.settings,
            now=datetime(2026, 12, 29, 10, 0, tzinfo=LOCAL_TZ),
            sender=fake_sender,
        )
        self.assertEqual(s1.sent, 1)
        self.assertEqual(s1.removed_one_time, 1)
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(self.db.list_active_reminders()), 0)
        self.assertEqual(len(self.db.list_completed_reminders()), 1)
        self.assertEqual(self.db.get_reminder(rem.id).status, REMINDER_STATUS_REMOVED)

        hist_statuses = [h["status"] for h in self.db.get_reminder_history()]
        self.assertIn("Sent", hist_statuses)
        self.assertIn("Removed after one-time reminder", hist_statuses)

        # Second run even 20 min later does NOT fire again (even though Important=True!)
        s2 = run_reminder_check(
            self.db,
            self.settings,
            now=datetime(2026, 12, 29, 10, 20, tzinfo=LOCAL_TZ),
            sender=fake_sender,
        )
        self.assertEqual(s2.sent, 0)
        self.assertEqual(len(calls), 1)

    def test_ask_next_reminder_waits_without_repeating_then_schedules_one_more_and_done_removes(self) -> None:
        calls: list[tuple[str, str, object]] = []

        def fake_sender(title: str, body: str, **kwargs) -> NotifyResult:
            calls.append((title, body, kwargs.get("actions")))
            return NotifyResult(True)

        rem = self.db.create_reminder(
            title="Call Alex",
            call_person="Alex",
            call_phone="9876543210",
            fire_at=datetime(2026, 12, 29, 11, 0, tzinfo=LOCAL_TZ),
            behavior=REMINDER_BEHAVIOR_ASK_NEXT,
            important=True,
        )

        # Fires at 11:00 -> enters waiting_choice, popup text tells to open My Day + has Done & Snooze 10 min actions
        s1 = run_reminder_check(
            self.db,
            self.settings,
            now=datetime(2026, 12, 29, 11, 0, tzinfo=LOCAL_TZ),
            sender=fake_sender,
        )
        self.assertEqual(s1.sent, 1)
        self.assertEqual(s1.waiting_choice, 1)
        self.assertIn("Open My Day to set the next reminder", calls[0][1])
        self.assertEqual(calls[0][2], [("done", "Done"), ("snooze_10m", "Snooze 10 min")])
        self.assertEqual(self.db.get_reminder(rem.id).status, REMINDER_STATUS_WAITING_CHOICE)
        self.assertEqual(len(self.db.list_waiting_choice_reminders()), 1)

        # Does NOT repeat every 10 minutes while waiting for user choice
        run_reminder_check(
            self.db,
            self.settings,
            now=datetime(2026, 12, 29, 11, 10, tzinfo=LOCAL_TZ),
            sender=fake_sender,
        )
        run_reminder_check(
            self.db,
            self.settings,
            now=datetime(2026, 12, 29, 11, 25, tzinfo=LOCAL_TZ),
            sender=fake_sender,
        )
        self.assertEqual(len(calls), 1)

        # Morning brief includes waiting reminders
        mb = build_morning_brief(self.db, now=datetime(2026, 12, 29, 11, 26, tzinfo=LOCAL_TZ))
        self.assertEqual(mb["waiting_reminders_count"], 1)
        self.assertIn("Call Alex", mb["body"])

        # User chooses 10 minutes -> schedules ONE more popup
        next_dt = schedule_next_reminder(
            self.db,
            rem.id,
            "10m",
            now=datetime(2026, 12, 29, 11, 30, tzinfo=LOCAL_TZ),
        )
        self.assertEqual(next_dt, datetime(2026, 12, 29, 11, 40, tzinfo=LOCAL_TZ))
        self.assertEqual(self.db.get_reminder(rem.id).status, REMINDER_STATUS_WAITING)
        self.assertIn("Next reminder set", [h["status"] for h in self.db.get_reminder_history()])

        # At 11:39 not yet due; at 11:40 fires once more
        run_reminder_check(self.db, self.settings, now=datetime(2026, 12, 29, 11, 39, tzinfo=LOCAL_TZ), sender=fake_sender)
        self.assertEqual(len(calls), 1)
        run_reminder_check(self.db, self.settings, now=datetime(2026, 12, 29, 11, 40, tzinfo=LOCAL_TZ), sender=fake_sender)
        self.assertEqual(len(calls), 2)

        # Choosing Done removes it from active Reminders list
        self.assertTrue(mark_reminder_done(self.db, rem.id))
        self.assertEqual(self.db.get_reminder(rem.id).status, REMINDER_STATUS_DONE)
        self.assertEqual(len(self.db.list_active_reminders()), 0)

    def test_tomorrow_same_time_choice_preserves_clock_time(self) -> None:
        rem = self.db.create_reminder(
            title="Check server",
            fire_at=datetime(2026, 12, 29, 14, 35, tzinfo=LOCAL_TZ),
            behavior=REMINDER_BEHAVIOR_ASK_NEXT,
        )
        run_reminder_check(
            self.db,
            self.settings,
            now=datetime(2026, 12, 29, 14, 35, tzinfo=LOCAL_TZ),
            sender=lambda *a, **k: NotifyResult(True),
        )
        target = schedule_next_reminder(
            self.db,
            rem.id,
            "tomorrow_same_time",
            now=datetime(2026, 12, 29, 15, 10, tzinfo=LOCAL_TZ),
        )
        self.assertEqual(target, datetime(2026, 12, 30, 14, 35, tzinfo=LOCAL_TZ))

    def test_task_completion_and_deletion_cancel_pending_reminder_and_keep_history(self) -> None:
        t1 = self.db.create_task(
            title="Submit form",
            due_date="2026-12-29",
            start_time="16:00",
            reminder_mode=REMINDER_AT_START,
            reminder_behavior=REMINDER_BEHAVIOR_ONE_TIME,
        )
        self.assertEqual(len(self.db.list_active_reminders()), 1)
        self.db.set_occurrence_done(t1.id, "2026-12-29", done=True)
        self.assertEqual(len(self.db.list_active_reminders()), 0)
        self.assertEqual(self.db.get_reminder_history()[0]["status"], "Cancelled")

        t2 = self.db.create_task(
            title="Call vendor",
            due_date="2026-12-29",
            start_time="17:00",
            reminder_mode=REMINDER_10M,
            reminder_behavior=REMINDER_BEHAVIOR_ASK_NEXT,
        )
        self.assertEqual(len(self.db.list_active_reminders()), 1)
        self.db.delete_task(t2.id)
        self.assertEqual(len(self.db.list_active_reminders()), 0)
        # History preserves cancellation even after task deletion
        self.assertEqual(self.db.get_reminder_history()[0]["status"], "Cancelled")
        self.assertEqual(self.db.get_reminder_history()[0]["resolved_title"], "Call vendor")

    def test_notifications_off_records_skipped_and_turning_on_fires_once(self) -> None:
        sent_count = 0

        def fake_sender(title: str, body: str, **kwargs) -> NotifyResult:
            nonlocal sent_count
            sent_count += 1
            return NotifyResult(True)

        self.settings.save_partial({"notifications_on": False})
        self.db.create_reminder(
            title="Check gas",
            fire_at=datetime(2026, 12, 29, 11, 0, tzinfo=LOCAL_TZ),
            behavior=REMINDER_BEHAVIOR_ONE_TIME,
        )

        s1 = run_reminder_check(self.db, self.settings, now=datetime(2026, 12, 29, 11, 0, tzinfo=LOCAL_TZ), sender=fake_sender)
        self.assertEqual(s1.sent, 0)
        self.assertEqual(s1.skipped, 1)
        self.assertEqual(self.db.get_reminder_history()[0]["status"], "Skipped")

        self.settings.save_partial({"notifications_on": True})
        s2 = run_reminder_check(self.db, self.settings, now=datetime(2026, 12, 29, 11, 2, tzinfo=LOCAL_TZ), sender=fake_sender)
        s3 = run_reminder_check(self.db, self.settings, now=datetime(2026, 12, 29, 11, 3, tzinfo=LOCAL_TZ), sender=fake_sender)
        self.assertEqual(s2.sent, 1)
        self.assertEqual(s3.sent, 0)
        self.assertEqual(sent_count, 1)

    def test_notify_send_failure_records_failed(self) -> None:
        self.db.create_reminder(
            title="Backup check",
            fire_at=datetime(2026, 12, 29, 11, 0, tzinfo=LOCAL_TZ),
            behavior=REMINDER_BEHAVIOR_ONE_TIME,
        )
        summary = run_reminder_check(
            self.db,
            self.settings,
            now=datetime(2026, 12, 29, 11, 0, tzinfo=LOCAL_TZ),
            sender=lambda *a, **k: NotifyResult(False, "D-Bus daemon unavailable"),
        )
        self.assertEqual(summary.failed, 1)
        self.assertEqual(self.db.get_reminder_history()[0]["status"], "Failed")
        # Reminder stays active so it isn't silently lost on failure
        self.assertEqual(len(self.db.list_active_reminders()), 1)

    def test_nonblocking_popup_buttons_done_and_snooze_10m_without_blocking_checker(self) -> None:
        """Use mock notify-send scripts in temp PATH to test non-blocking Done, Snooze 10m, and ignore."""
        mock_bin = self.tmp_path / "mockbin"
        mock_bin.mkdir()
        mock_ns = mock_bin / "notify-send"

        # Case 1: Popup sleeps if ignored -> send_desktop_notification MUST return quickly (<1.5s)
        mock_ns.write_text("#!/bin/sh\nsleep 2\n", encoding="utf-8")
        mock_ns.chmod(mock_ns.stat().st_mode | stat.S_IEXEC)

        rem1 = self.db.create_reminder(
            title="Ignore test",
            fire_at=datetime(2026, 12, 29, 11, 0, tzinfo=LOCAL_TZ),
            behavior=REMINDER_BEHAVIOR_ASK_NEXT,
        )
        orig_path = os.environ.get("PATH", "")
        try:
            os.environ["PATH"] = f"{mock_bin}{os.pathsep}{orig_path}"
            t0 = time.monotonic()
            res = send_desktop_notification(
                rem1.title,
                "Open My Day",
                actions=[("done", "Done"), ("snooze_10m", "Snooze 10 min")],
                popup_watch_db=self.db_path,
                popup_reminder_id=rem1.id,
                popup_step_seq=rem1.step_seq,
            )
            elapsed = time.monotonic() - t0
            self.assertTrue(res.success, res.error)
            self.assertLess(elapsed, 1.5, "Action popup must not block caller")

            # Case 2: Mock user clicks 'snooze_10m' via --popup-watch directly
            mock_ns.write_text("#!/bin/sh\necho snooze_10m\n", encoding="utf-8")
            rem2 = self.db.create_reminder(
                title="Snooze click test",
                fire_at=datetime(2026, 12, 29, 11, 0, tzinfo=LOCAL_TZ),
                behavior=REMINDER_BEHAVIOR_ASK_NEXT,
            )
            p2 = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "my_day",
                    "--popup-watch",
                    "--db",
                    str(self.db_path),
                    "--reminder-id",
                    str(rem2.id),
                    "--step-seq",
                    str(rem2.step_seq),
                    "--title",
                    rem2.title,
                    "--body",
                    "body",
                    "--action",
                    "done=Done",
                    "--action",
                    "snooze_10m=Snooze 10 min",
                ],
                cwd=str(PROJECT_ROOT),
                env={**os.environ, "PATH": f"{mock_bin}{os.pathsep}{orig_path}"},
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(p2.returncode, 0, p2.stderr)
            r2_after = self.db.get_reminder(rem2.id)
            assert r2_after is not None
            self.assertEqual(r2_after.status, REMINDER_STATUS_WAITING)
            self.assertEqual(r2_after.step_seq, 1)

            # Case 3: Mock user clicks 'done' via --popup-watch
            mock_ns.write_text("#!/bin/sh\necho done\n", encoding="utf-8")
            p3 = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "my_day",
                    "--popup-watch",
                    "--db",
                    str(self.db_path),
                    "--reminder-id",
                    str(rem2.id),
                    "--step-seq",
                    str(r2_after.step_seq),
                    "--title",
                    rem2.title,
                    "--body",
                    "body",
                    "--action",
                    "done=Done",
                    "--action",
                    "snooze_10m=Snooze 10 min",
                ],
                cwd=str(PROJECT_ROOT),
                env={**os.environ, "PATH": f"{mock_bin}{os.pathsep}{orig_path}"},
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(p3.returncode, 0, p3.stderr)
            self.assertEqual(self.db.get_reminder(rem2.id).status, REMINDER_STATUS_DONE)

            # Case 4: Failing notify-send reports failure safely
            mock_ns.write_text("#!/bin/sh\necho 'No D-Bus' >&2\nexit 1\n", encoding="utf-8")
            res_err = send_desktop_notification(
                "Fail test",
                "body",
                actions=[("done", "Done"), ("snooze_10m", "Snooze 10 min")],
                popup_watch_db=self.db_path,
                popup_reminder_id=rem1.id,
                popup_step_seq=rem1.step_seq,
            )
            self.assertFalse(res_err.success)
            self.assertIn("No D-Bus", res_err.error)
        finally:
            os.environ["PATH"] = orig_path


class BriefMigrationAndTemplateTests(TempEnvMixin, unittest.TestCase):
    def test_v1_to_v2_migration_normal_becomes_one_time_important_becomes_ask_next(self) -> None:
        legacy_path = self.tmp_path / "legacy_v1.db"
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
                        reminder_custom_at TEXT,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL DEFAULT '',
                        series_id TEXT
                    );
                    CREATE TABLE task_instances (
                        task_id INTEGER NOT NULL,
                        occurrence_date TEXT NOT NULL,
                        status TEXT NOT NULL DEFAULT 'pending',
                        completed_at TEXT,
                        PRIMARY KEY (task_id, occurrence_date)
                    );
                    CREATE TABLE reminder_state (
                        task_id INTEGER NOT NULL,
                        occurrence_date TEXT NOT NULL,
                        fire_at TEXT NOT NULL,
                        base_fire_at TEXT NOT NULL,
                        snoozed_until TEXT,
                        dismissed INTEGER NOT NULL DEFAULT 0,
                        fired_count INTEGER NOT NULL DEFAULT 0,
                        last_fired_at TEXT,
                        snooze_seq INTEGER NOT NULL DEFAULT 0,
                        generation INTEGER NOT NULL DEFAULT 1,
                        PRIMARY KEY (task_id, occurrence_date)
                    );
                    INSERT INTO tasks (id, title, due_date, start_time, important, task_type, call_person, repeat_mode, reminder_mode, created_at)
                    VALUES
                        (1, 'Normal call', '2026-12-29', '09:00', 0, 'Call', 's', 'weekly', 'at_start', '2026-12-29T08:00:00+05:30'),
                        (2, 'Important check', '2026-12-29', '10:00', 1, 'Task', '', 'daily', 'at_start', '2026-12-29T08:00:00+05:30');
                    INSERT INTO reminder_state (task_id, occurrence_date, fire_at, base_fire_at)
                    VALUES
                        (1, '2026-12-29', '2026-12-29T09:00:00+05:30', '2026-12-29T09:00:00+05:30'),
                        (2, '2026-12-29', '2026-12-29T10:00:00+05:30', '2026-12-29T10:00:00+05:30');
                    """
                )

        migrated = Database(legacy_path)
        active = migrated.list_active_reminders()
        self.assertEqual(len(active), 2)
        by_title = {r.title: r for r in active}
        self.assertEqual(by_title["Normal call"].behavior, REMINDER_BEHAVIOR_ONE_TIME)
        self.assertEqual(by_title["Important check"].behavior, REMINDER_BEHAVIOR_ASK_NEXT)
        # No tasks lost
        self.assertEqual(len(migrated.get_tasks_for_date("2026-12-29")), 2)

    def test_morning_and_evening_briefs_once_per_day_missed_login(self) -> None:
        popups: list[tuple[str, str]] = []
        self.db.create_task(
            title="Call Priya",
            due_date="2026-12-29",
            start_time="11:00",
            task_type=TYPE_CALL,
            call_person="Priya",
            important=True,
        )
        self.db.create_task(title="Past pending task", due_date="2026-12-28")

        s1 = run_reminder_check(
            self.db,
            self.settings,
            now=datetime(2026, 12, 29, 10, 15, tzinfo=LOCAL_TZ),
            sender=lambda t, b, **k: (popups.append((t, b)), NotifyResult(True))[1],
        )
        s2 = run_reminder_check(
            self.db,
            self.settings,
            now=datetime(2026, 12, 29, 10, 16, tzinfo=LOCAL_TZ),
            sender=lambda t, b, **k: (popups.append((t, b)), NotifyResult(True))[1],
        )
        self.assertEqual(s1.briefs_sent, 1)
        self.assertEqual(s2.briefs_sent, 0)
        self.assertIn("Morning brief", popups[0][0])

        s3 = run_reminder_check(
            self.db,
            self.settings,
            now=datetime(2026, 12, 29, 21, 0, tzinfo=LOCAL_TZ),
            sender=lambda t, b, **k: (popups.append((t, b)), NotifyResult(True))[1],
        )
        self.assertEqual(s3.briefs_sent, 1)
        self.assertIn("Evening review", popups[1][0])

    def test_pending_carryover_and_template_apply_and_backup(self) -> None:
        task = self.db.create_task(title="Old unfinished", due_date="2026-12-27")
        self.assertEqual(len(self.db.get_pending_past_tasks(date(2026, 12, 29))), 1)
        self.db.move_task_to_date(task.id, "2026-12-29")
        self.assertEqual(len(self.db.get_pending_past_tasks(date(2026, 12, 29))), 0)

        tid = self.db.save_template(
            name="Workday",
            category="Workday",
            items=[{"title": "Standup", "start_time": "09:30", "task_type": "Meeting", "repeat_mode": "once"}],
        )
        self.assertEqual(len(self.db.apply_template(tid, target_date="2026-12-30").created_titles), 1)
        self.assertEqual(len(self.db.apply_template(tid, target_date="2026-12-30").skipped_titles), 1)

        merged = self.settings.save_partial({"morning_brief": {"time": "07:15"}})
        self.assertEqual(merged["morning_brief"]["time"], "07:15")
        self.assertTrue(merged["notifications_on"])

        backup_dir = self.tmp_path / "backups"
        db_bak, json_bak = self.db.backup_to_folder(backup_dir, settings_snapshot=self.settings.load())
        self.assertTrue(db_bak.exists())
        self.assertTrue(json_bak.exists())
        self.assertIn("reminders", json.loads(json_bak.read_text(encoding="utf-8")))


class CLICheckerAndGuiSmokeTests(TempEnvMixin, unittest.TestCase):
    def test_headless_checker_cli_avoids_pyside6(self) -> None:
        self.settings.save_full(
            {
                "notifications_on": False,
                "morning_brief": {"on": False, "time": "08:00"},
                "evening_brief": {"on": False, "time": "20:30"},
            }
        )
        self.db.create_reminder(
            title="CLI check reminder",
            fire_at=datetime(2020, 1, 1, 9, 0, tzinfo=LOCAL_TZ),
            behavior=REMINDER_BEHAVIOR_ONE_TIME,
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

    def test_pyside6_gui_five_tabs_split_progress_and_dialogs(self) -> None:
        env = dict(os.environ)
        env["QT_QPA_PLATFORM"] = "offscreen"
        script = f"""
import os, sys
from datetime import datetime, timedelta
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6.QtWidgets import QApplication
from my_day.constants import REMINDER_BEHAVIOR_ASK_NEXT, REMINDER_BEHAVIOR_ONE_TIME, REPEAT_DAILY
from my_day.db import Database
from my_day.dialogs import (
    CustomDateTimeDialog,
    QuickAddPreviewDialog,
    ReminderEditorDialog,
    SettingsDialog,
    TaskEditorDialog,
)
from my_day.quick_add import parse_quick_add
from my_day.reminders import run_reminder_check
from my_day.notify import NotifyResult
from my_day.settings import SettingsStore
from my_day.app import MyDayMainWindow
from my_day.timeutil import LOCAL_TZ, now_local, today_local

app = QApplication([])
db = Database({str(self.db_path)!r})
st = SettingsStore({str(self.settings_path)!r})
st.save_full({{"notifications_on": True, "morning_brief": {{"on": False, "time": "08:00"}}, "evening_brief": {{"on": False, "time": "20:30"}}}})

today_d = today_local()
n1 = db.create_task(title="Normal task 1", due_date=today_d, start_time="10:00")
n2 = db.create_task(title="Normal task 2", due_date=today_d, start_time="12:00")
d1 = db.create_task(title="Daily walk", due_date=today_d, start_time="07:00", repeat_mode=REPEAT_DAILY)
db.set_occurrence_done(n1.id, today_d, done=True)
db.set_occurrence_done(d1.id, today_d, done=True)

rem_wait = db.create_reminder(
    title="Call clinic",
    call_person="Clinic",
    fire_at=now_local() - timedelta(minutes=5),
    behavior=REMINDER_BEHAVIOR_ASK_NEXT,
)
run_reminder_check(db, st, now=now_local(), sender=lambda *a, **k: NotifyResult(True))

win = MyDayMainWindow(db, st)
assert [b.text().split(" (")[0] for b in win.tab_buttons] == [
    "Today", "Calendar", "Daily Tasks", "Reminders", "Completed"
]
assert "Reminders (1)" == win.tab_buttons[3].text()
assert win.today_page.progress_lbl.text() == "2 of 3 done (1 normal, 1 daily)"
assert not any("QtWebEngine" in m for m in sys.modules)

# Dialogs instantiate cleanly
r_dlg = ReminderEditorDialog(parent=win)
assert r_dlg.behavior_group.selected_behavior() is None  # No hidden default
r_dlg.close()

c_dlg = CustomDateTimeDialog(title="Call clinic", parent=win)
c_dlg.close()

t_dlg = TaskEditorDialog(daily_only=True, parent=win)
t_dlg.close()

qa_dlg = QuickAddPreviewDialog(parse_quick_add("Call someone tomorrow 11 AM remind 10 min before"), parent=win)
assert qa_dlg.behavior_group is not None and qa_dlg.behavior_group.selected_behavior() is None
qa_dlg.close()

s_dlg = SettingsDialog(db, st, parent=win)
s_dlg.close()

for i in range(5):
    win.switch_tab(i)
win.close()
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
