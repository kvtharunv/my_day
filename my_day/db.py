"""SQLite storage layer for My Day.

One local SQLite database at ~/.local/share/my-day/my-day.db.
Settings live in ~/.config/my-day/settings.json and are merged, never wiped.
"""
from __future__ import annotations

import json
import os
import sqlite3
import uuid
from datetime import date, datetime, time, timedelta
from typing import Optional

from .constants import (
    APP_CONFIG_DIR,
    APP_DATA_DIR,
    DB_PATH,
    SETTINGS_PATH,
    TZ,
    DEFAULT_REMINDER_TIME,
    SCHEDULE_DAYS_AHEAD,
    SCHEDULE_LOOKBACK_DAYS,
)

DEFAULT_SETTINGS = {
    "notifications_on": True,
    "morning_brief": {"on": True, "time": "08:00"},
    "evening_brief": {"on": True, "time": "20:30"},
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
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
CREATE TABLE IF NOT EXISTS task_instances (
    task_id INTEGER NOT NULL,
    occurrence_date TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    completed_at TEXT,
    PRIMARY KEY (task_id, occurrence_date),
    FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS reminder_schedule (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER NOT NULL,
    occurrence_date TEXT NOT NULL,
    fire_at TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'reminder',
    fired INTEGER NOT NULL DEFAULT 0,
    fired_at TEXT,
    FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS reminder_keys (
    key TEXT PRIMARY KEY,
    fired_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reminder_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER,
    occurrence_date TEXT,
    status TEXT NOT NULL,
    reason TEXT,
    fired_at TEXT NOT NULL,
    FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS templates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    tasks_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS brief_state (
    kind TEXT PRIMARY KEY,
    last_shown TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS briefs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    shown_at TEXT NOT NULL,
    content_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_schedule_fire ON reminder_schedule(fire_at, fired);
CREATE INDEX IF NOT EXISTS idx_instances_date ON task_instances(occurrence_date);
CREATE INDEX IF NOT EXISTS idx_history_fired ON reminder_history(fired_at);
"""

WEEKDAY_ALIASES = {
    "mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6,
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
}


def local_now() -> datetime:
    return datetime.now(TZ)


def today_str() -> str:
    return local_now().date().isoformat()


def now_str() -> str:
    return local_now().strftime("%Y-%m-%d %H:%M:%S")


def parse_date(text: str) -> Optional[date]:
    text = (text or "").strip()
    if not text:
        return None
    formats = (
        "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%m/%d/%Y",
        "%d %b", "%b %d", "%d %B", "%B %d",
    )
    for fmt in formats:
        try:
            d = datetime.strptime(text, fmt).date()
            if fmt in ("%d %b", "%b %d", "%d %B", "%B %d"):
                d = d.replace(year=local_now().year)
            return d
        except ValueError:
            continue
    return None


def parse_time(text: str) -> Optional[time]:
    text = (text or "").strip().upper().replace(".", "")
    if not text:
        return None
    for fmt in ("%H:%M", "%H:%M:%S", "%I:%M %p", "%I:%M%p", "%I %p", "%I%p"):
        try:
            return datetime.strptime(text, fmt).time()
        except ValueError:
            continue
    return None


def time_str(t: Optional[time]) -> Optional[str]:
    return t.strftime("%H:%M") if t else None


def occurrence_dates(due_date: date, repeat_mode: str,
                     from_date: date, to_date: date):
    """Yield occurrence dates of a repeating rule inside [from_date, to_date]."""
    if repeat_mode == "once":
        if from_date <= due_date <= to_date:
            yield due_date
        return
    d = max(due_date, from_date)
    if repeat_mode == "daily":
        while d <= to_date:
            yield d
            d += timedelta(days=1)
    elif repeat_mode == "weekdays":
        while d <= to_date:
            if d.weekday() < 5:
                yield d
            d += timedelta(days=1)
    elif repeat_mode == "weekly":
        while d <= to_date:
            yield d
            d += timedelta(weeks=1)


def reminder_fire_at(due_date: date, start_time: Optional[str],
                     reminder_mode: str, custom_minutes: int):
    """Local datetime when the reminder for one occurrence should fire."""
    if start_time:
        pt = parse_time(start_time)
        base = datetime.combine(due_date, pt or time(9, 0), tzinfo=TZ)
    else:
        base = datetime.combine(due_date, time(9, 0), tzinfo=TZ)
    deltas = {
        "at_start": 0,
        "10min": -10,
        "1hour": -60,
        "1day": -24 * 60,
    }
    if reminder_mode == "custom":
        delta = -int(custom_minutes or 0)
    else:
        delta = deltas.get(reminder_mode, 0)
    return base + timedelta(minutes=delta)


class Database:
    def __init__(self, path: str = DB_PATH):
        self.path = path
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.init_db()

    def init_db(self) -> None:
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # ---------------------------------------------------------------- settings
    def load_settings(self) -> dict:
        merged = json.loads(json.dumps(DEFAULT_SETTINGS))
        if not os.path.exists(SETTINGS_PATH):
            return merged
        try:
            with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return merged
        if not isinstance(data, dict):
            return merged
        for key, default in DEFAULT_SETTINGS.items():
            if key in data:
                if isinstance(default, dict) and isinstance(data[key], dict):
                    merged[key] = {**default, **data[key]}
                else:
                    merged[key] = data[key]
        for key, value in data.items():
            if key not in merged:
                merged[key] = value
        return merged

    def save_settings(self, settings: dict) -> dict:
        os.makedirs(APP_CONFIG_DIR, exist_ok=True)
        tmp = SETTINGS_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(settings, f, indent=2)
        os.replace(tmp, SETTINGS_PATH)
        return settings

    def update_settings(self, patch: dict) -> dict:
        """Merge a partial patch into settings - never wipes other keys."""
        settings = self.load_settings()
        for key, value in patch.items():
            if isinstance(value, dict) and isinstance(settings.get(key), dict):
                settings[key] = {**settings[key], **value}
            else:
                settings[key] = value
        return self.save_settings(settings)

    # ---------------------------------------------------------------- tasks
    def add_task(self, fields: dict) -> int:
        fields = dict(fields)
        fields.setdefault("notes", "")
        fields.setdefault("series_id", None)
        fields.setdefault("created_at", now_str())
        if fields.get("repeat_mode", "once") != "once" and not fields.get("series_id"):
            fields["series_id"] = uuid.uuid4().hex
        cur = self.conn.execute(
            """INSERT INTO tasks
               (title, notes, due_date, start_time, priority, important,
                task_type, call_person, call_phone, repeat_mode, reminder_mode,
                custom_minutes, created_at, series_id)
               VALUES (:title, :notes, :due_date, :start_time, :priority,
                       :important, :task_type, :call_person, :call_phone,
                       :repeat_mode, :reminder_mode, :custom_minutes,
                       :created_at, :series_id)""",
            fields,
        )
        task_id = cur.lastrowid
        self.conn.commit()
        task = self.get_task(task_id)
        today = local_now().date()
        self.ensure_schedules(task, today - timedelta(days=SCHEDULE_LOOKBACK_DAYS),
                              today + timedelta(days=SCHEDULE_DAYS_AHEAD))
        return task_id

    def get_task(self, task_id: int) -> Optional[dict]:
        row = self.conn.execute(
            "SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return dict(row) if row else None

    def update_task(self, task_id: int, fields: dict) -> None:
        if not fields:
            return
        cols = ", ".join(f"{k} = :{k}" for k in fields)
        fields["id"] = task_id
        self.conn.execute(f"UPDATE tasks SET {cols} WHERE id = :id", fields)
        self.conn.commit()
        task = self.get_task(task_id)
        today = local_now().date()
        # Drop stale unfired reminders for this task (e.g. date/time changed);
        # snoozes are kept, then ensure_schedules re-inserts what's missing.
        self.conn.execute(
            "DELETE FROM reminder_schedule WHERE task_id=? AND kind='reminder' "
            "AND fired = 0", (task_id,))
        self.conn.commit()
        self.ensure_schedules(task, today, today + timedelta(days=SCHEDULE_DAYS_AHEAD))

    def delete_task(self, task_id: int) -> None:
        self.conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        self.conn.commit()

    def all_tasks(self) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM tasks ORDER BY due_date, start_time, title").fetchall()
        return [dict(r) for r in rows]

    # ---------------------------------------------------------------- instances
    def instance_status(self, task_id: int, d: date) -> Optional[str]:
        row = self.conn.execute(
            "SELECT status FROM task_instances WHERE task_id=? AND occurrence_date=?",
            (task_id, d.isoformat())).fetchone()
        if row:
            return row["status"]
        task = self.get_task(task_id)
        if not task:
            return None
        # Virtual pending occurrence: is this date part of the rule?
        occ = any(od == d for od in occurrence_dates(
            self._parse_date(task["due_date"]), task["repeat_mode"], d, d))
        return "pending" if occ else None

    def set_instance(self, task_id: int, d: date, status: str,
                     completed_at: Optional[str] = None) -> None:
        d_iso = d.isoformat()
        existing = self.conn.execute(
            "SELECT 1 FROM task_instances WHERE task_id=? AND occurrence_date=?",
            (task_id, d_iso)).fetchone()
        if existing:
            self.conn.execute(
                "UPDATE task_instances SET status=?, completed_at=? "
                "WHERE task_id=? AND occurrence_date=?",
                (status, completed_at, task_id, d_iso))
        else:
            self.conn.execute(
                "INSERT INTO task_instances (task_id, occurrence_date, status, completed_at) "
                "VALUES (?, ?, ?, ?)",
                (task_id, d_iso, status, completed_at))
        self.conn.commit()

    def tasks_for_date(self, d: date, include_done: bool = True,
                       include_skipped: bool = False,
                       include_dismissed: bool = False) -> list[dict]:
        """Tasks occurring on date d, each with 'instance_status' and sort key."""
        d_iso = d.isoformat()
        rows = self.conn.execute("SELECT * FROM tasks").fetchall()
        out = []
        for row in rows:
            task = dict(row)
            st = self.instance_status(task["id"], d)
            if st is None:
                continue
            if st == "done" and not include_done:
                continue
            if st == "skipped" and not include_skipped:
                continue
            task["instance_status"] = st
            out.append(task)
        out.sort(key=lambda t: (t["start_time"] or "", t["title"].lower()))
        return out

    def open_task_count(self, d: date) -> int:
        count = 0
        for t in self.tasks_for_date(d, include_done=False,
                                    include_skipped=False):
            count += 1
        return count

    def date_fully_completed(self, d: date) -> bool:
        tasks = self.tasks_for_date(d, include_done=True, include_skipped=False)
        if not tasks:
            return False
        return all(t["instance_status"] == "done" for t in tasks)

    def completed_today(self) -> list[dict]:
        """Completed task instances for today, with task info."""
        d = local_now().date()
        rows = self.conn.execute(
            """SELECT ti.*, t.title, t.notes, t.task_type, t.call_person
               FROM task_instances ti JOIN tasks t ON t.id = ti.task_id
               WHERE ti.occurrence_date = ? AND ti.status = 'done'
               ORDER BY ti.completed_at""", (d.isoformat(),)).fetchall()
        return [dict(r) for r in rows]

    def overdue_pending(self) -> list[dict]:
        """Pending occurrences with dates before today."""
        today = local_now().date()
        out = []
        for task in self.all_tasks():
            due = self._parse_date(task["due_date"])
            if not due or due >= today:
                continue
            # walk occurrence dates up to yesterday; find pending ones
            for od in occurrence_dates(due, task["repeat_mode"],
                                       task["due_date"] and due, today - timedelta(days=1)):
                st = self.instance_status(task["id"], od)
                if st in (None, "done", "skipped"):
                    continue
                task["instance_status"] = st
                task["occurrence_date"] = od
                out.append(task)
                break
        out.sort(key=lambda t: t["occurrence_date"])
        return out

    @staticmethod
    def _parse_date(value: str) -> Optional[date]:
        return parse_date(value)

    # ---------------------------------------------------------------- schedules
    def ensure_schedules(self, task: dict, from_date: date, to_date: date) -> None:
        """Insert missing reminder rows for occurrence dates in [from, to].

        Never deletes rows here: snoozes and 10-minute important repeats keep
        working, and past unfired rows survive for "offline catch-up" firing.
        """
        if task["reminder_mode"] == "none":
            return
        tid = task["id"]
        due = parse_date(task["due_date"])
        for d in occurrence_dates(due, task["repeat_mode"], from_date, to_date):
            fire = reminder_fire_at(d, task["start_time"], task["reminder_mode"],
                                    task["custom_minutes"])
            fire_s = fire.strftime("%Y-%m-%d %H:%M:%S")
            exists = self.conn.execute(
                "SELECT 1 FROM reminder_schedule WHERE task_id=? AND occurrence_date=? "
                "AND fire_at=? AND kind='reminder'",
                (tid, d.isoformat(), fire_s)).fetchone()
            if not exists:
                self.conn.execute(
                    "INSERT INTO reminder_schedule (task_id, occurrence_date, fire_at, kind, fired)"
                    " VALUES (?, ?, ?, 'reminder', 0)",
                    (tid, d.isoformat(), fire_s))
        self.conn.commit()

    def due_schedules(self, now_str: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM reminder_schedule WHERE fired = 0 AND fire_at <= ? "
            "ORDER BY fire_at, id", (now_str,)).fetchall()
        return [dict(r) for r in rows]

    def mark_fired(self, schedule_id: int, fired_at: str) -> None:
        self.conn.execute(
            "UPDATE reminder_schedule SET fired = 1, fired_at = ? WHERE id = ?",
            (fired_at, schedule_id))
        self.conn.commit()

    def insert_schedule(self, task_id: int, occurrence_date, fire_at: str,
                        kind: str = "reminder") -> None:
        if not isinstance(occurrence_date, date):
            occurrence_date = parse_date(occurrence_date)
        self.conn.execute(
            "INSERT INTO reminder_schedule (task_id, occurrence_date, fire_at, kind, fired)"
            " VALUES (?, ?, ?, ?, 0)",
            (task_id, occurrence_date.isoformat(), fire_at, kind))
        self.conn.commit()

    def delete_schedules_for_instance(self, task_id: int,
                                      occurrence_date: date,
                                      keep_kind: Optional[str] = None) -> None:
        if keep_kind:
            self.conn.execute(
                "DELETE FROM reminder_schedule WHERE task_id=? AND occurrence_date=? "
                "AND kind <> ? AND fired = 0",
                (task_id, occurrence_date.isoformat(), keep_kind))
        else:
            self.conn.execute(
                "DELETE FROM reminder_schedule WHERE task_id=? AND occurrence_date=? "
                "AND fired = 0",
                (task_id, occurrence_date.isoformat()))
        self.conn.commit()

    # ------------------------------------------------------------- reminder keys
    def key_exists(self, key: str) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM reminder_keys WHERE key = ?", (key,)).fetchone()
        return row is not None

    def insert_key(self, key: str, fired_at: str) -> None:
        self.conn.execute(
            "INSERT OR IGNORE INTO reminder_keys (key, fired_at) VALUES (?, ?)",
            (key, fired_at))
        self.conn.commit()

    # ------------------------------------------------------------- reminder history
    def record_history(self, task_id: Optional[int], occurrence_date: Optional[date],
                       status: str, reason: str, fired_at: str) -> None:
        self.conn.execute(
            "INSERT INTO reminder_history (task_id, occurrence_date, status, reason, fired_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (task_id, occurrence_date.isoformat() if occurrence_date else None,
             status, reason, fired_at))
        self.conn.commit()

    def history(self, limit: int = 200) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM reminder_history ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    # ---------------------------------------------------------------- templates
    def add_template(self, name: str, tasks_json: str) -> int:
        cur = self.conn.execute(
            "INSERT INTO templates (name, created_at, tasks_json) VALUES (?, ?, ?)",
            (name, now_str(), tasks_json))
        self.conn.commit()
        return cur.lastrowid

    def list_templates(self) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM templates ORDER BY name").fetchall()
        return [dict(r) for r in rows]

    def delete_template(self, tid: int) -> None:
        self.conn.execute("DELETE FROM templates WHERE id = ?", (tid,))
        self.conn.commit()

    # ---------------------------------------------------------------- briefs
    def get_brief_state(self, kind: str) -> Optional[dict]:
        row = self.conn.execute(
            "SELECT * FROM brief_state WHERE kind = ?", (kind,)).fetchone()
        return dict(row) if row else None

    def set_brief_state(self, kind: str, last_shown: str) -> None:
        self.conn.execute(
            "INSERT INTO brief_state (kind, last_shown) VALUES (?, ?) "
            "ON CONFLICT(kind) DO UPDATE SET last_shown = excluded.last_shown",
            (kind, last_shown))
        self.conn.commit()

    def add_brief(self, kind: str, content_json: str) -> None:
        self.conn.execute(
            "INSERT INTO briefs (kind, shown_at, content_json) VALUES (?, ?, ?)",
            (kind, now_str(), content_json))
        self.conn.commit()

    def list_briefs(self, limit: int = 50) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM briefs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    def close(self) -> None:
        self.conn.close()
