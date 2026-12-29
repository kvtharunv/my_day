"""Routine templates: named sets of tasks applied to a date or weekdays."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

from .db import Database, now_str


def template_tasks_json(tasks: list[dict]) -> str:
    import json
    return json.dumps(tasks, ensure_ascii=False)


def parse_template_tasks(json_text: str) -> list[dict]:
    import json
    try:
        data = json.loads(json_text or "[]")
    except ValueError:
        return []
    if not isinstance(data, list):
        return []
    return data


def add_template(db: Database, name: str, tasks_json: str) -> int:
    cur = db.conn.execute(
        "INSERT INTO templates (name, created_at, tasks_json) VALUES (?, ?, ?)",
        (name, now_str(), tasks_json))
    db.conn.commit()
    return cur.lastrowid


def find_duplicates(db: Database, tasks: list[dict], on_date: date) -> list[str]:
    """Return titles that already exist on the same date+time (exact duplicates)."""
    dupes = []
    existing = db.tasks_for_date(on_date)
    for spec in tasks:
        due = on_date + timedelta(days=int(spec.get("offset_days", 0)))
        for t in existing:
            if (t["title"].strip().lower() == spec["title"].strip().lower()
                    and (t["start_time"] or "") == (spec.get("start_time") or "")):
                dupes.append(spec["title"])
                break
    return dupes


def apply_template(db: Database, template: dict, on_date: date,
                   skip_duplicates: bool = True) -> dict:
    """Apply template tasks to on_date (+ offset_days per task).

    Returns {"applied": int, "skipped": [titles], "skipped_count": int}.
    Applying twice does not duplicate: exact title+date+time matches are
    skipped and reported.
    """
    import json
    specs = json.loads(template["tasks_json"])
    applied = 0
    skipped = []
    today = date.today()
    for spec in specs:
        due = on_date + timedelta(days=int(spec.get("offset_days", 0)))
        # Only create tasks from today onwards (templates are explicit intent,
        # but we never backfill the past).
        if due < today:
            due = today
        dupe = any(
            t["title"].strip().lower() == spec["title"].strip().lower()
            and (t["start_time"] or "") == (spec.get("start_time") or "")
            for t in db.tasks_for_date(due)
        )
        if dupe:
            skipped.append(spec["title"])
            if not skip_duplicates:
                continue
            continue
        fields = {
            "title": spec["title"],
            "notes": spec.get("notes", ""),
            "due_date": due.isoformat(),
            "start_time": spec.get("start_time") or None,
            "priority": spec.get("priority", "normal"),
            "important": 1 if spec.get("important") else 0,
            "task_type": spec.get("task_type", "Task"),
            "call_person": spec.get("call_person", ""),
            "call_phone": spec.get("call_phone", ""),
            "repeat_mode": spec.get("repeat_mode", "once"),
            "reminder_mode": spec.get("reminder_mode", "none"),
            "custom_minutes": int(spec.get("custom_minutes", 0) or 0),
        }
        db.add_task(fields)
        applied += 1
    return {"applied": applied, "skipped": skipped, "skipped_count": len(skipped)}


def delete_template(db: Database, tid: int) -> None:
    db.conn.execute("DELETE FROM templates WHERE id = ?", (tid,))
    db.conn.commit()


def apply_to_weekdays(db: Database, template: dict, from_date: date,
                      weeks: int = 4, skip_duplicates: bool = True) -> dict:
    """Apply template to every weekday in the next `weeks` weeks."""
    total = {"applied": 0, "skipped": [], "skipped_count": 0}
    d = from_date
    end = from_date + timedelta(weeks=weeks)
    while d <= end:
        if d.weekday() < 5:
            r = apply_template(db, template, d, skip_duplicates)
            total["applied"] += r["applied"]
            total["skipped"].extend(r["skipped"])
        d += timedelta(days=1)
    total["skipped_count"] = len(total["skipped"])
    return total
