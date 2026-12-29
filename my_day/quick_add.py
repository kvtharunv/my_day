"""Quick-add parser: plain words -> task fields. Local rules only, no AI/API.

Always returns a preview the user must confirm; a bad input asks instead of
guessing.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from .constants import TZ
from .db import parse_date, parse_time, local_now

MARKERS = (
    "today", "tomorrow", "monday", "tuesday", "wednesday", "thursday",
    "friday", "saturday", "sunday", "mon", "tue", "wed", "thu", "fri",
    "sat", "sun", "daily", "weekdays", "weekly", "important",
    "remind", "min", "mins", "minute", "minutes", "hour", "hours",
    "day", "days", "before", "am", "pm",
)


@dataclass
class ParseResult:
    ok: bool = False
    reason: str = ""
    title: str = ""
    notes: str = ""
    due_date: Optional[date] = None
    start_time: Optional[str] = None
    priority: str = "normal"
    important: bool = False
    task_type: str = "Task"
    call_person: str = ""
    call_phone: str = ""
    repeat_mode: str = "once"
    reminder_mode: str = "none"
    custom_minutes: int = 0
    preview: str = ""
    problems: list = field(default_factory=list)


def _weekday_delta(name: str, today: date) -> int:
    target = {
        "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
        "friday": 4, "saturday": 5, "sunday": 6,
        "mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6,
    }[name.lower()]
    delta = (target - today.weekday()) % 7
    return delta


def parse(text: str, now: Optional[datetime] = None) -> ParseResult:
    now = now or local_now()
    today = now.date()
    raw = (text or "").strip()
    if not raw:
        return ParseResult(ok=False, reason="empty",
                           problems=["I didn't catch a task. Try: "
                                     "Pay bill today 6 PM important"])

    result = ParseResult(ok=True)
    remaining = raw

    # --- Call type -------------------------------------------------------
    m = re.match(r"^\s*call\s+(.+)$", remaining, re.I)
    if m:
        result.task_type = "Call"
        person_phrase = m.group(1).strip()
        remaining = person_phrase

    # --- Reminder: "remind 10 min before" / "remind 1 hour before" -------
    m = re.search(
        r"remind\s+(\d+)\s*(min|mins|minute|minutes|hour|hours|day|days)\s*before",
        remaining, re.I)
    if m:
        amount = int(m.group(1))
        unit = m.group(2).lower().rstrip("s")
        if unit in ("min", "minute"):
            result.custom_minutes = amount
            result.reminder_mode = "10min" if amount == 10 else "custom"
        elif unit in ("hour", "hours"):
            result.custom_minutes = amount * 60
            result.reminder_mode = "1hour" if amount == 1 else "custom"
        else:  # day/days
            result.custom_minutes = amount * 24 * 60
            result.reminder_mode = "1day" if amount == 1 else "custom"
        remaining = remaining[:m.start()] + remaining[m.end():]

    # --- Repeat ----------------------------------------------------------
    if re.search(r"\bevery\s+weekday\b|\bweekdays\b|\bmon.?fri\b", remaining, re.I):
        result.repeat_mode = "weekdays"
        remaining = re.sub(r"\b(every\s+)?weekdays\b|\bmon.?fri\b", "", remaining, flags=re.I)
    elif re.search(r"\bdaily\b", remaining, re.I):
        result.repeat_mode = "daily"
        remaining = re.sub(r"\bdaily\b", "", remaining, flags=re.I)
    elif re.search(r"\bweekly\b", remaining, re.I):
        result.repeat_mode = "weekly"
        remaining = re.sub(r"\bweekly\b", "", remaining, flags=re.I)

    # --- Important -------------------------------------------------------
    if re.search(r"\bimportant\b", remaining, re.I):
        result.important = True
        remaining = re.sub(r"\bimportant\b", "", remaining, flags=re.I)

    # --- Time ------------------------------------------------------------
    time_match = None
    m1 = re.search(r"(\d{1,2}):(\d{2})\s*(am|pm)\b", remaining, re.I)
    m2 = re.search(r"(\d{1,2})\s*(am|pm)\b", remaining, re.I)
    m3 = re.search(r"(\d{1,2}):(\d{2})\b", remaining, re.I)
    pt = None
    if m1:
        time_match = m1
        hm = f"{int(m1.group(1)):02d}:{int(m1.group(2)):02d}"
        pt = parse_time(hm + " " + m1.group(3))
    elif m2:
        time_match = m2
        pt = parse_time(f"{int(m2.group(1)):02d}:00 " + m2.group(2))
    elif m3:
        time_match = m3
        pt = parse_time(f"{int(m3.group(1)):02d}:{int(m3.group(2)):02d}")
    if pt:
        result.start_time = f"{pt.hour:02d}:{pt.minute:02d}"
        remaining = remaining[:time_match.start()] + remaining[time_match.end():]

    # --- Date ------------------------------------------------------------
    result.due_date = today
    date_token = None
    m = re.search(r"\btomorrow\b", remaining, re.I)
    if m:
        result.due_date = today + timedelta(days=1)
        date_token = m
        remaining = remaining[:m.start()] + remaining[m.end():]
    else:
        for name in ("monday", "tuesday", "wednesday", "thursday", "friday",
                     "saturday", "sunday", "mon", "tue", "wed", "thu", "fri",
                     "sat", "sun"):
            m = re.search(rf"\b{name}\b", remaining, re.I)
            if m:
                result.due_date = today + timedelta(days=_weekday_delta(name, today))
                date_token = m
                remaining = remaining[:m.start()] + remaining[m.end():]
                break
    if date_token is None:
        m = re.search(r"\btoday\b", remaining, re.I)
        if m:
            remaining = remaining[:m.start()] + remaining[m.end():]

    # --- Leftover is the title -------------------------------------------
    title = remaining.strip()
    title = re.sub(r"\s+", " ", title).strip(" ,.-")
    result.title = title

    if result.task_type == "Call" and not result.call_person:
        result.call_person = title.split()[0] if title.split() else ""

    # --- Preview text ----------------------------------------------------
    when = result.due_date.strftime("%a %d %b")
    if result.start_time:
        when += f" {result.start_time}"
    parts = [f"title: {result.title or '(none)'}", f"date: {when}",
             f"type: {result.task_type}", f"repeat: {result.repeat_mode}"]
    if result.call_person:
        parts.append(f"call: {result.call_person}")
    if result.important:
        parts.append("important: yes")
    if result.reminder_mode != "none":
        parts.append(f"reminder: {result.reminder_mode}"
                     + (f" ({result.custom_minutes} min before)"
                        if result.reminder_mode == "custom" else ""))
    result.preview = "I understood: " + "; ".join(parts)

    if not result.title:
        result.ok = False
        result.reason = "no_title"
        result.problems = ["I couldn't tell what the task is. Please rephrase, e.g. "
                           "'Pay bill today 6 PM important'."]
    return result


def preview_for(result: ParseResult) -> str:
    return result.preview
