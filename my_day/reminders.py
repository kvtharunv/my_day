"""Headless and in-app reminder engine, snooze/dismiss, and morning/evening briefs."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Callable

from .constants import (
    APP_NAME,
    IMPORTANT_REPEAT_MINUTES,
    PRIORITY_RANK,
    REMINDER_NONE,
    REPEAT_ONCE,
    TYPE_CALL,
)
from .db import Database, TaskOccurrence, TaskRecord, occurs_on
from .notify import NotifyResult, send_desktop_notification
from .settings import SettingsStore
from .timeutil import (
    combine_local,
    format_iso_local,
    format_time_12h,
    now_local,
    parse_date,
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
    briefs_sent: int = 0
    briefs_skipped: int = 0
    briefs_failed: int = 0


@dataclass
class ActiveReminderCard:
    """Data rendered in an in-app screen-reminder card on the Today page."""

    task: TaskRecord
    occurrence_date: str
    fire_at: str
    snoozed_until: str | None
    fired_count: int
    is_due_or_active: bool


def _format_notification_body(task: TaskRecord) -> str:
    time_part = format_time_12h(task.start_time) if task.start_time else "No time set"
    if task.task_type == TYPE_CALL:
        if task.call_person:
            return f"Call {task.call_person} ({time_part})" if task.start_time else f"Call {task.call_person}"
        return f"Call ({time_part})" if task.start_time else "Call"
    return f"{time_part} ({task.due_date})" if not task.start_time else f"{time_part}"


def _candidate_occurrences_for_reminders(db: Database, now_dt: datetime) -> list[TaskOccurrence]:
    today_d = now_dt.date()
    today_str = today_d.isoformat()
    lookahead_dates = [today_d + timedelta(days=offset) for offset in (0, 1, 2)]
    lookahead_end_str = lookahead_dates[-1].isoformat()

    with db.connect() as conn:
        tasks = [
            db._row_to_task(r)
            for r in conn.execute(
                """
                SELECT * FROM tasks
                WHERE reminder_mode != 'none'
                  AND due_date <= ?
                """,
                (lookahead_end_str,),
            ).fetchall()
        ]
        inst_rows = conn.execute("SELECT task_id, occurrence_date, status, completed_at FROM task_instances").fetchall()
        existing_states = conn.execute(
            "SELECT task_id, occurrence_date FROM reminder_state WHERE dismissed = 0"
        ).fetchall()

    inst_map = {(int(r["task_id"]), r["occurrence_date"]): r for r in inst_rows}
    seen_pairs: set[tuple[int, str]] = set()
    result: list[TaskOccurrence] = []

    def add_pair(task: TaskRecord, occ_str: str) -> None:
        key = (task.id, occ_str)
        if key in seen_pairs:
            return
        seen_pairs.add(key)
        inst = inst_map.get(key)
        status = inst["status"] if inst else "open"
        if status in ("done", "skipped"):
            return
        result.append(TaskOccurrence(task=task, occurrence_date=occ_str, status="open"))

    task_by_id = {t.id: t for t in tasks}
    for st_row in existing_states:
        t = task_by_id.get(int(st_row["task_id"]))
        if t is not None:
            add_pair(t, st_row["occurrence_date"])

    for task in tasks:
        if task.repeat_mode == REPEAT_ONCE:
            if task.due_date <= lookahead_end_str:
                add_pair(task, task.due_date)
        else:
            for d in lookahead_dates:
                if occurs_on(task, d):
                    add_pair(task, d.isoformat())

    # Sort deterministically by date then task id
    result.sort(key=lambda o: (o.occurrence_date, o.task.id))
    return result


def _recent_identical_skip(conn, task_id: int | None, occ_date: str | None, reason: str, now_dt: datetime) -> bool:
    if task_id is None:
        return False
    row = conn.execute(
        """
        SELECT status, reason, fired_at FROM reminder_history
        WHERE task_id = ? AND COALESCE(occurrence_date, '') = ?
        ORDER BY id DESC LIMIT 1
        """,
        (task_id, occ_date or ""),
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
    """Evaluate all due task reminders and daily briefs, firing notify-send with dedupe."""
    now_dt = now_local(now)
    settings = settings_store.load()
    notifications_on = bool(settings.get("notifications_on", True))
    summary = ReminderCheckSummary()

    candidates = _candidate_occurrences_for_reminders(db, now_dt)

    for occ in candidates:
        task = occ.task
        occ_date = occ.occurrence_date

        with db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            inst_row = conn.execute(
                "SELECT status FROM task_instances WHERE task_id = ? AND occurrence_date = ?",
                (task.id, occ_date),
            ).fetchone()
            if inst_row and inst_row["status"] in ("done", "skipped"):
                conn.rollback()
                continue

            state = db.ensure_occurrence_reminder_state(conn, task, occ_date)
            if state is None or int(state["dismissed"]) != 0:
                conn.rollback()
                continue

            fire_dt = parse_iso_local(state["fire_at"])
            if fire_dt is None or now_dt < fire_dt:
                conn.rollback()
                continue

            fired_count = int(state["fired_count"] or 0)
            snoozed_until = state["snoozed_until"]
            snooze_seq = int(state["snooze_seq"] or 0)
            generation = int(state["generation"] or 1)

            # Normal task fires once per initial trigger or snooze trigger
            if not task.important and fired_count > 0 and not snoozed_until:
                conn.rollback()
                continue

            dedupe_key = f"rem:{task.id}:{occ_date}:g{generation}:s{snooze_seq}:n{fired_count}"
            already = conn.execute(
                "SELECT 1 FROM reminder_keys WHERE key = ?",
                (dedupe_key,),
            ).fetchone()
            if already is not None:
                conn.rollback()
                continue

            if not notifications_on:
                reason = "Fedora screen notifications are turned OFF"
                if not _recent_identical_skip(conn, task.id, occ_date, reason, now_dt):
                    conn.execute(
                        """
                        INSERT INTO reminder_history (
                            task_id, occurrence_date, title, status, reason, channel, fired_at
                        ) VALUES (?, ?, ?, 'Skipped', ?, 'notify-send', ?)
                        """,
                        (task.id, occ_date, task.title, reason, format_iso_local(now_dt)),
                    )
                    summary.skipped += 1
                conn.commit()
                continue

            # Claim dedupe key before invoking external notify-send
            conn.execute(
                "INSERT INTO reminder_keys (key, fired_at) VALUES (?, ?)",
                (dedupe_key, format_iso_local(now_dt)),
            )
            conn.commit()

        # Send outside write lock
        urgency = "critical" if task.important else "normal"
        body = _format_notification_body(task)
        res = sender(task.title, body, urgency=urgency, app_name=APP_NAME)

        with db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if res.success:
                new_fired_count = fired_count + 1
                next_fire_iso = state["fire_at"]
                if task.important:
                    next_fire_iso = format_iso_local(now_dt + timedelta(minutes=IMPORTANT_REPEAT_MINUTES))
                conn.execute(
                    """
                    UPDATE reminder_state
                    SET fire_at = ?, snoozed_until = NULL, fired_count = ?, last_fired_at = ?
                    WHERE task_id = ? AND occurrence_date = ?
                    """,
                    (
                        next_fire_iso,
                        new_fired_count,
                        format_iso_local(now_dt),
                        task.id,
                        occ_date,
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO reminder_history (
                        task_id, occurrence_date, title, status, reason, channel, fired_at
                    ) VALUES (?, ?, ?, 'Sent', '', 'notify-send', ?)
                    """,
                    (task.id, occ_date, task.title, format_iso_local(now_dt)),
                )
                summary.sent += 1
            else:
                # Release claim so a later fixed attempt can still deliver, and record Failed!
                conn.execute("DELETE FROM reminder_keys WHERE key = ?", (dedupe_key,))
                conn.execute(
                    """
                    INSERT INTO reminder_history (
                        task_id, occurrence_date, title, status, reason, channel, fired_at
                    ) VALUES (?, ?, ?, 'Failed', ?, 'notify-send', ?)
                    """,
                    (
                        task.id,
                        occ_date,
                        task.title,
                        res.error or "notify-send failed",
                        format_iso_local(now_dt),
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


def snooze_reminder(
    db: Database,
    task_id: int,
    occurrence_date: str,
    choice: str | int,
    *,
    now: datetime | None = None,
) -> datetime:
    """Snooze an occurrence's reminder separately from the task's date/time."""
    now_dt = now_local(now)
    occ_str = parse_date(occurrence_date).isoformat()

    if choice == "10m" or choice == 10:
        target_dt = now_dt + timedelta(minutes=10)
    elif choice == "1h" or choice == 60:
        target_dt = now_dt + timedelta(hours=1)
    elif choice == "tomorrow":
        tmrw = now_dt.date() + timedelta(days=1)
        target_dt = combine_local(tmrw, "09:00")
    elif isinstance(choice, int):
        target_dt = now_dt + timedelta(minutes=max(1, choice))
    else:
        raise ValueError(f"Unsupported snooze choice: {choice!r}")

    target_iso = format_iso_local(target_dt)
    with db.connect() as conn:
        task_row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if task_row is None:
            raise ValueError(f"Task {task_id} not found")
        task = db._row_to_task(task_row)
        state = conn.execute(
            "SELECT * FROM reminder_state WHERE task_id = ? AND occurrence_date = ?",
            (task_id, occ_str),
        ).fetchone()
        if state is None:
            base_dt = compute_reminder_fire_at(
                occ_str,
                task.start_time,
                task.reminder_mode,
                task.custom_minutes,
                task.reminder_custom_at,
            ) or now_dt
            conn.execute(
                """
                INSERT INTO reminder_state (
                    task_id, occurrence_date, fire_at, base_fire_at,
                    snoozed_until, dismissed, fired_count, last_fired_at,
                    snooze_seq, generation
                ) VALUES (?, ?, ?, ?, ?, 0, 0, NULL, 1, 1)
                """,
                (task_id, occ_str, target_iso, format_iso_local(base_dt), target_iso),
            )
        else:
            conn.execute(
                """
                UPDATE reminder_state
                SET fire_at = ?, snoozed_until = ?, dismissed = 0,
                    snooze_seq = snooze_seq + 1
                WHERE task_id = ? AND occurrence_date = ?
                """,
                (target_iso, target_iso, task_id, occ_str),
            )
    return target_dt


def dismiss_reminder(db: Database, task_id: int, occurrence_date: str) -> None:
    """Dismiss a reminder for this occurrence so it stops repeating without deleting the task."""
    occ_str = parse_date(occurrence_date).isoformat()
    with db.connect() as conn:
        state = conn.execute(
            "SELECT 1 FROM reminder_state WHERE task_id = ? AND occurrence_date = ?",
            (task_id, occ_str),
        ).fetchone()
        if state is not None:
            conn.execute(
                "UPDATE reminder_state SET dismissed = 1, snoozed_until = NULL WHERE task_id = ? AND occurrence_date = ?",
                (task_id, occ_str),
            )
        else:
            task_row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if task_row is not None:
                now_iso = format_iso_local(now_local())
                conn.execute(
                    """
                    INSERT INTO reminder_state (
                        task_id, occurrence_date, fire_at, base_fire_at,
                        snoozed_until, dismissed, fired_count, last_fired_at,
                        snooze_seq, generation
                    ) VALUES (?, ?, ?, ?, NULL, 1, 0, NULL, 0, 1)
                    """,
                    (task_id, occ_str, now_iso, now_iso),
                )


def get_active_reminder_cards(db: Database, *, now: datetime | None = None) -> list[ActiveReminderCard]:
    """Return due or already-fired un-dismissed open reminders to display as in-app cards."""
    now_dt = now_local(now)
    candidates = _candidate_occurrences_for_reminders(db, now_dt)
    cards: list[ActiveReminderCard] = []

    with db.connect() as conn:
        for occ in candidates:
            state = db.ensure_occurrence_reminder_state(conn, occ.task, occ.occurrence_date)
            if state is None or int(state["dismissed"]) != 0:
                continue
            fire_dt = parse_iso_local(state["fire_at"])
            fired_count = int(state["fired_count"] or 0)
            is_due = fire_dt is not None and now_dt >= fire_dt
            # Show card when due right now OR already fired and waiting for user Done/Snooze/Dismiss
            if is_due or fired_count > 0:
                cards.append(
                    ActiveReminderCard(
                        task=occ.task,
                        occurrence_date=occ.occurrence_date,
                        fire_at=state["fire_at"],
                        snoozed_until=state["snoozed_until"],
                        fired_count=fired_count,
                        is_due_or_active=True,
                    )
                )
        conn.commit()
    return cards


def _pick_top_focus(today_occs: list[TaskOccurrence], pending_occs: list[TaskOccurrence]) -> dict[str, Any] | None:
    open_today = [o for o in today_occs if o.is_open]
    pool = open_today if open_today else pending_occs
    if not pool:
        return None

    def rank(occ: TaskOccurrence) -> tuple:
        t = occ.task
        # Important first -> earliest start_time among important -> highest priority -> earliest start_time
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
    """Compute today's Morning Brief metrics from current DB state."""
    today_d = today_local(now)
    today_occs = db.get_tasks_for_date(today_d)
    pending_occs = db.get_pending_past_tasks(today_d)

    scheduled_today = [o for o in today_occs if not o.is_skipped]
    open_today = [o for o in scheduled_today if o.is_open]
    calls_today = [o for o in open_today if o.task.task_type == TYPE_CALL]
    focus = _pick_top_focus(today_occs, pending_occs)

    focus_line = "No open tasks yet"
    if focus:
        t_part = f" at {format_time_12h(focus['time'])}" if focus["time"] else ""
        focus_line = f"{focus['title']}{t_part}"

    body = (
        f"{len(open_today)} open task(s) today ({len(scheduled_today)} total) · "
        f"{len(calls_today)} call(s) · {len(pending_occs)} pending from before. "
        f"Top focus: {focus_line}."
    )
    return {
        "title": "My Day — Morning brief",
        "date": today_d.isoformat(),
        "tasks_today_total": len(scheduled_today),
        "tasks_today_open": len(open_today),
        "calls_today": len(calls_today),
        "pending_past": len(pending_occs),
        "focus": focus,
        "body": body,
    }


def build_evening_review(db: Database, *, now: datetime | None = None) -> dict[str, Any]:
    """Compute today's Evening Review metrics from current DB state."""
    today_d = today_local(now)
    today_occs = db.get_tasks_for_date(today_d)
    scheduled = [o for o in today_occs if not o.is_skipped]
    completed = [o for o in scheduled if o.is_done]
    unfinished = [o for o in scheduled if o.is_open]
    unfinished_once = [o for o in unfinished if o.task.repeat_mode == REPEAT_ONCE]

    progress_text = f"{len(completed)} of {len(scheduled)} completed today"
    body = f"{progress_text}. {len(unfinished)} unfinished ({len(unfinished_once)} one-time movable to tomorrow)."
    return {
        "title": "My Day — Evening review",
        "date": today_d.isoformat(),
        "completed_count": len(completed),
        "total_count": len(scheduled),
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
    import json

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
                # Keep today's in-app brief card fresh with latest progress/tasks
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
