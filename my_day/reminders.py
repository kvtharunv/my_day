"""Headless reminder checker.

Runs as `my-day --check-reminders` (once per minute from the systemd --user
timer) and also from the app on startup. No Qt, no display required - pure
SQLite + notify-send, safe to run headless.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, time, timedelta
from typing import Callable, Optional, Tuple

from . import notify
from .constants import DB_PATH, TZ
from .db import Database, local_now, now_str, parse_date


def local_now() -> datetime:
    return datetime.now(TZ)


def _task_body(task: dict) -> str:
    if task["task_type"] == "Call" and task["call_person"]:
        return f"Call {task['call_person']}"
    if task["start_time"]:
        return task["start_time"]
    return task["due_date"]


def _important_repeat(db: Database, schedule: dict, task: dict,
                      instance_status: str, now: datetime, fired_at: str) -> None:
    """Important tasks re-fire every 10 minutes until Done/Snooze/Dismiss."""
    if not task["important"] or instance_status != "pending":
        return
    next_fire = (now + timedelta(minutes=10)).strftime("%Y-%m-%d %H:%M:%S")
    db.insert_schedule(task["id"],
                       parse_date(schedule["occurrence_date"]),
                       next_fire, kind="reminder")


def run_checker(send_notification: Optional[Callable[[str, str], Tuple]] = None,
                db_path: str = DB_PATH) -> list[dict]:
    """Find due reminders and send one popup per occurrence.

    Returns a list of result dicts (for tests / CLI output).
    send_notification(title, body) -> (ok, error). Defaults to real notify-send.
    """
    from .db import Database as _DB  # local import keeps CLI import cheap
    db = _DB(db_path)
    if send_notification is None:
        send_notification = notify.send  # type: ignore[assignment]

    settings = db.load_settings()
    notifications_on = bool(settings.get("notifications_on", True))
    now = local_now()
    now_s = now_str()
    today = now.date()
    results: list[dict] = []

    # 1. Make sure reminder rows exist for today (and tomorrow, for 1-day-before
    #    reminders) for every repeating/one-off task. We only insert missing
    #    rows - nothing is deleted here, so snoozes and offline catch-up rows
    #    survive.
    for task in db.all_tasks():
        if task["reminder_mode"] == "none":
            continue
        db.ensure_schedules(task,
                            today - timedelta(days=0),
                            today + timedelta(days=1))

    # 2. Process due reminders.
    due = db.due_schedules(now_s)
    for schedule in due:
        key = f"reminder:{schedule['task_id']}:{schedule['occurrence_date']}:" \
              f"{schedule['fire_at']}"

        # Dedupe: same fire slot already processed this (or an earlier) run.
        if db.key_exists(key):
            results.append({
                "schedule_id": schedule["id"], "task_id": schedule["task_id"],
                "status": "Skipped", "reason": "already fired this minute",
            })
            continue

        task = db.get_task(schedule["task_id"])
        if not task:
            db.insert_key(key, now_s)
            results.append({"schedule_id": schedule["id"],
                            "status": "Skipped", "reason": "task deleted"})
            continue

        occ_date = parse_date(schedule["occurrence_date"])
        instance_status = db.instance_status(schedule["task_id"], occ_date) \
            if occ_date else "pending"

        # Notifications OFF -> record Skipped, but do NOT consume the fire
        # slot: turning notifications ON later must fire it exactly once.
        if not notifications_on:
            db.record_history(schedule["task_id"], occ_date, "Skipped",
                              "notifications disabled", now_s)
            results.append({
                "schedule_id": schedule["id"], "task_id": schedule["task_id"],
                "status": "Skipped", "reason": "notifications disabled",
            })
            continue

        # Done / skipped occurrences never fire a popup.
        if instance_status == "done":
            db.insert_key(key, now_s)
            db.record_history(schedule["task_id"], occ_date, "Skipped",
                              "already completed", now_s)
            results.append({
                "schedule_id": schedule["id"], "task_id": schedule["task_id"],
                "status": "Skipped", "reason": "already completed",
            })
            continue
        if instance_status == "skipped":
            db.insert_key(key, now_s)
            db.record_history(schedule["task_id"], occ_date, "Skipped",
                              "occurrence skipped", now_s)
            results.append({
                "schedule_id": schedule["id"], "task_id": schedule["task_id"],
                "status": "Skipped", "reason": "occurrence skipped",
            })
            continue

        # 3. Send one popup. A notify-send failure is recorded as Failed -
        #    never swallowed, never crashed.
        title = task["title"]
        body = _task_body(task)
        try:
            ok, error = send_notification(title, body)
        except Exception as exc:  # pragma: no cover - defensive
            ok, error = False, f"notifier raised: {exc}"
        db.insert_key(key, now_s)
        if ok:
            db.record_history(schedule["task_id"], occ_date, "Sent", "", now_s)
            results.append({
                "schedule_id": schedule["id"], "task_id": schedule["task_id"],
                "status": "Sent", "title": title, "body": body,
            })
        else:
            db.record_history(schedule["task_id"], occ_date, "Failed", error, now_s)
            results.append({
                "schedule_id": schedule["id"], "task_id": schedule["task_id"],
                "status": "Failed", "reason": error,
            })

        # 4. Important tasks repeat every 10 minutes until Done/Snooze/Dismiss.
        _important_repeat(db, schedule, task, instance_status, now, now_s)

    # 5. Morning / evening briefs (once per day; missed runs show on first
    #    login that day because brief_state tracks the last shown date).
    _check_briefs(db, now, settings, send_notification)

    db.conn.commit()
    return results


def _check_briefs(db: Database, now: datetime, settings: dict,
                  send_notification: Callable[[str, str], Tuple]) -> None:
    today = now.date().isoformat()
    for kind, default_time in (("morning", "08:00"), ("evening", "20:30")):
        cfg = settings.get(f"{kind}_brief", {}) or {}
        if not cfg.get("on"):
            continue
        state = db.get_brief_state(kind)
        if state and state.get("last_shown") == today:
            continue  # already shown today
        try:
            hh, mm = str(cfg.get("time", default_time)).split(":")
            start = datetime.combine(now.date(),
                                     time(int(hh), int(mm)), tzinfo=TZ)
        except (ValueError, TypeError):
            start = datetime.combine(now.date(),
                                     time(8, 0), tzinfo=TZ)
        if now < start:
            continue  # not yet time today

        content = _build_brief(db, kind, now)
        title = f"My Day - {'Morning' if kind == 'morning' else 'Evening'} brief"
        ok, error = send_notification(title, content["body"])
        db.add_brief(kind, json.dumps(content))  # type: ignore[name-defined]
        db.record_history(None, None, "Sent" if ok else "Failed",
                          "" if ok else error, now_str())
        db.set_brief_state(kind, today)


def _build_brief(db: Database, kind: str, now: datetime) -> dict:
    today = now.date()
    today_tasks = db.tasks_for_date(today, include_done=True)
    pending_today = [t for t in today_tasks if t["instance_status"] == "pending"]
    done_today = [t for t in today_tasks if t["instance_status"] == "done"]
    calls_today = [t for t in pending_today if t["task_type"] == "Call"]
    past = db.overdue_pending()
    prio_order = {"high": 0, "normal": 1, "low": 2}
    focus = None
    candidates = pending_today + past
    if candidates:
        focus = sorted(candidates,
                       key=lambda t: (prio_order.get(t["priority"], 1),
                                      t["start_time"] or "99:99"))[0]
    if kind == "morning":
        body = (f"{len(today_tasks)} tasks scheduled for today "
                f"({len(done_today)} completed). "
                f"{len(calls_today)} call(s) today. "
                f"{len(past)} pending task(s) from before today.")
        if focus:
            body += f" Top focus: {focus['title']}."
        content = {"title": title_morning(), "body": body,
                   "tasks_today": len(today_tasks),
                   "calls_today": len(calls_today),
                   "pending_past": len(past),
                   "focus": focus["title"] if focus else None}
    else:
        body = (f"{len(done_today)} of {len(today_tasks)} tasks completed today.")
        unfinished = [t for t in today_tasks if t["instance_status"] == "pending"]
        if unfinished:
            body += f" {len(unfinished)} unfinished - move them to tomorrow from the Today page."
        content = {"title": title_evening(), "body": body,
                   "completed_today": len(done_today),
                   "total_today": len(today_tasks),
                   "unfinished": len(unfinished)}
    return content


def title_morning() -> str:
    return "My Day - Morning brief"


def title_evening() -> str:
    return "My Day - Evening brief"


import json  # noqa: E402  (used by _check_briefs)


def main() -> int:
    results = run_checker()
    sent = sum(1 for r in results if r["status"] == "Sent")
    skipped = sum(1 for r in results if r["status"] == "Skipped")
    failed = sum(1 for r in results if r["status"] == "Failed")
    print(f"My Day checker: {sent} sent, {skipped} skipped, {failed} failed")
    for r in results:
        print(f"  {r['status']}: {r.get('reason') or r.get('title', '')}")
    return 0 if not failed else 0


if __name__ == "__main__":
    sys.exit(main())
