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
    REMINDER_BEHAVIORS,
    REMINDER_BEHAVIOR_ASK_NEXT,
    REMINDER_BEHAVIOR_ONE_TIME,
    REMINDER_CATEGORIES,
    REMINDER_CATEGORY_CALL,
    REMINDER_CATEGORY_WORK,
    REMINDER_ITEM_KIND_REMINDER,
    REMINDER_ITEM_KIND_TASK_NOTIFY,
    REMINDER_NONE,
    REMINDER_STAGE_MAIN,
    REMINDER_STAGE_WARN_10M,
    REMINDER_STATUS_CANCELLED,
    REMINDER_STATUS_DONE,
    REMINDER_STATUS_FIRED,
    REMINDER_STATUS_REMOVED,
    REMINDER_STATUS_WAITING,
    REMINDER_STATUS_WAITING_CHOICE,
    REPEAT_DAILY,
    REPEAT_ONCE,
    REPEAT_WEEKDAYS,
    REPEAT_WEEKLY,
    TYPE_TASK,
    get_db_path,
)
from .timeutil import (
    compute_reminder_fire_at,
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
    is_paused: bool = False
    reminder_behavior: str = REMINDER_BEHAVIOR_ONE_TIME
    is_compulsory: bool = True
    warn_10m_before: bool = False
    notify_at_time: bool = False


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
class ReminderRecord:
    """Standalone or task-linked reminder record."""

    id: int
    task_id: int | None
    occurrence_date: str | None
    title: str
    call_person: str
    call_phone: str
    important: bool
    behavior: str  # 'one_time' | 'ask_next'
    status: str  # 'waiting' | 'waiting_choice' | 'done' | 'removed' | 'cancelled'
    fire_at: str
    base_fire_at: str
    last_fired_at: str | None
    fired_count: int
    step_seq: int
    completed_at: str | None
    created_at: str
    updated_at: str
    category: str = REMINDER_CATEGORY_WORK
    notes: str = ""
    item_kind: str = REMINDER_ITEM_KIND_REMINDER
    notify_stage: str = REMINDER_STAGE_MAIN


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
                CREATE TABLE IF NOT EXISTS schema_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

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
                    series_id TEXT,
                    is_paused INTEGER NOT NULL DEFAULT 0,
                    reminder_behavior TEXT NOT NULL DEFAULT 'one_time',
                    is_compulsory INTEGER NOT NULL DEFAULT 1,
                    warn_10m_before INTEGER NOT NULL DEFAULT 0,
                    notify_at_time INTEGER NOT NULL DEFAULT 0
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

                CREATE TABLE IF NOT EXISTS reminders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id INTEGER,
                    occurrence_date TEXT,
                    title TEXT NOT NULL,
                    call_person TEXT NOT NULL DEFAULT '',
                    call_phone TEXT NOT NULL DEFAULT '',
                    important INTEGER NOT NULL DEFAULT 0,
                    behavior TEXT NOT NULL DEFAULT 'one_time',
                    status TEXT NOT NULL DEFAULT 'waiting',
                    fire_at TEXT NOT NULL,
                    base_fire_at TEXT NOT NULL,
                    last_fired_at TEXT,
                    fired_count INTEGER NOT NULL DEFAULT 0,
                    step_seq INTEGER NOT NULL DEFAULT 0,
                    completed_at TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'Work',
                    notes TEXT NOT NULL DEFAULT '',
                    item_kind TEXT NOT NULL DEFAULT 'reminder',
                    notify_stage TEXT NOT NULL DEFAULT 'main',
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
                CREATE INDEX IF NOT EXISTS idx_reminders_status_fire ON reminders(status, fire_at);
                CREATE INDEX IF NOT EXISTS idx_reminders_task ON reminders(task_id, occurrence_date);
                CREATE INDEX IF NOT EXISTS idx_history_fired ON reminder_history(fired_at);
                """
            )
            self._migrate_columns(conn)
            self._run_v2_migration(conn)
            self._run_v3_migration(conn)

    def _migrate_columns(self, conn: sqlite3.Connection) -> None:
        """Non-destructively add any columns missing from an earlier schema."""
        migrations: dict[str, list[tuple[str, str]]] = {
            "tasks": [
                ("reminder_custom_at", "TEXT"),
                ("updated_at", "TEXT NOT NULL DEFAULT ''"),
                ("series_id", "TEXT"),
                ("is_paused", "INTEGER NOT NULL DEFAULT 0"),
                ("reminder_behavior", "TEXT NOT NULL DEFAULT 'one_time'"),
                ("is_compulsory", "INTEGER NOT NULL DEFAULT 1"),
                ("warn_10m_before", "INTEGER NOT NULL DEFAULT 0"),
                ("notify_at_time", "INTEGER NOT NULL DEFAULT 0"),
            ],
            "reminders": [
                ("category", "TEXT NOT NULL DEFAULT 'Work'"),
                ("notes", "TEXT NOT NULL DEFAULT ''"),
                ("item_kind", "TEXT NOT NULL DEFAULT 'reminder'"),
                ("notify_stage", "TEXT NOT NULL DEFAULT 'main'"),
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

    def _run_v2_migration(self, conn: sqlite3.Connection) -> None:
        """Additive migration: convert existing reminders into `reminders` table without data loss."""
        done_row = conn.execute(
            "SELECT value FROM schema_meta WHERE key = 'v2_reminders_migrated'"
        ).fetchone()
        if done_row is not None:
            return

        stamp = format_iso_local(now_local())

        # Existing important reminders used to repeat -> Ask next; normal -> One time
        conn.execute(
            """
            UPDATE tasks
            SET reminder_behavior = CASE
                WHEN important = 1 THEN 'ask_next'
                ELSE 'one_time'
            END
            WHERE reminder_mode != 'none'
            """
        )

        # Migrate legacy reminder_state rows into reminders table if not already migrated
        has_rem_state = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='reminder_state'"
        ).fetchone()
        if has_rem_state:
            rows = conn.execute(
                """
                SELECT rs.*, t.title, t.call_person, t.call_phone, t.important,
                       t.reminder_mode, t.is_paused, ti.status AS inst_status
                FROM reminder_state rs
                JOIN tasks t ON t.id = rs.task_id
                LEFT JOIN task_instances ti
                  ON ti.task_id = rs.task_id AND ti.occurrence_date = rs.occurrence_date
                """
            ).fetchall()
            for r in rows:
                exists = conn.execute(
                    "SELECT 1 FROM reminders WHERE task_id = ? AND occurrence_date = ?",
                    (r["task_id"], r["occurrence_date"]),
                ).fetchone()
                if exists:
                    continue

                behavior = (
                    REMINDER_BEHAVIOR_ASK_NEXT
                    if int(r["important"]) == 1
                    else REMINDER_BEHAVIOR_ONE_TIME
                )
                fired_count = int(r["fired_count"] or 0)
                dismissed = int(r["dismissed"] or 0)
                inst_status = r["inst_status"]
                snoozed = r["snoozed_until"]

                if inst_status in ("done", "skipped"):
                    status = REMINDER_STATUS_CANCELLED
                elif dismissed == 1:
                    status = REMINDER_STATUS_DONE
                elif behavior == REMINDER_BEHAVIOR_ONE_TIME and fired_count > 0 and not snoozed:
                    status = REMINDER_STATUS_REMOVED
                elif behavior == REMINDER_BEHAVIOR_ASK_NEXT and fired_count > 0 and not snoozed:
                    status = REMINDER_STATUS_WAITING_CHOICE
                else:
                    status = REMINDER_STATUS_WAITING

                completed_at = r["last_fired_at"] if status in (REMINDER_STATUS_DONE, REMINDER_STATUS_REMOVED) else None
                conn.execute(
                    """
                    INSERT INTO reminders (
                        task_id, occurrence_date, title, call_person, call_phone,
                        important, behavior, status, fire_at, base_fire_at,
                        last_fired_at, fired_count, step_seq, completed_at,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        r["task_id"],
                        r["occurrence_date"],
                        r["title"],
                        r["call_person"] or "",
                        r["call_phone"] or "",
                        int(r["important"] or 0),
                        behavior,
                        status,
                        r["fire_at"],
                        r["base_fire_at"],
                        r["last_fired_at"],
                        fired_count,
                        int(r["snooze_seq"] or 0),
                        completed_at,
                        stamp,
                        stamp,
                    ),
                )

        # Also ensure any task with reminder_mode != 'none' and no reminder row yet gets one
        task_rows = conn.execute(
            "SELECT * FROM tasks WHERE reminder_mode != 'none' AND is_paused = 0"
        ).fetchall()
        for tr in task_rows:
            task = self._row_to_task(tr)
            exists = conn.execute(
                "SELECT 1 FROM reminders WHERE task_id = ? AND occurrence_date = ?",
                (task.id, task.due_date),
            ).fetchone()
            if exists:
                continue
            inst = conn.execute(
                "SELECT status FROM task_instances WHERE task_id = ? AND occurrence_date = ?",
                (task.id, task.due_date),
            ).fetchone()
            if inst and inst["status"] in ("done", "skipped"):
                continue
            fire_dt = compute_reminder_fire_at(
                task.due_date,
                task.start_time,
                task.reminder_mode,
                task.custom_minutes,
                task.reminder_custom_at,
            )
            if fire_dt is None:
                continue
            fire_iso = format_iso_local(fire_dt)
            conn.execute(
                """
                INSERT INTO reminders (
                    task_id, occurrence_date, title, call_person, call_phone,
                    important, behavior, status, fire_at, base_fire_at,
                    last_fired_at, fired_count, step_seq, completed_at,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'waiting', ?, ?, NULL, 0, 0, NULL, ?, ?)
                """,
                (
                    task.id,
                    task.due_date,
                    task.title,
                    task.call_person,
                    task.call_phone,
                    1 if task.important else 0,
                    task.reminder_behavior,
                    fire_iso,
                    fire_iso,
                    stamp,
                    stamp,
                ),
            )

        conn.execute(
            "INSERT OR REPLACE INTO schema_meta (key, value) VALUES ('v2_reminders_migrated', '1')"
        )

    def _run_v3_migration(self, conn: sqlite3.Connection) -> None:
        """Additive migration: mark existing tasks compulsory and classify reminder categories/kinds."""
        done_row = conn.execute(
            "SELECT value FROM schema_meta WHERE key = 'v3_compulsory_and_categories'"
        ).fetchone()
        if done_row is not None:
            return

        # Existing tasks become compulsory tasks; those with a start_time notify at scheduled time
        conn.execute("UPDATE tasks SET is_compulsory = 1")
        conn.execute(
            """
            UPDATE tasks
            SET notify_at_time = 1
            WHERE start_time IS NOT NULL AND TRIM(start_time) != ''
            """
        )
        conn.execute(
            """
            UPDATE tasks
            SET warn_10m_before = 1
            WHERE reminder_mode = '10m_before'
            """
        )

        # Classify existing reminder rows without losing any Call details or statuses
        conn.execute(
            """
            UPDATE reminders
            SET item_kind = CASE WHEN task_id IS NOT NULL THEN 'task_notify' ELSE 'reminder' END,
                notify_stage = COALESCE(NULLIF(notify_stage, ''), 'main'),
                category = CASE
                    WHEN TRIM(COALESCE(call_person, '')) != '' OR TRIM(COALESCE(call_phone, '')) != '' THEN 'Call'
                    ELSE COALESCE(NULLIF(category, ''), 'Work')
                END,
                occurrence_date = COALESCE(NULLIF(occurrence_date, ''), substr(fire_at, 1, 10))
            """
        )

        conn.execute(
            "INSERT OR REPLACE INTO schema_meta (key, value) VALUES ('v3_compulsory_and_categories', '1')"
        )

    @staticmethod
    def _row_to_task(row: sqlite3.Row) -> TaskRecord:
        keys = row.keys()
        behavior = (
            row["reminder_behavior"]
            if "reminder_behavior" in keys and row["reminder_behavior"] in REMINDER_BEHAVIORS
            else REMINDER_BEHAVIOR_ONE_TIME
        )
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
            is_paused=bool(row["is_paused"]) if "is_paused" in keys else False,
            reminder_behavior=behavior,
            is_compulsory=bool(row["is_compulsory"]) if "is_compulsory" in keys else True,
            warn_10m_before=bool(row["warn_10m_before"]) if "warn_10m_before" in keys else False,
            notify_at_time=bool(row["notify_at_time"]) if "notify_at_time" in keys else False,
        )

    @staticmethod
    def _row_to_reminder(row: sqlite3.Row) -> ReminderRecord:
        keys = row.keys()
        cat = row["category"] if "category" in keys and row["category"] in REMINDER_CATEGORIES else REMINDER_CATEGORY_WORK
        return ReminderRecord(
            id=int(row["id"]),
            task_id=int(row["task_id"]) if row["task_id"] is not None else None,
            occurrence_date=row["occurrence_date"],
            title=row["title"],
            call_person=row["call_person"] or "",
            call_phone=row["call_phone"] or "",
            important=bool(row["important"]),
            behavior=row["behavior"] or REMINDER_BEHAVIOR_ONE_TIME,
            status=row["status"] or REMINDER_STATUS_WAITING,
            fire_at=row["fire_at"],
            base_fire_at=row["base_fire_at"],
            last_fired_at=row["last_fired_at"],
            fired_count=int(row["fired_count"] or 0),
            step_seq=int(row["step_seq"] or 0),
            completed_at=row["completed_at"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            category=cat,
            notes=row["notes"] or "" if "notes" in keys else "",
            item_kind=row["item_kind"] or REMINDER_ITEM_KIND_REMINDER if "item_kind" in keys else REMINDER_ITEM_KIND_REMINDER,
            notify_stage=row["notify_stage"] or REMINDER_STAGE_MAIN if "notify_stage" in keys else REMINDER_STAGE_MAIN,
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
        reminder_behavior: str = REMINDER_BEHAVIOR_ONE_TIME,
        is_paused: bool = False,
        is_compulsory: bool = True,
        warn_10m_before: bool = False,
        notify_at_time: bool | None = None,
        now: datetime | None = None,
    ) -> TaskRecord:
        clean_title = title.strip()
        if not clean_title:
            raise ValueError("Task title cannot be empty")
        due_str = parse_date(due_date).isoformat()
        prio = priority if priority in (PRIORITY_LOW, PRIORITY_NORMAL, PRIORITY_HIGH) else PRIORITY_NORMAL
        beh = reminder_behavior if reminder_behavior in REMINDER_BEHAVIORS else REMINDER_BEHAVIOR_ONE_TIME
        clean_time = start_time.strip() if start_time else None
        resolved_notify = bool(notify_at_time) if notify_at_time is not None else False
        resolved_warn = bool(warn_10m_before)
        stamp = format_iso_local(now_local(now))
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO tasks (
                    title, notes, due_date, start_time, priority, important,
                    task_type, call_person, call_phone, repeat_mode,
                    reminder_mode, custom_minutes, reminder_custom_at,
                    created_at, updated_at, is_paused, reminder_behavior,
                    is_compulsory, warn_10m_before, notify_at_time
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    clean_title,
                    notes.strip(),
                    due_str,
                    clean_time,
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
                    1 if is_paused else 0,
                    beh,
                    1 if is_compulsory else 0,
                    1 if resolved_warn else 0,
                    1 if resolved_notify else 0,
                ),
            )
            task_id = int(cur.lastrowid)
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            task = self._row_to_task(row)
            if not task.is_paused:
                self._sync_task_reminder(conn, task, due_str, stamp=stamp)
            return task

    def _sync_task_reminder(
        self,
        conn: sqlite3.Connection,
        task: TaskRecord,
        occurrence_date: str,
        *,
        stamp: str,
        force_reschedule: bool = False,
    ) -> None:
        """Create or update `task_notify` rows for a compulsory task occurrence."""
        from .timeutil import combine_local  # local import avoids cycles

        desired: dict[str, datetime] = {}
        if not task.is_paused:
            if task.notify_at_time and task.start_time:
                main_dt = combine_local(occurrence_date, task.start_time)
                desired[REMINDER_STAGE_MAIN] = main_dt
                if task.warn_10m_before:
                    desired[REMINDER_STAGE_WARN_10M] = main_dt - timedelta(minutes=10)
            elif task.reminder_mode != REMINDER_NONE:
                fire_dt = compute_reminder_fire_at(
                    occurrence_date,
                    task.start_time,
                    task.reminder_mode,
                    task.custom_minutes,
                    task.reminder_custom_at,
                )
                if fire_dt is not None:
                    desired[REMINDER_STAGE_MAIN] = fire_dt

        cat = REMINDER_CATEGORY_CALL if task.task_type == "Call" else REMINDER_CATEGORY_WORK

        for stage in (REMINDER_STAGE_MAIN, REMINDER_STAGE_WARN_10M):
            existing = conn.execute(
                """
                SELECT * FROM reminders
                WHERE task_id = ? AND occurrence_date = ? AND notify_stage = ?
                ORDER BY id DESC LIMIT 1
                """,
                (task.id, occurrence_date, stage),
            ).fetchone()
            fire_dt = desired.get(stage)

            if fire_dt is None:
                if existing is not None and existing["status"] in (
                    REMINDER_STATUS_WAITING,
                    REMINDER_STATUS_WAITING_CHOICE,
                ):
                    reason = "Task paused" if task.is_paused else "Task notification removed"
                    conn.execute(
                        "UPDATE reminders SET status = ?, completed_at = ?, updated_at = ? WHERE id = ?",
                        (REMINDER_STATUS_CANCELLED, stamp, stamp, existing["id"]),
                    )
                    conn.execute(
                        """
                        INSERT INTO reminder_history (
                            task_id, occurrence_date, title, status, reason, channel, fired_at
                        ) VALUES (?, ?, ?, 'Cancelled', ?, 'app', ?)
                        """,
                        (task.id, occurrence_date, task.title, reason, stamp),
                    )
                continue

            fire_iso = format_iso_local(fire_dt)
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO reminders (
                        task_id, occurrence_date, title, call_person, call_phone,
                        important, behavior, status, fire_at, base_fire_at,
                        last_fired_at, fired_count, step_seq, completed_at,
                        created_at, updated_at, category, notes, item_kind, notify_stage
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, 0, 0, NULL, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        task.id,
                        occurrence_date,
                        task.title,
                        task.call_person,
                        task.call_phone,
                        1 if task.important else 0,
                        task.reminder_behavior,
                        REMINDER_STATUS_WAITING,
                        fire_iso,
                        fire_iso,
                        stamp,
                        stamp,
                        cat,
                        task.notes,
                        REMINDER_ITEM_KIND_TASK_NOTIFY,
                        stage,
                    ),
                )
            elif force_reschedule and existing["status"] in (
                REMINDER_STATUS_WAITING,
                REMINDER_STATUS_WAITING_CHOICE,
                REMINDER_STATUS_CANCELLED,
                REMINDER_STATUS_FIRED,
            ):
                conn.execute(
                    """
                    UPDATE reminders
                    SET title = ?, call_person = ?, call_phone = ?, important = ?,
                        behavior = ?, status = ?, fire_at = ?, base_fire_at = ?,
                        step_seq = step_seq + 1, completed_at = NULL, updated_at = ?,
                        category = ?, notes = ?, item_kind = ?, notify_stage = ?
                    WHERE id = ?
                    """,
                    (
                        task.title,
                        task.call_person,
                        task.call_phone,
                        1 if task.important else 0,
                        task.reminder_behavior,
                        REMINDER_STATUS_WAITING,
                        fire_iso,
                        fire_iso,
                        stamp,
                        cat,
                        task.notes,
                        REMINDER_ITEM_KIND_TASK_NOTIFY,
                        stage,
                        existing["id"],
                    ),
                )
            else:
                conn.execute(
                    """
                    UPDATE reminders
                    SET title = ?, call_person = ?, call_phone = ?, important = ?,
                        behavior = ?, updated_at = ?, category = ?, notes = ?
                    WHERE id = ?
                    """,
                    (
                        task.title,
                        task.call_person,
                        task.call_phone,
                        1 if task.important else 0,
                        task.reminder_behavior,
                        stamp,
                        cat,
                        task.notes,
                        existing["id"],
                    ),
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
        reminder_behavior: str | None = None,
        warn_10m_before: bool | None = None,
        notify_at_time: bool | None = None,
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
            beh = (
                reminder_behavior
                if reminder_behavior in REMINDER_BEHAVIORS
                else old_task.reminder_behavior
            )
            resolved_warn = old_task.warn_10m_before if warn_10m_before is None else bool(warn_10m_before)
            resolved_notify = old_task.notify_at_time if notify_at_time is None else bool(notify_at_time)

            conn.execute(
                """
                UPDATE tasks
                SET title = ?, notes = ?, due_date = ?, start_time = ?,
                    priority = ?, important = ?, task_type = ?,
                    call_person = ?, call_phone = ?, repeat_mode = ?,
                    reminder_mode = ?, custom_minutes = ?, reminder_custom_at = ?,
                    reminder_behavior = ?, warn_10m_before = ?, notify_at_time = ?, updated_at = ?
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
                    beh,
                    1 if resolved_warn else 0,
                    1 if resolved_notify else 0,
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
                or old_task.reminder_behavior != new_task.reminder_behavior
                or old_task.warn_10m_before != new_task.warn_10m_before
                or old_task.notify_at_time != new_task.notify_at_time
            )
            if old_task.due_date != new_task.due_date and new_task.repeat_mode == REPEAT_ONCE:
                conn.execute(
                    "DELETE FROM reminders WHERE task_id = ? AND occurrence_date = ? AND status IN ('waiting', 'waiting_choice')",
                    (task_id, old_task.due_date),
                )

            if new_task.reminder_mode == REMINDER_NONE and not new_task.notify_at_time:
                self._cancel_task_reminders_conn(conn, task_id, None, "Task reminder removed", stamp)
            elif not new_task.is_paused:
                rows = conn.execute(
                    "SELECT occurrence_date FROM reminders WHERE task_id = ? AND status IN ('waiting', 'waiting_choice')",
                    (task_id,),
                ).fetchall()
                occ_dates = {r["occurrence_date"] for r in rows if r["occurrence_date"]}
                occ_dates.add(due_str)
                for occ_d in occ_dates:
                    self._sync_task_reminder(
                        conn,
                        new_task,
                        occ_d,
                        stamp=stamp,
                        force_reschedule=schedule_changed,
                    )
            return new_task

    def _cancel_task_reminders_conn(
        self,
        conn: sqlite3.Connection,
        task_id: int,
        occurrence_date: str | None,
        reason: str,
        stamp: str,
    ) -> int:
        if occurrence_date is None:
            rows = conn.execute(
                "SELECT * FROM reminders WHERE task_id = ? AND status IN ('waiting', 'waiting_choice')",
                (task_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM reminders WHERE task_id = ? AND occurrence_date = ? AND status IN ('waiting', 'waiting_choice')",
                (task_id, occurrence_date),
            ).fetchall()
        for r in rows:
            conn.execute(
                "UPDATE reminders SET status = ?, completed_at = ?, updated_at = ? WHERE id = ?",
                (REMINDER_STATUS_CANCELLED, stamp, stamp, r["id"]),
            )
            conn.execute(
                """
                INSERT INTO reminder_history (
                    task_id, occurrence_date, title, status, reason, channel, fired_at
                ) VALUES (?, ?, ?, 'Cancelled', ?, 'app', ?)
                """,
                (task_id, r["occurrence_date"], r["title"], reason, stamp),
            )
        return len(rows)

    def delete_task(self, task_id: int, *, now: datetime | None = None) -> None:
        stamp = format_iso_local(now_local(now))
        with self.connect() as conn:
            self._cancel_task_reminders_conn(conn, task_id, None, "Task deleted", stamp)
            # Detach task_id in reminder_history so ON DELETE CASCADE preserves audit history
            conn.execute("UPDATE reminder_history SET task_id = NULL WHERE task_id = ?", (task_id,))
            conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))

    def set_task_paused(
        self,
        task_id: int,
        paused: bool,
        *,
        now: datetime | None = None,
    ) -> TaskRecord:
        """Pause or resume a repeating task series."""
        now_dt = now_local(now)
        stamp = format_iso_local(now_dt)
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if row is None:
                raise ValueError(f"Task {task_id} not found")
            conn.execute(
                "UPDATE tasks SET is_paused = ?, updated_at = ? WHERE id = ?",
                (1 if paused else 0, stamp, task_id),
            )
            new_row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            task = self._row_to_task(new_row)
            if paused:
                self._cancel_task_reminders_conn(conn, task_id, None, "Daily task paused", stamp)
            elif task.notify_at_time or task.reminder_mode != REMINDER_NONE:
                next_d = self.next_occurrence_date(task, today=now_dt.date(), conn=conn)
                if next_d is not None:
                    self._sync_task_reminder(conn, task, next_d, stamp=stamp, force_reschedule=True)
            return task

    def move_task_to_date(
        self,
        task_id: int,
        target_date: str | date,
        *,
        now: datetime | None = None,
    ) -> TaskRecord:
        """Move an explicit (usually 'once') task to a chosen date without losing details."""
        target_str = parse_date(target_date).isoformat()
        stamp = format_iso_local(now_local(now))
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if row is None:
                raise ValueError(f"Task {task_id} not found")
            old_task = self._row_to_task(row)
            old_due = old_task.due_date
            conn.execute(
                "UPDATE tasks SET due_date = ?, updated_at = ? WHERE id = ?",
                (target_str, stamp, task_id),
            )
            conn.execute(
                "DELETE FROM task_instances WHERE task_id = ? AND occurrence_date = ? AND status != 'done'",
                (task_id, old_due),
            )
            conn.execute(
                "DELETE FROM reminders WHERE task_id = ? AND occurrence_date = ? AND status IN ('waiting', 'waiting_choice')",
                (task_id, old_due),
            )
            new_row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            new_task = self._row_to_task(new_row)
            if not new_task.is_paused:
                self._sync_task_reminder(conn, new_task, target_str, stamp=stamp, force_reschedule=True)
            return new_task

    # ------------------------------------------------- Occurrences & Queries
    def get_tasks_for_date(self, day: str | date) -> list[TaskOccurrence]:
        """Return all active (non-paused) task occurrences for a local date, sorted by time."""
        target = parse_date(day)
        target_str = target.isoformat()
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM tasks
                WHERE is_paused = 0
                  AND (
                    (repeat_mode = 'once' AND due_date = ?)
                    OR (repeat_mode != 'once' AND due_date <= ?)
                  )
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
        source: str = "app",
        now: datetime | None = None,
    ) -> None:
        occ_str = parse_date(occurrence_date).isoformat()
        now_dt = now_local(now)
        stamp = format_iso_local(now_dt)
        with self.connect() as conn:
            if done:
                conn.execute(
                    """
                    INSERT INTO task_instances (task_id, occurrence_date, status, completed_at)
                    VALUES (?, ?, 'done', ?)
                    ON CONFLICT(task_id, occurrence_date)
                    DO UPDATE SET status = 'done', completed_at = excluded.completed_at
                    """,
                    (task_id, occ_str, stamp),
                )
                t_row = conn.execute("SELECT title FROM tasks WHERE id = ?", (task_id,)).fetchone()
                t_title = t_row["title"] if t_row else ""
                conn.execute(
                    """
                    INSERT INTO reminder_history (
                        task_id, occurrence_date, title, status, reason, channel, fired_at
                    ) VALUES (?, ?, ?, 'Completed', ?, ?, ?)
                    """,
                    (
                        task_id,
                        occ_str,
                        t_title,
                        f"Completed at {now_dt.strftime('%H:%M')} ({source})",
                        source,
                        stamp,
                    ),
                )
                self._cancel_task_reminders_conn(conn, task_id, occ_str, "Task completed", stamp)
            else:
                conn.execute(
                    "DELETE FROM task_instances WHERE task_id = ? AND occurrence_date = ?",
                    (task_id, occ_str),
                )
                # Re-arm cancelled unfired notifications if task still has notifications enabled
                rem_rows = conn.execute(
                    "SELECT * FROM reminders WHERE task_id = ? AND occurrence_date = ?",
                    (task_id, occ_str),
                ).fetchall()
                for rem_row in rem_rows:
                    if rem_row["status"] == REMINDER_STATUS_CANCELLED and int(rem_row["fired_count"] or 0) == 0:
                        conn.execute(
                            "UPDATE reminders SET status = ?, completed_at = NULL, updated_at = ? WHERE id = ?",
                            (REMINDER_STATUS_WAITING, stamp, rem_row["id"]),
                        )

    def skip_occurrence(
        self,
        task_id: int,
        occurrence_date: str | date,
        *,
        now: datetime | None = None,
    ) -> None:
        """Skip a single day of a task without altering the repeating rule."""
        occ_str = parse_date(occurrence_date).isoformat()
        stamp = format_iso_local(now_local(now))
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
            self._cancel_task_reminders_conn(conn, task_id, occ_str, "Occurrence skipped", stamp)

    def get_repeating_tasks(self, *, include_paused: bool = True) -> list[TaskRecord]:
        """Return ONLY repeating tasks (daily / weekdays / weekly). Normal one-time tasks never appear."""
        sql = """
            SELECT * FROM tasks
            WHERE repeat_mode IN ('daily', 'weekdays', 'weekly')
        """
        if not include_paused:
            sql += " AND is_paused = 0"
        sql += " ORDER BY is_paused ASC, CASE WHEN start_time IS NULL THEN 1 ELSE 0 END, start_time ASC, id ASC"
        with self.connect() as conn:
            rows = conn.execute(sql).fetchall()
        return [self._row_to_task(r) for r in rows]

    def get_daily_tasks_overview(self, today: str | date | None = None) -> list[dict[str, Any]]:
        """Return repeating tasks enriched with today's status and next occurrence date."""
        today_d = parse_date(today) if today is not None else today_local()
        today_str = today_d.isoformat()
        tasks = self.get_repeating_tasks(include_paused=True)
        with self.connect() as conn:
            inst_rows = conn.execute(
                "SELECT task_id, occurrence_date, status FROM task_instances WHERE occurrence_date >= ?",
                (today_str,),
            ).fetchall()
            inst_map = {(int(r["task_id"]), r["occurrence_date"]): r["status"] for r in inst_rows}

            result: list[dict[str, Any]] = []
            for task in tasks:
                scheduled_today = not task.is_paused and occurs_on(task, today_d)
                raw_inst = inst_map.get((task.id, today_str), "open")
                if task.is_paused:
                    today_status = "Paused"
                elif not scheduled_today:
                    today_status = "Not scheduled today"
                elif raw_inst == "done":
                    today_status = "Done"
                elif raw_inst == "skipped":
                    today_status = "Skipped"
                else:
                    today_status = "Pending"

                next_date = self.next_occurrence_date(
                    task,
                    today=today_d,
                    inst_map=inst_map,
                )
                result.append(
                    {
                        "task": task,
                        "scheduled_today": scheduled_today,
                        "today_status": today_status,
                        "is_done_today": scheduled_today and raw_inst == "done",
                        "next_occurrence": next_date,
                    }
                )
        return result

    def next_occurrence_date(
        self,
        task: TaskRecord,
        *,
        today: date | None = None,
        conn: sqlite3.Connection | None = None,
        inst_map: dict[tuple[int, str], str] | None = None,
    ) -> str | None:
        """Compute next non-done, non-skipped occurrence date for a task (or None if paused)."""
        if task.is_paused:
            return None
        start_d = today or today_local()
        if inst_map is None:
            if conn is not None:
                rows = conn.execute(
                    "SELECT occurrence_date, status FROM task_instances WHERE task_id = ? AND occurrence_date >= ?",
                    (task.id, start_d.isoformat()),
                ).fetchall()
            else:
                with self.connect() as c:
                    rows = c.execute(
                        "SELECT occurrence_date, status FROM task_instances WHERE task_id = ? AND occurrence_date >= ?",
                        (task.id, start_d.isoformat()),
                    ).fetchall()
            inst_map = {(task.id, r["occurrence_date"]): r["status"] for r in rows}

        for offset in range(0, 366):
            cand = start_d + timedelta(days=offset)
            if not occurs_on(task, cand):
                continue
            cand_str = cand.isoformat()
            st = inst_map.get((task.id, cand_str), "open")
            if st in ("done", "skipped"):
                continue
            return cand_str
        return None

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
                    WHERE is_paused = 0
                      AND (
                        (repeat_mode = 'once' AND due_date BETWEEN ? AND ?)
                        OR (repeat_mode != 'once' AND due_date <= ?)
                      )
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

    # ------------------------------------------------- Standalone & Task Reminders
    def create_reminder(
        self,
        *,
        title: str,
        fire_at: datetime | str,
        behavior: str,
        category: str | None = None,
        notes: str = "",
        call_person: str = "",
        call_phone: str = "",
        important: bool = False,
        task_id: int | None = None,
        occurrence_date: str | None = None,
        item_kind: str = REMINDER_ITEM_KIND_REMINDER,
        notify_stage: str = REMINDER_STAGE_MAIN,
        now: datetime | None = None,
    ) -> ReminderRecord:
        clean_title = title.strip()
        if not clean_title:
            raise ValueError("Reminder title cannot be empty")
        if behavior not in REMINDER_BEHAVIORS:
            raise ValueError(f"Invalid reminder behavior: {behavior!r}")
        fire_dt = parse_iso_local(fire_at) if isinstance(fire_at, str) else now_local(fire_at)
        assert fire_dt is not None
        fire_iso = format_iso_local(fire_dt)
        stamp = format_iso_local(now_local(now))

        if category is None:
            resolved_cat = (
                REMINDER_CATEGORY_CALL
                if (call_person.strip() or call_phone.strip())
                else REMINDER_CATEGORY_WORK
            )
        elif category in REMINDER_CATEGORIES:
            resolved_cat = category
        else:
            resolved_cat = REMINDER_CATEGORY_WORK

        if item_kind == REMINDER_ITEM_KIND_REMINDER and resolved_cat != REMINDER_CATEGORY_CALL:
            clean_person = ""
            clean_phone = ""
        else:
            clean_person = call_person.strip()
            clean_phone = call_phone.strip()

        occ_date = occurrence_date or fire_dt.date().isoformat()

        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO reminders (
                    task_id, occurrence_date, title, call_person, call_phone,
                    important, behavior, status, fire_at, base_fire_at,
                    last_fired_at, fired_count, step_seq, completed_at,
                    created_at, updated_at, category, notes, item_kind, notify_stage
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'waiting', ?, ?, NULL, 0, 0, NULL, ?, ?, ?, ?, ?, ?)
                """,
                (
                    task_id,
                    occ_date,
                    clean_title,
                    clean_person,
                    clean_phone,
                    1 if important else 0,
                    behavior,
                    fire_iso,
                    fire_iso,
                    stamp,
                    stamp,
                    resolved_cat,
                    notes.strip(),
                    item_kind,
                    notify_stage,
                ),
            )
            rid = int(cur.lastrowid)
            row = conn.execute("SELECT * FROM reminders WHERE id = ?", (rid,)).fetchone()
            return self._row_to_reminder(row)

    def get_reminder(self, reminder_id: int) -> ReminderRecord | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM reminders WHERE id = ?", (reminder_id,)).fetchone()
            return self._row_to_reminder(row) if row else None

    def update_reminder(
        self,
        reminder_id: int,
        *,
        title: str,
        fire_at: datetime | str,
        behavior: str,
        category: str | None = None,
        notes: str | None = None,
        call_person: str = "",
        call_phone: str = "",
        important: bool = False,
        now: datetime | None = None,
    ) -> ReminderRecord:
        clean_title = title.strip()
        if not clean_title:
            raise ValueError("Reminder title cannot be empty")
        if behavior not in REMINDER_BEHAVIORS:
            raise ValueError(f"Invalid reminder behavior: {behavior!r}")
        fire_dt = parse_iso_local(fire_at) if isinstance(fire_at, str) else now_local(fire_at)
        assert fire_dt is not None
        fire_iso = format_iso_local(fire_dt)
        stamp = format_iso_local(now_local(now))

        with self.connect() as conn:
            old = conn.execute("SELECT * FROM reminders WHERE id = ?", (reminder_id,)).fetchone()
            if old is None:
                raise ValueError(f"Reminder {reminder_id} not found")

            old_cat = old["category"] if "category" in old.keys() and old["category"] in REMINDER_CATEGORIES else REMINDER_CATEGORY_WORK
            resolved_cat = category if category in REMINDER_CATEGORIES else old_cat
            resolved_notes = (old["notes"] or "") if notes is None else notes.strip()
            item_kind = old["item_kind"] if "item_kind" in old.keys() else REMINDER_ITEM_KIND_REMINDER

            if item_kind == REMINDER_ITEM_KIND_REMINDER and resolved_cat != REMINDER_CATEGORY_CALL:
                clean_person = ""
                clean_phone = ""
            else:
                clean_person = call_person.strip()
                clean_phone = call_phone.strip()

            new_status = old["status"]
            new_step = int(old["step_seq"] or 0)
            new_base = old["base_fire_at"]
            new_occ = old["occurrence_date"]
            if old["fire_at"] != fire_iso:
                new_status = REMINDER_STATUS_WAITING
                new_step += 1
                new_base = fire_iso
                if old["task_id"] is None:
                    new_occ = fire_dt.date().isoformat()

            conn.execute(
                """
                UPDATE reminders
                SET title = ?, call_person = ?, call_phone = ?, important = ?,
                    behavior = ?, status = ?, fire_at = ?, base_fire_at = ?,
                    occurrence_date = ?, step_seq = ?, updated_at = ?,
                    category = ?, notes = ?
                WHERE id = ?
                """,
                (
                    clean_title,
                    clean_person,
                    clean_phone,
                    1 if important else 0,
                    behavior,
                    new_status,
                    fire_iso,
                    new_base,
                    new_occ,
                    new_step,
                    stamp,
                    resolved_cat,
                    resolved_notes,
                    reminder_id,
                ),
            )
            if old["task_id"] is not None:
                conn.execute(
                    "UPDATE tasks SET reminder_behavior = ?, updated_at = ? WHERE id = ?",
                    (behavior, stamp, old["task_id"]),
                )
            row = conn.execute("SELECT * FROM reminders WHERE id = ?", (reminder_id,)).fetchone()
            return self._row_to_reminder(row)

    def delete_reminder(self, reminder_id: int, *, now: datetime | None = None) -> None:
        stamp = format_iso_local(now_local(now))
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM reminders WHERE id = ?", (reminder_id,)).fetchone()
            if row is None:
                return
            if row["status"] in (REMINDER_STATUS_WAITING, REMINDER_STATUS_WAITING_CHOICE):
                conn.execute(
                    """
                    INSERT INTO reminder_history (
                        task_id, occurrence_date, title, status, reason, channel, fired_at
                    ) VALUES (?, ?, ?, 'Cancelled', 'Reminder deleted', 'app', ?)
                    """,
                    (row["task_id"], row["occurrence_date"], row["title"], stamp),
                )
            conn.execute("DELETE FROM reminders WHERE id = ?", (reminder_id,))

    def list_active_reminders(self, *, standalone_only: bool = False) -> list[ReminderRecord]:
        """Return active reminders (waiting / waiting_choice) sorted by next reminder time."""
        sql = """
            SELECT * FROM reminders
            WHERE status IN ('waiting', 'waiting_choice')
        """
        if standalone_only:
            sql += " AND item_kind = 'reminder'"
        sql += " ORDER BY fire_at ASC, id ASC"
        with self.connect() as conn:
            rows = conn.execute(sql).fetchall()
        return [self._row_to_reminder(r) for r in rows]

    def list_waiting_choice_reminders(self) -> list[ReminderRecord]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM reminders
                WHERE status = 'waiting_choice'
                  AND item_kind = 'reminder'
                ORDER BY last_fired_at DESC, id DESC
                """
            ).fetchall()
        return [self._row_to_reminder(r) for r in rows]

    def list_reminders_for_date(
        self,
        day: str | date,
        *,
        include_done: bool = False,
    ) -> list[ReminderRecord]:
        """Return standalone flexible reminders scheduled for a given local date."""
        day_str = parse_date(day).isoformat()
        statuses = "('waiting', 'waiting_choice', 'done', 'removed')" if include_done else "('waiting', 'waiting_choice')"
        with self.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM reminders
                WHERE item_kind = 'reminder'
                  AND status IN {statuses}
                  AND substr(fire_at, 1, 10) = ?
                ORDER BY fire_at ASC, id ASC
                """,
                (day_str,),
            ).fetchall()
        return [self._row_to_reminder(r) for r in rows]

    def get_pending_past_reminders(self, today: str | date | None = None) -> list[ReminderRecord]:
        """Return standalone reminders from before today with no final action (never auto-moved/deleted)."""
        today_str = (parse_date(today) if today is not None else today_local()).isoformat()
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM reminders
                WHERE item_kind = 'reminder'
                  AND status IN ('waiting', 'waiting_choice')
                  AND substr(fire_at, 1, 10) < ?
                ORDER BY fire_at ASC, id ASC
                """,
                (today_str,),
            ).fetchall()
        return [self._row_to_reminder(r) for r in rows]

    def get_month_reminder_counts(self, year: int, month: int) -> dict[str, int]:
        """Return {YYYY-MM-DD: count} for active standalone reminders in the given local month."""
        first_day = date(year, month, 1)
        next_month = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
        last_day = next_month - timedelta(days=1)
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT substr(fire_at, 1, 10) AS day_str, COUNT(*) AS cnt
                FROM reminders
                WHERE item_kind = 'reminder'
                  AND status IN ('waiting', 'waiting_choice')
                  AND substr(fire_at, 1, 10) BETWEEN ? AND ?
                GROUP BY day_str
                """,
                (first_day.isoformat(), last_day.isoformat()),
            ).fetchall()
        return {r["day_str"]: int(r["cnt"]) for r in rows}

    def get_task_notification_map(self, occurrence_date: str | date) -> dict[int, ReminderRecord]:
        """Return main notification record per task_id for a given occurrence date."""
        occ_str = parse_date(occurrence_date).isoformat()
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM reminders
                WHERE item_kind = 'task_notify'
                  AND occurrence_date = ?
                  AND notify_stage = 'main'
                ORDER BY id ASC
                """,
                (occ_str,),
            ).fetchall()
        return {int(r["task_id"]): self._row_to_reminder(r) for r in rows if r["task_id"] is not None}

    def list_completed_reminders(
        self,
        *,
        search: str = "",
        from_date: str | date | None = None,
        to_date: str | date | None = None,
    ) -> list[ReminderRecord]:
        """Return finished/removed one-time or done reminders ordered newest first."""
        sql = """
            SELECT * FROM reminders
            WHERE item_kind = 'reminder'
              AND status IN ('done', 'removed')
        """
        params: list[Any] = []
        if from_date is not None:
            sql += " AND substr(COALESCE(completed_at, last_fired_at, fire_at), 1, 10) >= ?"
            params.append(parse_date(from_date).isoformat())
        if to_date is not None:
            sql += " AND substr(COALESCE(completed_at, last_fired_at, fire_at), 1, 10) <= ?"
            params.append(parse_date(to_date).isoformat())
        if search.strip():
            needle = f"%{search.strip().lower()}%"
            sql += (
                " AND (LOWER(title) LIKE ? OR LOWER(call_person) LIKE ?"
                " OR LOWER(category) LIKE ? OR LOWER(notes) LIKE ?"
                " OR substr(COALESCE(completed_at, last_fired_at, fire_at), 1, 10) LIKE ?)"
            )
            params.extend([needle, needle, needle, needle, needle])
        sql += " ORDER BY COALESCE(completed_at, last_fired_at, fire_at) DESC, id DESC"
        with self.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_reminder(r) for r in rows]

    def ensure_upcoming_task_reminders(self, *, now: datetime | None = None) -> None:
        """Ensure active repeating/one-time tasks have notification rows for [today, today+1, today+2]."""
        now_dt = now_local(now)
        today_d = now_dt.date()
        lookahead = [today_d + timedelta(days=offset) for offset in (0, 1, 2)]
        lookahead_end = lookahead[-1].isoformat()
        stamp = format_iso_local(now_dt)

        with self.connect() as conn:
            tasks = [
                self._row_to_task(r)
                for r in conn.execute(
                    """
                    SELECT * FROM tasks
                    WHERE is_paused = 0
                      AND (notify_at_time = 1 OR reminder_mode != 'none')
                      AND due_date <= ?
                    """,
                    (lookahead_end,),
                ).fetchall()
            ]
            inst_rows = conn.execute(
                "SELECT task_id, occurrence_date, status FROM task_instances"
            ).fetchall()
            inst_map = {(int(r["task_id"]), r["occurrence_date"]): r["status"] for r in inst_rows}

            for task in tasks:
                dates = [parse_date(task.due_date)] if task.repeat_mode == REPEAT_ONCE else [
                    d for d in lookahead if occurs_on(task, d)
                ]
                for d in dates:
                    d_str = d.isoformat()
                    if inst_map.get((task.id, d_str)) in ("done", "skipped"):
                        continue
                    self._sync_task_reminder(conn, task, d_str, stamp=stamp, force_reschedule=False)

    # ----------------------------------------------------- History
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
            for rt in self.get_repeating_tasks(include_paused=True):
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
                reminder_behavior=str(item.get("reminder_behavior") or REMINDER_BEHAVIOR_ONE_TIME),
                warn_10m_before=bool(item.get("warn_10m_before", False)),
                notify_at_time=bool(item.get("notify_at_time", False)),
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
                "reminders": [
                    dict(r) for r in src_conn.execute("SELECT * FROM reminders ORDER BY id").fetchall()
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
                reminder_behavior=REMINDER_BEHAVIOR_ASK_NEXT,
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
                reminder_behavior=REMINDER_BEHAVIOR_ONE_TIME,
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
