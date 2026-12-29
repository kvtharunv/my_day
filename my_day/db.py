"""SQLite persistence layer for My Day (local-only, Asia/Kolkata dates)."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterator

from .constants import (
    PRIORITY_HIGH,
    PRIORITY_LOW,
    PRIORITY_NORMAL,
    PRIORITY_RANK,
    REMINDER_NONE,
    REPEAT_DAILY,
    REPEAT_ONCE,
    REPEAT_WEEKDAYS,
    REPEAT_WEEKLY,
    TYPE_TASK,
    get_db_path,
)
from .timeutil import (
    compute_reminder_fire_at,
    date_for_dt,
    format_iso_local,
    now_local,
    parse_date,
    parse_iso_local,
    today_local,
)


@dataclass
class TaskRecord:
    """Task definition row."""

    id: int
    title: str
    notes: str
    due_date: str
    start_time: str | None
    priority: str
    important: bool
    task_type: str
    call_person: str
    call_phone: str
    repeat_mode: str
    reminder_mode: str
    custom_minutes: int
    reminder_custom_at: str | None
    created_at: str
    updated_at: str
    series_id: str | None = None


@dataclass
class TaskOccurrence:
    """A task evaluated for a specific local calendar occurrence_date."""

    task: TaskRecord
    occurrence_date: str
    status: str  # 'open' | 'done' | 'skipped'
    completed_at: str | None = None

    @property
    def is_done(self) -> bool:
        return self.status == "done"

    @property
    def is_skipped(self) -> bool:
        return self.status == "skipped"

    @property
    def is_open(self) -> bool:
        return self.status == "open"


@dataclass
class TemplateApplyResult:
    """Outcome of applying a routine template to a target date or weekdays."""

    template_name: str
    target_dates: list[str]
    created_titles: list[str]
    skipped_titles: list[str]


def occurs_on(task: TaskRecord, day: date | str) -> bool:
    """Return True if task rule generates an occurrence on local date `day`."""
    target = parse_date(day)
    anchor = parse_date(task.due_date)
    if target < anchor:
        return False
    mode = task.repeat_mode or REPEAT_ONCE
    if mode == REPEAT_ONCE:
        return target == anchor
    if mode == REPEAT_DAILY:
        return True
    if mode == REPEAT_WEEKDAYS:
        return target.weekday() < 5  # Mon=0..Fri=4; False on Sat=5, Sun=6
    if mode == REPEAT_WEEKLY:
        return (target - anchor).days % 7 == 0
    return target == anchor


def _sort_occurrence_key(occ: TaskOccurrence) -> tuple:
    t = occ.task
    has_time = 0 if t.start_time else 1
    time_val = t.start_time or "99:99"
    imp = 0 if t.important else 1
    prio = -PRIORITY_RANK.get(t.priority, 2)
    return (has_time, time_val, imp, prio, t.id)


class Database:
    """SQLite database manager for My Day."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else get_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA busy_timeout = 5000")
            yield conn
            if conn.in_transaction:
                conn.commit()
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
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
                    reminder_custom_at TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT '',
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

                CREATE TABLE IF NOT EXISTS reminder_state (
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
                    PRIMARY KEY (task_id, occurrence_date),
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
                    title TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL,
                    reason TEXT NOT NULL DEFAULT '',
                    channel TEXT NOT NULL DEFAULT 'notify-send',
                    fired_at TEXT NOT NULL,
                    FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS templates (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'Custom',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT '',
                    tasks_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS brief_state (
                    kind TEXT PRIMARY KEY,
                    last_shown TEXT NOT NULL,
                    popup_sent_date TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS briefs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL,
                    brief_date TEXT NOT NULL DEFAULT '',
                    shown_at TEXT NOT NULL,
                    content_json TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_tasks_due ON tasks(due_date);
                CREATE INDEX IF NOT EXISTS idx_instances_date ON task_instances(occurrence_date);
                CREATE INDEX IF NOT EXISTS idx_reminder_state_fire ON reminder_state(fire_at, dismissed);
                CREATE INDEX IF NOT EXISTS idx_history_fired ON reminder_history(fired_at);
                """
            )
            self._migrate_columns(conn)

    def _migrate_columns(self, conn: sqlite3.Connection) -> None:
        """Non-destructively add any columns missing from an earlier schema."""
        migrations: dict[str, list[tuple[str, str]]] = {
            "tasks": [
                ("reminder_custom_at", "TEXT"),
                ("updated_at", "TEXT NOT NULL DEFAULT ''"),
                ("series_id", "TEXT"),
            ],
            "reminder_history": [
                ("title", "TEXT NOT NULL DEFAULT ''"),
                ("channel", "TEXT NOT NULL DEFAULT 'notify-send'"),
            ],
            "templates": [
                ("category", "TEXT NOT NULL DEFAULT 'Custom'"),
                ("updated_at", "TEXT NOT NULL DEFAULT ''"),
            ],
            "brief_state": [
                ("popup_sent_date", "TEXT NOT NULL DEFAULT ''"),
            ],
            "briefs": [
                ("brief_date", "TEXT NOT NULL DEFAULT ''"),
            ],
        }
        for table, cols in migrations.items():
            existing = {
                row["name"]
                for row in conn.execute(f'PRAGMA table_info("{table}")').fetchall()
            }
            for col_name, col_def in cols:
                if col_name not in existing:
                    conn.execute(f'ALTER TABLE "{table}" ADD COLUMN "{col_name}" {col_def}')

    @staticmethod
    def _row_to_task(row: sqlite3.Row) -> TaskRecord:
        return TaskRecord(
            id=int(row["id"]),
            title=row["title"],
            notes=row["notes"] or "",
            due_date=row["due_date"],
            start_time=row["start_time"],
            priority=row["priority"] or PRIORITY_NORMAL,
            important=bool(row["important"]),
            task_type=row["task_type"] or TYPE_TASK,
            call_person=row["call_person"] or "",
            call_phone=row["call_phone"] or "",
            repeat_mode=row["repeat_mode"] or REPEAT_ONCE,
            reminder_mode=row["reminder_mode"] or REMINDER_NONE,
            custom_minutes=int(row["custom_minutes"] or 0),
            reminder_custom_at=row["reminder_custom_at"],
            created_at=row["created_at"],
            updated_at=row["updated_at"] or row["created_at"],
            series_id=row["series_id"],
        )

    # ------------------------------------------------------------------ Tasks
    def create_task(
        self,
        *,
        title: str,
        due_date: str | date,
        notes: str = "",
        start_time: str | None = None,
        priority: str = PRIORITY_NORMAL,
        important: bool = False,
        task_type: str = TYPE_TASK,
        call_person: str = "",
        call_phone: str = "",
        repeat_mode: str = REPEAT_ONCE,
        reminder_mode: str = REMINDER_NONE,
        custom_minutes: int = 0,
        reminder_custom_at: str | None = None,
        now: datetime | None = None,
    ) -> TaskRecord:
        clean_title = title.strip()
        if not clean_title:
            raise ValueError("Task title cannot be empty")
        due_str = parse_date(due_date).isoformat()
        prio = priority if priority in (PRIORITY_LOW, PRIORITY_NORMAL, PRIORITY_HIGH) else PRIORITY_NORMAL
        stamp = format_iso_local(now_local(now))
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO tasks (
                    title, notes, due_date, start_time, priority, important,
                    task_type, call_person, call_phone, repeat_mode,
                    reminder_mode, custom_minutes, reminder_custom_at,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    clean_title,
                    notes.strip(),
                    due_str,
                    start_time.strip() if start_time else None,
                    prio,
                    1 if important else 0,
                    task_type,
                    call_person.strip(),
                    call_phone.strip(),
                    repeat_mode,
                    reminder_mode,
                    int(custom_minutes or 0),
                    reminder_custom_at,
                    stamp,
                    stamp,
                ),
            )
            task_id = int(cur.lastrowid)
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            task = self._row_to_task(row)
            self._sync_initial_reminder_state(conn, task, due_str)
            return task

    def _sync_initial_reminder_state(
        self,
        conn: sqlite3.Connection,
        task: TaskRecord,
        occurrence_date: str,
        *,
        bump_generation: bool = False,
    ) -> None:
        fire_dt = compute_reminder_fire_at(
            occurrence_date,
            task.start_time,
            task.reminder_mode,
            task.custom_minutes,
            task.reminder_custom_at,
        )
        existing = conn.execute(
            "SELECT * FROM reminder_state WHERE task_id = ? AND occurrence_date = ?",
            (task.id, occurrence_date),
        ).fetchone()
        if fire_dt is None:
            if existing is not None:
                conn.execute(
                    "DELETE FROM reminder_state WHERE task_id = ? AND occurrence_date = ?",
                    (task.id, occurrence_date),
                )
            return

        fire_iso = format_iso_local(fire_dt)
        if existing is None:
            conn.execute(
                """
                INSERT INTO reminder_state (
                    task_id, occurrence_date, fire_at, base_fire_at,
                    snoozed_until, dismissed, fired_count, last_fired_at,
                    snooze_seq, generation
                ) VALUES (?, ?, ?, ?, NULL, 0, 0, NULL, 0, 1)
                """,
                (task.id, occurrence_date, fire_iso, fire_iso),
            )
        elif bump_generation:
            new_gen = int(existing["generation"]) + 1
            conn.execute(
                """
                UPDATE reminder_state
                SET fire_at = ?, base_fire_at = ?, snoozed_until = NULL,
                    dismissed = 0, fired_count = 0, last_fired_at = NULL,
                    generation = ?
                WHERE task_id = ? AND occurrence_date = ?
                """,
                (fire_iso, fire_iso, new_gen, task.id, occurrence_date),
            )

    def get_task(self, task_id: int) -> TaskRecord | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            return self._row_to_task(row) if row else None

    def update_task(
        self,
        task_id: int,
        *,
        title: str,
        due_date: str | date,
        notes: str = "",
        start_time: str | None = None,
        priority: str = PRIORITY_NORMAL,
        important: bool = False,
        task_type: str = TYPE_TASK,
        call_person: str = "",
        call_phone: str = "",
        repeat_mode: str = REPEAT_ONCE,
        reminder_mode: str = REMINDER_NONE,
        custom_minutes: int = 0,
        reminder_custom_at: str | None = None,
        now: datetime | None = None,
    ) -> TaskRecord:
        clean_title = title.strip()
        if not clean_title:
            raise ValueError("Task title cannot be empty")
        due_str = parse_date(due_date).isoformat()
        prio = priority if priority in (PRIORITY_LOW, PRIORITY_NORMAL, PRIORITY_HIGH) else PRIORITY_NORMAL
        stamp = format_iso_local(now_local(now))

        with self.connect() as conn:
            old_row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if old_row is None:
                raise ValueError(f"Task {task_id} not found")
            old_task = self._row_to_task(old_row)

            conn.execute(
                """
                UPDATE tasks
                SET title = ?, notes = ?, due_date = ?, start_time = ?,
                    priority = ?, important = ?, task_type = ?,
                    call_person = ?, call_phone = ?, repeat_mode = ?,
                    reminder_mode = ?, custom_minutes = ?, reminder_custom_at = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    clean_title,
                    notes.strip(),
                    due_str,
                    start_time.strip() if start_time else None,
                    prio,
                    1 if important else 0,
                    task_type,
                    call_person.strip(),
                    call_phone.strip(),
                    repeat_mode,
                    reminder_mode,
                    int(custom_minutes or 0),
                    reminder_custom_at,
                    stamp,
                    task_id,
                ),
            )
            new_row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            new_task = self._row_to_task(new_row)

            schedule_changed = (
                old_task.due_date != new_task.due_date
                or old_task.start_time != new_task.start_time
                or old_task.reminder_mode != new_task.reminder_mode
                or old_task.custom_minutes != new_task.custom_minutes
                or old_task.reminder_custom_at != new_task.reminder_custom_at
                or old_task.repeat_mode != new_task.repeat_mode
            )
            if schedule_changed:
                # Re-sync pending reminder state for future/current occurrences
                if old_task.due_date != new_task.due_date and new_task.repeat_mode == REPEAT_ONCE:
                    conn.execute(
                        "DELETE FROM reminder_state WHERE task_id = ? AND occurrence_date = ?",
                        (task_id, old_task.due_date),
                    )
                if new_task.reminder_mode == REMINDER_NONE:
                    conn.execute("DELETE FROM reminder_state WHERE task_id = ?", (task_id,))
                else:
                    # Update any open reminder states (plus anchor due_date)
                    rows = conn.execute(
                        "SELECT occurrence_date FROM reminder_state WHERE task_id = ?",
                        (task_id,),
                    ).fetchall()
                    occ_dates = {r["occurrence_date"] for r in rows}
                    occ_dates.add(due_str)
                    for occ_d in occ_dates:
                        self._sync_initial_reminder_state(conn, new_task, occ_d, bump_generation=True)
            return new_task

    def delete_task(self, task_id: int) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))

    def move_task_to_date(
        self,
        task_id: int,
        target_date: str | date,
        *,
        now: datetime | None = None,
    ) -> TaskRecord:
        """Move an explicit (usually 'once') task to a chosen date without losing details."""
        target_str = parse_date(target_date).isoformat()
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if row is None:
                raise ValueError(f"Task {task_id} not found")
            old_task = self._row_to_task(row)
            old_due = old_task.due_date
            stamp = format_iso_local(now_local(now))
            conn.execute(
                "UPDATE tasks SET due_date = ?, updated_at = ? WHERE id = ?",
                (target_str, stamp, task_id),
            )
            conn.execute(
                "DELETE FROM task_instances WHERE task_id = ? AND occurrence_date = ? AND status != 'done'",
                (task_id, old_due),
            )
            conn.execute(
                "DELETE FROM reminder_state WHERE task_id = ? AND occurrence_date = ?",
                (task_id, old_due),
            )
            new_row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            new_task = self._row_to_task(new_row)
            self._sync_initial_reminder_state(conn, new_task, target_str, bump_generation=True)
            return new_task

    # ------------------------------------------------- Occurrences & Queries
    def get_tasks_for_date(self, day: str | date) -> list[TaskOccurrence]:
        """Return all task occurrences for a specific local date, sorted by time."""
        target = parse_date(day)
        target_str = target.isoformat()
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM tasks
                WHERE (repeat_mode = 'once' AND due_date = ?)
                   OR (repeat_mode != 'once' AND due_date <= ?)
                """,
                (target_str, target_str),
            ).fetchall()
            inst_rows = conn.execute(
                "SELECT task_id, status, completed_at FROM task_instances WHERE occurrence_date = ?",
                (target_str,),
            ).fetchall()
        inst_map = {int(r["task_id"]): r for r in inst_rows}

        occurrences: list[TaskOccurrence] = []
        for row in rows:
            task = self._row_to_task(row)
            if not occurs_on(task, target):
                continue
            inst = inst_map.get(task.id)
            raw_status = inst["status"] if inst else "open"
            status = raw_status if raw_status in ("done", "skipped") else "open"
            completed_at = inst["completed_at"] if inst and status == "done" else None
            occurrences.append(
                TaskOccurrence(
                    task=task,
                    occurrence_date=target_str,
                    status=status,
                    completed_at=completed_at,
                )
            )
        occurrences.sort(key=_sort_occurrence_key)
        return occurrences

    def get_pending_past_tasks(self, today: str | date | None = None) -> list[TaskOccurrence]:
        """Return incomplete past 'once' tasks before today (never auto-moved or auto-deleted)."""
        today_d = parse_date(today) if today is not None else today_local()
        today_str = today_d.isoformat()
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT t.*, ti.status AS inst_status, ti.completed_at
                FROM tasks t
                LEFT JOIN task_instances ti
                  ON ti.task_id = t.id AND ti.occurrence_date = t.due_date
                WHERE t.repeat_mode = 'once'
                  AND t.due_date < ?
                  AND COALESCE(ti.status, 'open') NOT IN ('done', 'skipped')
                ORDER BY t.due_date ASC, CASE WHEN t.start_time IS NULL THEN 1 ELSE 0 END, t.start_time ASC, t.id ASC
                """,
                (today_str,),
            ).fetchall()
        return [
            TaskOccurrence(
                task=self._row_to_task(r),
                occurrence_date=r["due_date"],
                status="open",
                completed_at=None,
            )
            for r in rows
        ]

    def set_occurrence_done(
        self,
        task_id: int,
        occurrence_date: str | date,
        done: bool = True,
        *,
        now: datetime | None = None,
    ) -> None:
        occ_str = parse_date(occurrence_date).isoformat()
        now_dt = now_local(now)
        with self.connect() as conn:
            if done:
                conn.execute(
                    """
                    INSERT INTO task_instances (task_id, occurrence_date, status, completed_at)
                    VALUES (?, ?, 'done', ?)
                    ON CONFLICT(task_id, occurrence_date)
                    DO UPDATE SET status = 'done', completed_at = excluded.completed_at
                    """,
                    (task_id, occ_str, format_iso_local(now_dt)),
                )
                conn.execute(
                    """
                    UPDATE reminder_state SET dismissed = 1
                    WHERE task_id = ? AND occurrence_date = ?
                    """,
                    (task_id, occ_str),
                )
            else:
                conn.execute(
                    "DELETE FROM task_instances WHERE task_id = ? AND occurrence_date = ?",
                    (task_id, occ_str),
                )
                conn.execute(
                    """
                    UPDATE reminder_state SET dismissed = 0
                    WHERE task_id = ? AND occurrence_date = ?
                    """,
                    (task_id, occ_str),
                )

    def skip_occurrence(self, task_id: int, occurrence_date: str | date) -> None:
        """Skip a single day of a task without altering the repeating rule."""
        occ_str = parse_date(occurrence_date).isoformat()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO task_instances (task_id, occurrence_date, status, completed_at)
                VALUES (?, ?, 'skipped', NULL)
                ON CONFLICT(task_id, occurrence_date)
                DO UPDATE SET status = 'skipped', completed_at = NULL
                """,
                (task_id, occ_str),
            )
            conn.execute(
                """
                UPDATE reminder_state SET dismissed = 1
                WHERE task_id = ? AND occurrence_date = ?
                """,
                (task_id, occ_str),
            )

    def get_repeating_tasks(self) -> list[TaskRecord]:
        """Return all repeating tasks and daily routines."""
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM tasks
                WHERE repeat_mode != 'once' OR task_type = 'Daily routine'
                ORDER BY CASE WHEN start_time IS NULL THEN 1 ELSE 0 END, start_time ASC, id ASC
                """
            ).fetchall()
        return [self._row_to_task(r) for r in rows]

    def get_month_summary(self, year: int, month: int) -> dict[str, dict[str, int]]:
        """Return {YYYY-MM-DD: {'open': N, 'done': M}} for every day in the given local month."""
        first_day = date(year, month, 1)
        if month == 12:
            next_month = date(year + 1, 1, 1)
        else:
            next_month = date(year, month + 1, 1)
        last_day = next_month - timedelta(days=1)

        first_str = first_day.isoformat()
        last_str = last_day.isoformat()

        with self.connect() as conn:
            tasks = [
                self._row_to_task(r)
                for r in conn.execute(
                    """
                    SELECT * FROM tasks
                    WHERE (repeat_mode = 'once' AND due_date BETWEEN ? AND ?)
                       OR (repeat_mode != 'once' AND due_date <= ?)
                    """,
                    (first_str, last_str, last_str),
                ).fetchall()
            ]
            inst_rows = conn.execute(
                """
                SELECT task_id, occurrence_date, status
                FROM task_instances
                WHERE occurrence_date BETWEEN ? AND ?
                """,
                (first_str, last_str),
            ).fetchall()

        inst_map: dict[tuple[int, str], str] = {
            (int(r["task_id"]), r["occurrence_date"]): r["status"] for r in inst_rows
        }

        summary: dict[str, dict[str, int]] = {}
        cur = first_day
        while cur <= last_day:
            cur_str = cur.isoformat()
            open_cnt = 0
            done_cnt = 0
            for task in tasks:
                if not occurs_on(task, cur):
                    continue
                st = inst_map.get((task.id, cur_str), "open")
                if st == "skipped":
                    continue
                if st == "done":
                    done_cnt += 1
                else:
                    open_cnt += 1
            summary[cur_str] = {"open": open_cnt, "done": done_cnt}
            cur += timedelta(days=1)
        return summary

    def get_completed_history(
        self,
        *,
        search: str = "",
        from_date: str | date | None = None,
        to_date: str | date | None = None,
    ) -> list[TaskOccurrence]:
        """Return completed task occurrences ordered newest date first, filtered by search/dates."""
        sql = """
            SELECT t.*, ti.occurrence_date, ti.status AS inst_status, ti.completed_at
            FROM task_instances ti
            JOIN tasks t ON t.id = ti.task_id
            WHERE ti.status = 'done'
        """
        params: list[Any] = []
        if from_date is not None:
            sql += " AND ti.occurrence_date >= ?"
            params.append(parse_date(from_date).isoformat())
        if to_date is not None:
            sql += " AND ti.occurrence_date <= ?"
            params.append(parse_date(to_date).isoformat())
        if search.strip():
            needle = f"%{search.strip().lower()}%"
            sql += (
                " AND (LOWER(t.title) LIKE ? OR LOWER(t.notes) LIKE ?"
                " OR LOWER(t.call_person) LIKE ? OR ti.occurrence_date LIKE ?)"
            )
            params.extend([needle, needle, needle, needle])
        sql += " ORDER BY ti.occurrence_date DESC, ti.completed_at DESC, t.id DESC"

        with self.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [
            TaskOccurrence(
                task=self._row_to_task(r),
                occurrence_date=r["occurrence_date"],
                status="done",
                completed_at=r["completed_at"],
            )
            for r in rows
        ]

    def move_unfinished_to_tomorrow(self, *, now: datetime | None = None) -> tuple[list[TaskRecord], int]:
        """Move today's open 'once' tasks to tomorrow. Returns (moved_tasks, skipped_repeating_count)."""
        today_d = today_local(now)
        tomorrow_d = today_d + timedelta(days=1)
        today_occs = self.get_tasks_for_date(today_d)
        moved: list[TaskRecord] = []
        repeating_open = 0
        for occ in today_occs:
            if not occ.is_open:
                continue
            if occ.task.repeat_mode == REPEAT_ONCE:
                moved.append(self.move_task_to_date(occ.task.id, tomorrow_d, now=now))
            else:
                repeating_open += 1
        return moved, repeating_open

    # ----------------------------------------------------- Reminders & History
    def ensure_occurrence_reminder_state(
        self,
        conn: sqlite3.Connection,
        task: TaskRecord,
        occurrence_date: str,
    ) -> sqlite3.Row | None:
        """Return existing reminder_state or create one if task has a configured reminder."""
        row = conn.execute(
            "SELECT * FROM reminder_state WHERE task_id = ? AND occurrence_date = ?",
            (task.id, occurrence_date),
        ).fetchone()
        if row is not None:
            return row
        fire_dt = compute_reminder_fire_at(
            occurrence_date,
            task.start_time,
            task.reminder_mode,
            task.custom_minutes,
            task.reminder_custom_at,
        )
        if fire_dt is None:
            return None
        fire_iso = format_iso_local(fire_dt)
        conn.execute(
            """
            INSERT OR IGNORE INTO reminder_state (
                task_id, occurrence_date, fire_at, base_fire_at,
                snoozed_until, dismissed, fired_count, last_fired_at,
                snooze_seq, generation
            ) VALUES (?, ?, ?, ?, NULL, 0, 0, NULL, 0, 1)
            """,
            (task.id, occurrence_date, fire_iso, fire_iso),
        )
        return conn.execute(
            "SELECT * FROM reminder_state WHERE task_id = ? AND occurrence_date = ?",
            (task.id, occurrence_date),
        ).fetchone()

    def get_reminder_history(self, limit: int = 200) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT rh.*, COALESCE(NULLIF(rh.title, ''), t.title, '') AS resolved_title
                FROM reminder_history rh
                LEFT JOIN tasks t ON t.id = rh.task_id
                ORDER BY rh.fired_at DESC, rh.id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def record_history(
        self,
        *,
        task_id: int | None,
        occurrence_date: str | None,
        title: str,
        status: str,
        reason: str = "",
        channel: str = "notify-send",
        now: datetime | None = None,
    ) -> None:
        stamp = format_iso_local(now_local(now))
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO reminder_history (task_id, occurrence_date, title, status, reason, channel, fired_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (task_id, occurrence_date, title, status, reason, channel, stamp),
            )

    # -------------------------------------------------------------- Templates
    def save_template(
        self,
        *,
        name: str,
        category: str,
        items: list[dict[str, Any]],
        template_id: int | None = None,
        now: datetime | None = None,
    ) -> int:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Template name cannot be empty")
        if not items:
            raise ValueError("Template must include at least one task")
        stamp = format_iso_local(now_local(now))
        payload = json.dumps(items, ensure_ascii=False)
        with self.connect() as conn:
            if template_id is not None:
                conn.execute(
                    """
                    UPDATE templates
                    SET name = ?, category = ?, updated_at = ?, tasks_json = ?
                    WHERE id = ?
                    """,
                    (clean_name, category, stamp, payload, template_id),
                )
                return template_id
            cur = conn.execute(
                """
                INSERT INTO templates (name, category, created_at, updated_at, tasks_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                (clean_name, category, stamp, stamp, payload),
            )
            return int(cur.lastrowid)

    def list_templates(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM templates ORDER BY name COLLATE NOCASE ASC").fetchall()
        result: list[dict[str, Any]] = []
        for r in rows:
            try:
                items = json.loads(r["tasks_json"])
            except json.JSONDecodeError:
                items = []
            result.append(
                {
                    "id": int(r["id"]),
                    "name": r["name"],
                    "category": r["category"] or "Custom",
                    "created_at": r["created_at"],
                    "updated_at": r["updated_at"] or r["created_at"],
                    "items": items if isinstance(items, list) else [],
                }
            )
        return result

    def delete_template(self, template_id: int) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM templates WHERE id = ?", (template_id,))

    def apply_template(
        self,
        template_id: int,
        *,
        target_date: str | date,
        weekdays_mode: bool = False,
        now: datetime | None = None,
    ) -> TemplateApplyResult:
        """Apply template to a chosen date or as weekdays routine without duplicating tasks."""
        templates = {t["id"]: t for t in self.list_templates()}
        tmpl = templates.get(template_id)
        if tmpl is None:
            raise ValueError(f"Template {template_id} not found")

        anchor_date = parse_date(target_date)
        anchor_str = anchor_date.isoformat()
        target_dates = [anchor_str]

        created_titles: list[str] = []
        skipped_titles: list[str] = []

        # Build existing signature set for target date AND active weekdays tasks
        existing_on_day = self.get_tasks_for_date(anchor_date)
        existing_sigs = {
            (
                occ.task.title.strip().lower(),
                occ.task.start_time or "",
                occ.task.task_type,
            )
            for occ in existing_on_day
            if not occ.is_skipped
        }
        if weekdays_mode:
            for rt in self.get_repeating_tasks():
                if rt.repeat_mode == REPEAT_WEEKDAYS:
                    existing_sigs.add(
                        (
                            rt.title.strip().lower(),
                            rt.start_time or "",
                            rt.task_type,
                        )
                    )

        for item in tmpl["items"]:
            title = str(item.get("title", "")).strip()
            if not title:
                continue
            start_time = item.get("start_time") or None
            task_type = item.get("task_type") or TYPE_TASK
            sig = (title.lower(), start_time or "", task_type)
            if sig in existing_sigs:
                label = f"{title} ({start_time})" if start_time else title
                skipped_titles.append(label)
                continue

            repeat_mode = REPEAT_WEEKDAYS if weekdays_mode else (item.get("repeat_mode") or REPEAT_ONCE)
            self.create_task(
                title=title,
                notes=str(item.get("notes", "")),
                due_date=anchor_str,
                start_time=start_time,
                priority=str(item.get("priority") or PRIORITY_NORMAL),
                important=bool(item.get("important", False)),
                task_type=task_type,
                call_person=str(item.get("call_person", "")),
                call_phone=str(item.get("call_phone", "")),
                repeat_mode=repeat_mode,
                reminder_mode=str(item.get("reminder_mode") or REMINDER_NONE),
                custom_minutes=int(item.get("custom_minutes") or 0),
                now=now,
            )
            existing_sigs.add(sig)
            label = f"{title} ({start_time})" if start_time else title
            created_titles.append(label)

        return TemplateApplyResult(
            template_name=tmpl["name"],
            target_dates=target_dates,
            created_titles=created_titles,
            skipped_titles=skipped_titles,
        )

    # --------------------------------------------------------- Briefs & Export
    def get_brief_for_date(self, kind: str, day: str | date) -> dict[str, Any] | None:
        day_str = parse_date(day).isoformat()
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM briefs
                WHERE kind = ? AND (brief_date = ? OR substr(shown_at, 1, 10) = ?)
                ORDER BY id DESC LIMIT 1
                """,
                (kind, day_str, day_str),
            ).fetchone()
        if row is None:
            return None
        try:
            content = json.loads(row["content_json"])
        except json.JSONDecodeError:
            content = {}
        return {
            "id": int(row["id"]),
            "kind": row["kind"],
            "brief_date": row["brief_date"] or day_str,
            "shown_at": row["shown_at"],
            "content": content,
        }

    def backup_to_folder(
        self,
        dest_dir: str | Path,
        *,
        settings_snapshot: dict[str, Any] | None = None,
        now: datetime | None = None,
    ) -> tuple[Path, Path]:
        """Safely copy SQLite DB (online backup) and export JSON to dest_dir."""
        dest = Path(dest_dir).expanduser()
        dest.mkdir(parents=True, exist_ok=True)
        stamp = now_local(now).strftime("%Y%m%d-%H%M%S")
        db_backup_path = dest / f"my-day-backup-{stamp}.db"
        json_export_path = dest / f"my-day-export-{stamp}.json"

        with self.connect() as src_conn:
            with closing(sqlite3.connect(str(db_backup_path))) as dst_conn:
                src_conn.backup(dst_conn)

            export_data: dict[str, Any] = {
                "exported_at": format_iso_local(now_local(now)),
                "timezone": "Asia/Kolkata",
                "tasks": [dict(r) for r in src_conn.execute("SELECT * FROM tasks ORDER BY id").fetchall()],
                "task_instances": [
                    dict(r)
                    for r in src_conn.execute(
                        "SELECT * FROM task_instances ORDER BY occurrence_date, task_id"
                    ).fetchall()
                ],
                "reminder_state": [
                    dict(r)
                    for r in src_conn.execute(
                        "SELECT * FROM reminder_state ORDER BY occurrence_date, task_id"
                    ).fetchall()
                ],
                "reminder_history": [
                    dict(r)
                    for r in src_conn.execute("SELECT * FROM reminder_history ORDER BY id").fetchall()
                ],
                "templates": [
                    dict(r) for r in src_conn.execute("SELECT * FROM templates ORDER BY id").fetchall()
                ],
                "briefs": [
                    dict(r) for r in src_conn.execute("SELECT * FROM briefs ORDER BY id").fetchall()
                ],
                "settings": settings_snapshot or {},
            }

        json_export_path.write_text(
            json.dumps(export_data, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        return db_backup_path, json_export_path

    def load_sample_day(self, *, now: datetime | None = None) -> int:
        """Explicit-only helper behind the optional 'Load sample day' button."""
        today_d = today_local(now)
        tomorrow_d = today_d + timedelta(days=1)
        samples = [
            dict(
                title="Morning planning & coffee",
                notes="Review priorities for the day",
                due_date=today_d,
                start_time="09:00",
                priority=PRIORITY_NORMAL,
                important=False,
                task_type=TYPE_TASK,
                repeat_mode=REPEAT_WEEKDAYS,
                reminder_mode=REMINDER_NONE,
            ),
            dict(
                title="Call electrician about inverter",
                notes="Sample call task with copyable phone number",
                due_date=today_d,
                start_time="11:30",
                priority=PRIORITY_HIGH,
                important=True,
                task_type="Call",
                call_person="Ramesh",
                call_phone="+91-98000-00001",
                repeat_mode=REPEAT_ONCE,
                reminder_mode="10m_before",
            ),
            dict(
                title="Evening walk",
                notes="30 minutes outdoors",
                due_date=today_d,
                start_time="18:30",
                priority=PRIORITY_NORMAL,
                important=False,
                task_type="Daily routine",
                repeat_mode=REPEAT_DAILY,
                reminder_mode=REMINDER_NONE,
            ),
            dict(
                title="Submit weekly summary",
                notes="Prepare notes for tomorrow morning",
                due_date=tomorrow_d,
                start_time="10:00",
                priority=PRIORITY_NORMAL,
                important=False,
                task_type="Meeting",
                repeat_mode=REPEAT_ONCE,
                reminder_mode="1h_before",
            ),
        ]
        existing_today = {
            (o.task.title.lower(), o.task.due_date)
            for o in self.get_tasks_for_date(today_d)
        }
        existing_tmrw = {
            (o.task.title.lower(), o.task.due_date)
            for o in self.get_tasks_for_date(tomorrow_d)
        }
        added = 0
        for s in samples:
            key = (s["title"].lower(), s["due_date"].isoformat())
            if key in existing_today or key in existing_tmrw:
                continue
            self.create_task(**s, now=now)
            added += 1
        return added
