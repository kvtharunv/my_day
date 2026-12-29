"""Headless and in-app reminder engine, Ask-Next choices, and morning/evening briefs."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Callable

from .constants import (
    APP_NAME,
    PRIORITY_RANK,
    REMINDER_BEHAVIOR_ASK_NEXT,
    REMINDER_BEHAVIOR_ONE_TIME,
    REMINDER_STATUS_CANCELLED,
    REMINDER_STATUS_DONE,
    REMINDER_STATUS_REMOVED,
    REMINDER_STATUS_WAITING,
    REMINDER_STATUS_WAITING_CHOICE,
    REPEAT_ONCE,
    TYPE_CALL,
)
from .db import Database, ReminderRecord, TaskOccurrence
from .notify import NotifyResult, send_desktop_notification
from .settings import SettingsStore
from .timeutil import (
    combine_local,
    format_iso_local,
    format_time_12h,
    now_local,
    parse_iso_local,
    parse_time_hhmm,
    today_local,
)


@dataclass
class ReminderCheckSummary:
    """Summary returned by a reminder/brief check pass."""

    sent: int = 0
    skipped: int = 0
    failed: int = 0
    removed_one_time: int = 0
    waiting_choice: int = 0
    briefs_sent: int = 0
    briefs_skipped: int = 0
    briefs_failed: int = 0


def _format_reminder_popup_body(rem: ReminderRecord) -> str:
    fire_dt = parse_iso_local(rem.fire_at)
    time_txt = fire_dt.strftime("%I:%M %p").lstrip("0") if fire_dt else ""
    parts: list[str] = []
    if rem.call_person:
        call_line = f"Call {rem.call_person}"
        if rem.call_phone:
            call_line += f" ({rem.call_phone})"
        parts.append(call_line)
    if time_txt:
        parts.append(f"{rem.fire_at[:10]} · {time_txt}")
    if rem.behavior == REMINDER_BEHAVIOR_ASK_NEXT:
        parts.append("Open My Day to set the next reminder (or click Done / Snooze 10 min).")
    return " — ".join(parts) if parts else "My Day reminder"


def _recent_identical_skip(
    conn,
    task_id: int | None,
    occ_date: str | None,
    title: str,
    reason: str,
    now_dt: datetime,
) -> bool:
    row = conn.execute(
        """
        SELECT status, reason, fired_at FROM reminder_history
        WHERE COALESCE(task_id, -1) = ?
          AND COALESCE(occurrence_date, '') = ?
          AND title = ?
        ORDER BY id DESC LIMIT 1
        """,
        (task_id if task_id is not None else -1, occ_date or "", title),
    ).fetchone()
    if row is None or row["status"] != "Skipped" or row["reason"] != reason:
        return False
    prev_dt = parse_iso_local(row["fired_at"])
    if prev_dt is None:
        return False
    return (now_dt - prev_dt) < timedelta(minutes=10)


def run_reminder_check(
    db: Database,
    settings_store: SettingsStore,
    *,
    now: datetime | None = None,
    sender: Callable[..., NotifyResult] = send_desktop_notification,
) -> ReminderCheckSummary:
    """Evaluate all due reminders and daily briefs, firing notify-send with dedupe."""
    now_dt = now_local(now)
    now_iso = format_iso_local(now_dt)
    settings = settings_store.load()
    notifications_on = bool(settings.get("notifications_on", True))
    summary = ReminderCheckSummary()

    # Keep task-linked reminders synced for active non-paused tasks
    db.ensure_upcoming_task_reminders(now=now_dt)

    due_candidates = [
        r
        for r in db.list_active_reminders()
        if r.status == REMINDER_STATUS_WAITING
        and (dt := parse_iso_local(r.fire_at)) is not None
        and now_dt >= dt
    ]

    for rem in due_candidates:
        with db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM reminders WHERE id = ?", (rem.id,)).fetchone()
            if row is None or row["status"] != REMINDER_STATUS_WAITING:
                conn.rollback()
                continue
            current = db._row_to_reminder(row)

            # Verify linked task isn't paused, done, or skipped
            if current.task_id is not None:
                t_row = conn.execute("SELECT is_paused FROM tasks WHERE id = ?", (current.task_id,)).fetchone()
                inst_row = (
                    conn.execute(
                        "SELECT status FROM task_instances WHERE task_id = ? AND occurrence_date = ?",
                        (current.task_id, current.occurrence_date),
                    ).fetchone()
                    if current.occurrence_date
                    else None
                )
                if t_row is None or int(t_row["is_paused"]) == 1 or (inst_row and inst_row["status"] in ("done", "skipped")):
                    reason = (
                        "Task paused"
                        if t_row and int(t_row["is_paused"]) == 1
                        else "Task already completed or skipped"
                    )
                    conn.execute(
                        "UPDATE reminders SET status = ?, completed_at = ?, updated_at = ? WHERE id = ?",
                        (REMINDER_STATUS_CANCELLED, now_iso, now_iso, current.id),
                    )
                    conn.execute(
                        """
                        INSERT INTO reminder_history (
                            task_id, occurrence_date, title, status, reason, channel, fired_at
                        ) VALUES (?, ?, ?, 'Cancelled', ?, 'app', ?)
                        """,
                        (current.task_id, current.occurrence_date, current.title, reason, now_iso),
                    )
                    conn.commit()
                    continue

            dedupe_key = f"rem2:{current.id}:s{current.step_seq}"
            if conn.execute("SELECT 1 FROM reminder_keys WHERE key = ?", (dedupe_key,)).fetchone():
                conn.commit()
                continue

            if not notifications_on:
                reason = "Fedora screen notifications are turned OFF"
                if not _recent_identical_skip(
                    conn,
                    current.task_id,
                    current.occurrence_date,
                    current.title,
                    reason,
                    now_dt,
                ):
                    conn.execute(
                        """
                        INSERT INTO reminder_history (
                            task_id, occurrence_date, title, status, reason, channel, fired_at
                        ) VALUES (?, ?, ?, 'Skipped', ?, 'notify-send', ?)
                        """,
                        (current.task_id, current.occurrence_date, current.title, reason, now_iso),
                    )
                    summary.skipped += 1
                conn.commit()
                continue

            conn.execute(
                "INSERT INTO reminder_keys (key, fired_at) VALUES (?, ?)",
                (dedupe_key, now_iso),
            )
            conn.commit()

        # Invoke notify-send outside the SQLite write lock
        urgency = "critical" if current.important else "normal"
        body = _format_reminder_popup_body(current)
        popup_actions = (
            [("done", "Done"), ("snooze_10m", "Snooze 10 min")]
            if current.behavior == REMINDER_BEHAVIOR_ASK_NEXT
            else None
        )
        res = sender(
            current.title,
            body,
            urgency=urgency,
            app_name=APP_NAME,
            actions=popup_actions,
            popup_watch_db=db.db_path,
            popup_reminder_id=current.id,
            popup_step_seq=current.step_seq,
        )

        with db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if res.success:
                conn.execute(
                    """
                    INSERT INTO reminder_history (
                        task_id, occurrence_date, title, status, reason, channel, fired_at
                    ) VALUES (?, ?, ?, 'Sent', '', 'notify-send', ?)
                    """,
                    (current.task_id, current.occurrence_date, current.title, now_iso),
                )
                summary.sent += 1

                if current.behavior == REMINDER_BEHAVIOR_ONE_TIME:
                    conn.execute(
                        """
                        UPDATE reminders
                        SET status = ?, fired_count = fired_count + 1,
                            last_fired_at = ?, completed_at = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (REMINDER_STATUS_REMOVED, now_iso, now_iso, now_iso, current.id),
                    )
                    conn.execute(
                        """
                        INSERT INTO reminder_history (
                            task_id, occurrence_date, title, status, reason, channel, fired_at
                        ) VALUES (?, ?, ?, 'Removed after one-time reminder', 'One-time reminder fired once and removed', 'app', ?)
                        """,
                        (current.task_id, current.occurrence_date, current.title, now_iso),
                    )
                    summary.removed_one_time += 1
                else:
                    # Option B: stay in Reminders list as Waiting for next-reminder choice; do NOT auto-repeat
                    conn.execute(
                        """
                        UPDATE reminders
                        SET status = ?, fired_count = fired_count + 1,
                            last_fired_at = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (REMINDER_STATUS_WAITING_CHOICE, now_iso, now_iso, current.id),
                    )
                    conn.execute(
                        """
                        INSERT INTO reminder_history (
                            task_id, occurrence_date, title, status, reason, channel, fired_at
                        ) VALUES (?, ?, ?, 'Waiting for next-reminder choice', 'Awaiting next reminder time or Done', 'app', ?)
                        """,
                        (current.task_id, current.occurrence_date, current.title, now_iso),
                    )
                    summary.waiting_choice += 1
            else:
                conn.execute("DELETE FROM reminder_keys WHERE key = ?", (dedupe_key,))
                conn.execute(
                    """
                    INSERT INTO reminder_history (
                        task_id, occurrence_date, title, status, reason, channel, fired_at
                    ) VALUES (?, ?, ?, 'Failed', ?, 'notify-send', ?)
                    """,
                    (
                        current.task_id,
                        current.occurrence_date,
                        current.title,
                        res.error or "notify-send failed",
                        now_iso,
                    ),
                )
                summary.failed += 1
            conn.commit()

    # Evaluate daily Morning Brief & Evening Review
    brief_counts = evaluate_briefs(
        db,
        settings,
        send_popups=True,
        sender=sender,
        now=now_dt,
    )
    summary.briefs_sent = brief_counts["sent"]
    summary.briefs_skipped = brief_counts["skipped"]
    summary.briefs_failed = brief_counts["failed"]
    return summary


def schedule_next_reminder(
    db: Database,
    reminder_id: int,
    choice: str,
    *,
    custom_dt: datetime | None = None,
    expected_step_seq: int | None = None,
    source: str = "app",
    now: datetime | None = None,
) -> datetime | None:
    """Schedule the next single popup for an Ask-next reminder."""
    now_dt = now_local(now)
    now_iso = format_iso_local(now_dt)

    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM reminders WHERE id = ?", (reminder_id,)).fetchone()
        if row is None:
            conn.rollback()
            return None
        rem = db._row_to_reminder(row)
        if rem.status not in (REMINDER_STATUS_WAITING, REMINDER_STATUS_WAITING_CHOICE):
            conn.rollback()
            return None
        if expected_step_seq is not None and rem.step_seq != expected_step_seq:
            conn.rollback()
            return None

        if choice == "10m":
            target_dt = now_dt + timedelta(minutes=10)
        elif choice == "1h":
            target_dt = now_dt + timedelta(hours=1)
        elif choice == "tomorrow_same_time":
            prev_dt = parse_iso_local(rem.fire_at) or parse_iso_local(rem.base_fire_at) or now_dt
            tmrw = now_dt.date() + timedelta(days=1)
            target_dt = combine_local(tmrw, prev_dt.time().replace(second=0, microsecond=0))
        elif choice == "custom":
            if custom_dt is None:
                raise ValueError("custom_dt is required when choice == 'custom'")
            target_dt = now_local(custom_dt)
        else:
            raise ValueError(f"Unsupported next-reminder choice: {choice!r}")

        target_iso = format_iso_local(target_dt)
        conn.execute(
            """
            UPDATE reminders
            SET status = ?, fire_at = ?, step_seq = step_seq + 1, updated_at = ?
            WHERE id = ?
            """,
            (REMINDER_STATUS_WAITING, target_iso, now_iso, reminder_id),
        )
        conn.execute(
            """
            INSERT INTO reminder_history (
                task_id, occurrence_date, title, status, reason, channel, fired_at
            ) VALUES (?, ?, ?, 'Next reminder set', ?, ?, ?)
            """,
            (
                rem.task_id,
                rem.occurrence_date,
                rem.title,
                f"Next reminder at {target_dt.strftime('%Y-%m-%d %H:%M')} ({source})",
                source,
                now_iso,
            ),
        )
        conn.commit()
    return target_dt


def mark_reminder_done(
    db: Database,
    reminder_id: int,
    *,
    expected_step_seq: int | None = None,
    source: str = "app",
    now: datetime | None = None,
) -> bool:
    """Mark a reminder Done (removes from active Reminders list and records history)."""
    now_dt = now_local(now)
    now_iso = format_iso_local(now_dt)

    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM reminders WHERE id = ?", (reminder_id,)).fetchone()
        if row is None:
            conn.rollback()
            return False
        rem = db._row_to_reminder(row)
        if rem.status not in (REMINDER_STATUS_WAITING, REMINDER_STATUS_WAITING_CHOICE):
            conn.rollback()
            return False
        if expected_step_seq is not None and rem.step_seq != expected_step_seq:
            conn.rollback()
            return False

        conn.execute(
            """
            UPDATE reminders
            SET status = ?, completed_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (REMINDER_STATUS_DONE, now_iso, now_iso, reminder_id),
        )
        conn.execute(
            """
            INSERT INTO reminder_history (
                task_id, occurrence_date, title, status, reason, channel, fired_at
            ) VALUES (?, ?, ?, 'Done', ?, ?, ?)
            """,
            (
                rem.task_id,
                rem.occurrence_date,
                rem.title,
                f"Marked Done ({source})",
                source,
                now_iso,
            ),
        )
        conn.commit()
    return True


def _pick_top_focus(today_occs: list[TaskOccurrence], pending_occs: list[TaskOccurrence]) -> dict[str, Any] | None:
    open_today = [o for o in today_occs if o.is_open]
    pool = open_today if open_today else pending_occs
    if not pool:
        return None

    def rank(occ: TaskOccurrence) -> tuple:
        t = occ.task
        return (
            0 if t.important else 1,
            -PRIORITY_RANK.get(t.priority, 2),
            0 if t.start_time else 1,
            t.start_time or "99:99",
            occ.occurrence_date,
            t.id,
        )

    best = min(pool, key=rank)
    return {
        "task_id": best.task.id,
        "title": best.task.title,
        "time": best.task.start_time,
        "important": best.task.important,
        "priority": best.task.priority,
        "task_type": best.task.task_type,
        "occurrence_date": best.occurrence_date,
    }


def build_morning_brief(db: Database, *, now: datetime | None = None) -> dict[str, Any]:
    """Compute today's Morning Brief metrics, including reminders waiting for next-reminder choice."""
    today_d = today_local(now)
    today_occs = db.get_tasks_for_date(today_d)
    pending_occs = db.get_pending_past_tasks(today_d)
    waiting_reminders = db.list_waiting_choice_reminders()

    scheduled_today = [o for o in today_occs if not o.is_skipped]
    open_today = [o for o in scheduled_today if o.is_open]
    calls_today = [o for o in open_today if o.task.task_type == TYPE_CALL]
    focus = _pick_top_focus(today_occs, pending_occs)

    focus_line = "No open tasks yet"
    if focus:
        t_part = f" at {format_time_12h(focus['time'])}" if focus["time"] else ""
        focus_line = f"{focus['title']}{t_part}"

    waiting_part = ""
    if waiting_reminders:
        names = ", ".join(r.title for r in waiting_reminders[:3])
        extra = f" (+{len(waiting_reminders) - 3} more)" if len(waiting_reminders) > 3 else ""
        waiting_part = f" · {len(waiting_reminders)} reminder(s) waiting for choice ({names}{extra})"

    body = (
        f"{len(open_today)} open task(s) today ({len(scheduled_today)} total) · "
        f"{len(calls_today)} call(s) · {len(pending_occs)} pending from before"
        f"{waiting_part}. Top focus: {focus_line}."
    )
    return {
        "title": "My Day — Morning brief",
        "date": today_d.isoformat(),
        "tasks_today_total": len(scheduled_today),
        "tasks_today_open": len(open_today),
        "calls_today": len(calls_today),
        "pending_past": len(pending_occs),
        "waiting_reminders_count": len(waiting_reminders),
        "waiting_reminder_titles": [r.title for r in waiting_reminders],
        "focus": focus,
        "body": body,
    }


def build_evening_review(db: Database, *, now: datetime | None = None) -> dict[str, Any]:
    """Compute today's Evening Review metrics with normal vs daily breakdown."""
    today_d = today_local(now)
    today_occs = db.get_tasks_for_date(today_d)
    scheduled = [o for o in today_occs if not o.is_skipped]
    normal_all = [o for o in scheduled if o.task.repeat_mode == REPEAT_ONCE]
    daily_all = [o for o in scheduled if o.task.repeat_mode != REPEAT_ONCE]
    normal_done = [o for o in normal_all if o.is_done]
    daily_done = [o for o in daily_all if o.is_done]
    completed = normal_done + daily_done
    unfinished = [o for o in scheduled if o.is_open]
    unfinished_once = [o for o in unfinished if o.task.repeat_mode == REPEAT_ONCE]

    progress_text = (
        f"{len(completed)} of {len(scheduled)} done "
        f"({len(normal_done)} normal, {len(daily_done)} daily)"
    )
    body = f"{progress_text}. {len(unfinished)} unfinished ({len(unfinished_once)} one-time movable to tomorrow)."
    return {
        "title": "My Day — Evening review",
        "date": today_d.isoformat(),
        "completed_count": len(completed),
        "total_count": len(scheduled),
        "normal_done_count": len(normal_done),
        "daily_done_count": len(daily_done),
        "progress_text": progress_text,
        "completed_titles": [o.task.title for o in completed],
        "unfinished_count": len(unfinished),
        "unfinished_once_count": len(unfinished_once),
        "unfinished_titles": [o.task.title for o in unfinished],
        "body": body,
    }


def evaluate_briefs(
    db: Database,
    settings: dict[str, Any],
    *,
    send_popups: bool = True,
    sender: Callable[..., NotifyResult] = send_desktop_notification,
    now: datetime | None = None,
) -> dict[str, int]:
    """Ensure today's morning/evening briefs trigger at most once per day (with missed-run catchup)."""
    now_dt = now_local(now)
    today_str = now_dt.date().isoformat()
    notifications_on = bool(settings.get("notifications_on", True))
    counts = {"sent": 0, "skipped": 0, "failed": 0}

    configs = [
        ("morning", settings.get("morning_brief", {}), "08:00", build_morning_brief),
        ("evening", settings.get("evening_brief", {}), "20:30", build_evening_review),
    ]

    for kind, cfg, default_time, builder in configs:
        if not isinstance(cfg, dict) or not cfg.get("on", True):
            continue
        raw_time = str(cfg.get("time") or default_time)
        try:
            brief_time = parse_time_hhmm(raw_time) or parse_time_hhmm(default_time)
        except ValueError:
            brief_time = parse_time_hhmm(default_time)
        assert brief_time is not None
        trigger_dt = combine_local(now_dt.date(), brief_time)
        if now_dt < trigger_dt:
            continue

        content = builder(db, now=now_dt)
        content_json = json.dumps(content, ensure_ascii=False)
        shown_iso = format_iso_local(now_dt)

        with db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            state_row = conn.execute(
                "SELECT last_shown, popup_sent_date FROM brief_state WHERE kind = ?",
                (kind,),
            ).fetchone()
            last_shown = state_row["last_shown"] if state_row else ""
            popup_sent_date = state_row["popup_sent_date"] if state_row else ""

            if last_shown != today_str:
                conn.execute(
                    """
                    INSERT INTO briefs (kind, brief_date, shown_at, content_json)
                    VALUES (?, ?, ?, ?)
                    """,
                    (kind, today_str, shown_iso, content_json),
                )
                conn.execute(
                    """
                    INSERT INTO brief_state (kind, last_shown, popup_sent_date)
                    VALUES (?, ?, ?)
                    ON CONFLICT(kind) DO UPDATE SET last_shown = excluded.last_shown
                    """,
                    (kind, today_str, popup_sent_date),
                )
            else:
                latest_brief = conn.execute(
                    "SELECT id FROM briefs WHERE kind = ? AND brief_date = ? ORDER BY id DESC LIMIT 1",
                    (kind, today_str),
                ).fetchone()
                if latest_brief is not None:
                    conn.execute(
                        "UPDATE briefs SET content_json = ? WHERE id = ?",
                        (content_json, latest_brief["id"]),
                    )

            if not send_popups or popup_sent_date == today_str:
                conn.commit()
                continue

            dedupe_key = f"brief:{kind}:{today_str}"
            if conn.execute("SELECT 1 FROM reminder_keys WHERE key = ?", (dedupe_key,)).fetchone():
                conn.execute(
                    "UPDATE brief_state SET popup_sent_date = ? WHERE kind = ?",
                    (today_str, kind),
                )
                conn.commit()
                continue

            if not notifications_on:
                conn.execute(
                    """
                    INSERT INTO reminder_history (
                        task_id, occurrence_date, title, status, reason, channel, fired_at
                    ) VALUES (NULL, ?, ?, 'Skipped', 'Fedora screen notifications are turned OFF', 'notify-send', ?)
                    """,
                    (today_str, content["title"], shown_iso),
                )
                conn.execute(
                    "UPDATE brief_state SET popup_sent_date = ? WHERE kind = ?",
                    (today_str, kind),
                )
                counts["skipped"] += 1
                conn.commit()
                continue

            conn.execute(
                "INSERT INTO reminder_keys (key, fired_at) VALUES (?, ?)",
                (dedupe_key, shown_iso),
            )
            conn.commit()

        res = sender(content["title"], content["body"], urgency="normal", app_name=APP_NAME)
        with db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if res.success:
                conn.execute(
                    "UPDATE brief_state SET popup_sent_date = ? WHERE kind = ?",
                    (today_str, kind),
                )
                conn.execute(
                    """
                    INSERT INTO reminder_history (
                        task_id, occurrence_date, title, status, reason, channel, fired_at
                    ) VALUES (NULL, ?, ?, 'Sent', '', 'notify-send', ?)
                    """,
                    (today_str, content["title"], shown_iso),
                )
                counts["sent"] += 1
            else:
                conn.execute("DELETE FROM reminder_keys WHERE key = ?", (dedupe_key,))
                conn.execute(
                    """
                    INSERT INTO reminder_history (
                        task_id, occurrence_date, title, status, reason, channel, fired_at
                    ) VALUES (NULL, ?, ?, 'Failed', ?, 'notify-send', ?)
                    """,
                    (today_str, content["title"], res.error or "notify-send failed", shown_iso),
                )
                counts["failed"] += 1
            conn.commit()

    return counts


def ensure_in_app_briefs(db: Database, settings: dict[str, Any], *, now: datetime | None = None) -> None:
    """Create/refresh today's Morning Brief and Evening Review cards in DB without triggering OS popups."""
    evaluate_briefs(db, settings, send_popups=False, now=now)
