"""Local rule-based Quick-Add parser (no AI, no network, preview before save)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from .constants import (
    PRIORITY_HIGH,
    PRIORITY_LOW,
    PRIORITY_NORMAL,
    REMINDER_10M,
    REMINDER_1D,
    REMINDER_1H,
    REMINDER_AT_START,
    REMINDER_CATEGORY_CALL,
    REMINDER_CATEGORY_MEETING,
    REMINDER_CATEGORY_OTHER,
    REMINDER_CATEGORY_PAYMENT,
    REMINDER_CATEGORY_PERSONAL,
    REMINDER_CATEGORY_WORK,
    REMINDER_CUSTOM,
    REMINDER_LABELS,
    REMINDER_NONE,
    REPEAT_DAILY,
    REPEAT_ONCE,
    REPEAT_WEEKDAYS,
    REPEAT_WEEKLY,
    TYPE_CALL,
    TYPE_MEETING,
    TYPE_ROUTINE,
    TYPE_TASK,
)
from .timeutil import compute_reminder_fire_at, format_time_12h, now_local

WEEKDAY_MAP = {
    "mon": 0,
    "monday": 0,
    "tue": 1,
    "tues": 1,
    "tuesday": 1,
    "wed": 2,
    "wednesday": 2,
    "thu": 3,
    "thur": 3,
    "thurs": 3,
    "thursday": 3,
    "fri": 4,
    "friday": 4,
    "sat": 5,
    "saturday": 5,
    "sun": 6,
    "sunday": 6,
}

MONTH_MAP = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}


@dataclass
class QuickAddParseResult:
    """Structured parse output shown to the user before saving."""

    raw_text: str
    ok: bool
    needs_clarification: bool
    title: str
    due_date: str  # YYYY-MM-DD local
    start_time: str | None  # HH:MM 24h
    priority: str
    important: bool
    task_type: str
    call_person: str
    repeat_mode: str
    reminder_mode: str
    custom_minutes: int
    explicit_date: bool
    item_kind: str = "task"  # "task" | "reminder"
    kind_uncertain: bool = False
    reminder_category: str = REMINDER_CATEGORY_WORK
    warn_10m_before: bool = False
    preview_reminder_time: str | None = None
    questions: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _remove_span(text: str, start: int, end: int) -> str:
    left = text[:start]
    right = text[end:]
    if left and not left.endswith(" ") and right and not right.startswith(" "):
        return left + " " + right
    return left + right


def _extract_call_person(title: str) -> str:
    m = re.match(r"(?i)^call\s+(.+)$", title.strip())
    if not m:
        return ""
    rest = m.group(1).strip()
    # Stop at common prepositions like about / re / regarding / for / on
    rest = re.split(r"(?i)\s+(?:about|regarding|re:|for)\s+", rest, maxsplit=1)[0].strip()
    words = rest.split()
    if not words:
        return ""
    return " ".join(words[:3])


def _detect_reminder_category(cleaned_title: str) -> str:
    if re.search(r"(?i)\bcall\b", cleaned_title):
        return REMINDER_CATEGORY_CALL
    if re.search(r"(?i)\b(?:meeting|meet)\b", cleaned_title):
        return REMINDER_CATEGORY_MEETING
    if re.search(r"(?i)\b(?:pay|bill|rent|electricity|water|tax|emi|invoice|fee|recharge)\b", cleaned_title):
        return REMINDER_CATEGORY_PAYMENT
    if re.search(r"(?i)\b(?:doctor|dentist|grocer|family|birthday|personal|home|mom|dad)\b", cleaned_title):
        return REMINDER_CATEGORY_PERSONAL
    return REMINDER_CATEGORY_WORK


def parse_quick_add(text: str, *, now: datetime | None = None) -> QuickAddParseResult:
    """Parse plain-English task/reminder text using strict local rules; asks if unsure."""
    now_dt = now_local(now)
    today_d = now_dt.date()
    raw = text or ""
    working = raw.strip()

    questions: list[str] = []
    warnings: list[str] = []

    if not working or not re.search(r"[A-Za-z0-9]", working):
        return QuickAddParseResult(
            raw_text=raw,
            ok=False,
            needs_clarification=True,
            title="",
            due_date=today_d.isoformat(),
            start_time=None,
            priority=PRIORITY_NORMAL,
            important=False,
            task_type=TYPE_TASK,
            call_person="",
            repeat_mode=REPEAT_ONCE,
            reminder_mode=REMINDER_NONE,
            custom_minutes=0,
            explicit_date=False,
            questions=["Please enter a description (for example: 'Remind me to send report today 4 PM' or 'Call someone tomorrow 11 AM')."],
        )

    # 1. Detect reminder offset phrase vs standalone Reminder intent
    reminder_mode = REMINDER_NONE
    custom_minutes = 0
    reminder_requested = False
    item_kind = "task"
    kind_uncertain = False
    warn_10m_before = False
    stripped_reminder_prefix = False

    rem_patterns = [
        (
            re.compile(r"(?i)\bremind(?:\s+me)?\s+(?:at\s+start|on\s+time)\b"),
            "at_start",
        ),
        (
            re.compile(r"(?i)\bremind(?:\s+me)?\s+(\d+)\s*(min(?:ute)?s?|m)\s+before\b"),
            "minutes",
        ),
        (
            re.compile(r"(?i)\bremind(?:\s+me)?\s+(\d+)\s*(hours?|hrs?|h)\s+before\b"),
            "hours",
        ),
        (
            re.compile(r"(?i)\bremind(?:\s+me)?\s+(\d+)\s*(days?|d)\s+before\b"),
            "days",
        ),
    ]
    matched_rem = False
    for pat, unit in rem_patterns:
        m = pat.search(working)
        if m:
            matched_rem = True
            reminder_requested = True
            if unit == "at_start":
                reminder_mode = REMINDER_AT_START
            else:
                qty = int(m.group(1))
                if qty <= 0:
                    questions.append("Reminder offset must be greater than 0.")
                elif unit == "minutes":
                    if qty == 10:
                        reminder_mode = REMINDER_10M
                        warn_10m_before = True
                    elif qty == 60:
                        reminder_mode = REMINDER_1H
                    elif qty == 1440:
                        reminder_mode = REMINDER_1D
                    else:
                        reminder_mode = REMINDER_CUSTOM
                        custom_minutes = qty
                elif unit == "hours":
                    if qty == 1:
                        reminder_mode = REMINDER_1H
                    elif qty == 24:
                        reminder_mode = REMINDER_1D
                    else:
                        reminder_mode = REMINDER_CUSTOM
                        custom_minutes = qty * 60
                elif unit == "days":
                    if qty == 1:
                        reminder_mode = REMINDER_1D
                    else:
                        reminder_mode = REMINDER_CUSTOM
                        custom_minutes = qty * 1440
            working = _remove_span(working, m.start(), m.end())
            break

    if not matched_rem:
        lead_rem_pat = re.compile(
            r"(?i)^(?:please\s+)?(?:remind\s+me(?:\s+to|\s+about)?|reminder(?:\s+to|\s*:)?)\s+"
        )
        trail_rem_pat = re.compile(r"(?i)\bremind\s+me\b")
        bare_rem_pat = re.compile(r"(?i)^(?:please\s+)?(?:remind\s+me|reminder)\s*$")
        if bare_rem_pat.match(working):
            item_kind = "reminder"
            reminder_mode = REMINDER_AT_START
            stripped_reminder_prefix = True
            working = ""
        elif m_lead := lead_rem_pat.search(working):
            item_kind = "reminder"
            reminder_mode = REMINDER_AT_START
            stripped_reminder_prefix = True
            working = working[m_lead.end():].strip()
        elif m_trail := trail_rem_pat.search(working):
            item_kind = "reminder"
            reminder_mode = REMINDER_AT_START
            stripped_reminder_prefix = True
            working = _remove_span(working, m_trail.start(), m_trail.end())
        elif re.search(r"(?i)\bremind(?:er)?\b", working):
            # Unclear phrase like "remind someday" or "Remind John 4 PM"
            if re.search(r"(?i)\bremind\s+someday\b", working):
                reminder_requested = True
                questions.append(
                    "Could not understand the reminder phrase — try 'remind 10 min before', "
                    "'remind 1 hour before', 'remind 1 day before', or 'Remind me to ...'."
                )
            else:
                kind_uncertain = True
                questions.append(
                    "Unsure whether you want a Compulsory Task or a Flexible Reminder — please choose below."
                )

    # 2. Parse priority / important flags
    important = False
    priority = PRIORITY_NORMAL

    imp_pat = re.compile(r"(?i)\b(?:important|urgent)\b|!important\b")
    if imp_pat.search(working):
        important = True
        working = imp_pat.sub(" ", working)

    high_pat = re.compile(r"(?i)\bhigh\s+priority\b|!high\b")
    low_pat = re.compile(r"(?i)\blow\s+priority\b|!low\b")
    if high_pat.search(working):
        priority = PRIORITY_HIGH
        working = high_pat.sub(" ", working)
    elif low_pat.search(working):
        priority = PRIORITY_LOW
        working = low_pat.sub(" ", working)

    # 3. Parse repeat rule
    repeat_mode = REPEAT_ONCE
    repeat_explicit_weekday: int | None = None

    pat_weekdays = re.compile(r"(?i)\b(?:every\s+weekday|weekdays?|mon(?:day)?\s*-\s*fri(?:day)?)\b")
    pat_daily = re.compile(r"(?i)\b(?:every\s+day|daily)\b")
    pat_every_wd = re.compile(
        r"(?i)\bevery\s+(mon(?:day)?|tue(?:s|sday)?|wed(?:nesday)?|thu(?:rs|rsday)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?)\b"
    )
    pat_weekly = re.compile(r"(?i)\b(?:every\s+week|weekly)\b")

    if pat_weekdays.search(working):
        repeat_mode = REPEAT_WEEKDAYS
        working = pat_weekdays.sub(" ", working)
    elif pat_daily.search(working):
        repeat_mode = REPEAT_DAILY
        working = pat_daily.sub(" ", working)
    elif m_ewd := pat_every_wd.search(working):
        repeat_mode = REPEAT_WEEKLY
        repeat_explicit_weekday = WEEKDAY_MAP[m_ewd.group(1).lower()]
        working = _remove_span(working, m_ewd.start(), m_ewd.end())
    elif pat_weekly.search(working):
        repeat_mode = REPEAT_WEEKLY
        working = pat_weekly.sub(" ", working)

    # 4. Parse explicit dates (track matches to catch conflicting dates)
    parsed_dates: list[date] = []
    explicit_date = False

    # 4a. ISO YYYY-MM-DD
    for m in list(re.finditer(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", working)):
        y, mo, da = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            parsed_dates.append(date(y, mo, da))
            explicit_date = True
        except ValueError:
            questions.append(f"Invalid date '{m.group(0)}'. Please check month and day.")
        working = _remove_span(working, m.start(), m.end())

    # 4b. Slash/dash numeric DD/MM(/YYYY)
    for m in list(re.finditer(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b", working)):
        da, mo = int(m.group(1)), int(m.group(2))
        y_raw = m.group(3)
        y = today_d.year if not y_raw else (2000 + int(y_raw) if len(y_raw) == 2 else int(y_raw))
        try:
            cand = date(y, mo, da)
            if not y_raw and cand < today_d:
                cand = date(y + 1, mo, da)
            parsed_dates.append(cand)
            explicit_date = True
        except ValueError:
            questions.append(f"Invalid date '{m.group(0)}' (expected DD/MM or DD/MM/YYYY).")
        working = _remove_span(working, m.start(), m.end())

    # 4c. Named month dates: "30 Dec", "30 Dec 2026", "Dec 30"
    month_names = "|".join(sorted(MONTH_MAP.keys(), key=len, reverse=True))
    pat_d_mon = re.compile(rf"(?i)\b(?:on\s+)?(\d{{1,2}})\s+({month_names})(?:\s+(\d{{4}}))?\b")
    for m in list(pat_d_mon.finditer(working)):
        da = int(m.group(1))
        mo = MONTH_MAP[m.group(2).lower()]
        y = int(m.group(3)) if m.group(3) else today_d.year
        try:
            cand = date(y, mo, da)
            if not m.group(3) and cand < today_d:
                cand = date(y + 1, mo, da)
            parsed_dates.append(cand)
            explicit_date = True
        except ValueError:
            questions.append(f"Invalid date '{m.group(0).strip()}'.")
        working = _remove_span(working, m.start(), m.end())

    pat_mon_d = re.compile(rf"(?i)\b(?:on\s+)?({month_names})\s+(\d{{1,2}})(?:,?\s+(\d{{4}}))?\b")
    for m in list(pat_mon_d.finditer(working)):
        mo = MONTH_MAP[m.group(1).lower()]
        da = int(m.group(2))
        y = int(m.group(3)) if m.group(3) else today_d.year
        try:
            cand = date(y, mo, da)
            if not m.group(3) and cand < today_d:
                cand = date(y + 1, mo, da)
            parsed_dates.append(cand)
            explicit_date = True
        except ValueError:
            questions.append(f"Invalid date '{m.group(0).strip()}'.")
        working = _remove_span(working, m.start(), m.end())

    # 4d. Relative keywords: today / tomorrow / weekdays
    pat_today = re.compile(r"(?i)\b(?:on\s+)?today\b")
    for m in list(pat_today.finditer(working)):
        parsed_dates.append(today_d)
        explicit_date = True
        working = _remove_span(working, m.start(), m.end())

    pat_tmrw = re.compile(r"(?i)\b(?:on\s+)?(?:tomorrow|tmrw)\b")
    for m in list(pat_tmrw.finditer(working)):
        parsed_dates.append(today_d + timedelta(days=1))
        explicit_date = True
        working = _remove_span(working, m.start(), m.end())

    wd_names = "|".join(sorted(WEEKDAY_MAP.keys(), key=len, reverse=True))
    pat_wd = re.compile(rf"(?i)\b(?:(?:on|this)\s+|(next)\s+)?({wd_names})\b")
    for m in list(pat_wd.finditer(working)):
        is_next = bool(m.group(1))
        target_wd = WEEKDAY_MAP[m.group(2).lower()]
        days_ahead = (target_wd - today_d.weekday()) % 7
        if is_next and days_ahead == 0:
            days_ahead = 7
        parsed_dates.append(today_d + timedelta(days=days_ahead))
        explicit_date = True
        working = _remove_span(working, m.start(), m.end())

    if repeat_explicit_weekday is not None and not parsed_dates:
        days_ahead = (repeat_explicit_weekday - today_d.weekday()) % 7
        parsed_dates.append(today_d + timedelta(days=days_ahead))
        explicit_date = True

    if len(set(parsed_dates)) > 1:
        questions.append(
            "Multiple conflicting dates found ("
            + ", ".join(d.isoformat() for d in parsed_dates)
            + ") — which date did you mean?"
        )
        due_date = parsed_dates[0]
    elif parsed_dates:
        due_date = parsed_dates[0]
    else:
        due_date = today_d
        if repeat_mode == REPEAT_ONCE:
            warnings.append(f"No date mentioned — defaulted to Today ({today_d.isoformat()}).")

    # 5. Parse times (12h AM/PM, 24h HH:MM, and ambiguous "at N")
    parsed_times: list[str] = []

    pat_12h = re.compile(r"(?i)\b(?:at\s+|@\s*)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b")
    for m in list(pat_12h.finditer(working)):
        hr = int(m.group(1))
        mi = int(m.group(2)) if m.group(2) is not None else 0
        ampm = m.group(3).lower()
        if not (1 <= hr <= 12 and 0 <= mi <= 59):
            questions.append(f"Invalid 12-hour time '{m.group(0).strip()}'.")
        else:
            if ampm == "am":
                hr24 = 0 if hr == 12 else hr
            else:
                hr24 = 12 if hr == 12 else hr + 12
            parsed_times.append(f"{hr24:02d}:{mi:02d}")
        working = _remove_span(working, m.start(), m.end())

    pat_24h = re.compile(r"(?i)\b(?:at\s+|@\s*)?(\d{1,2}):(\d{2})\b")
    for m in list(pat_24h.finditer(working)):
        hr = int(m.group(1))
        mi = int(m.group(2))
        if not (0 <= hr <= 23 and 0 <= mi <= 59):
            questions.append(f"Invalid 24-hour time '{m.group(0).strip()}'.")
        else:
            parsed_times.append(f"{hr:02d}:{mi:02d}")
        working = _remove_span(working, m.start(), m.end())

    # Catch ambiguous "at 10" or "@ 9" without AM/PM or minutes
    pat_ambig_at = re.compile(r"(?i)(?:\bat\s+|@\s*)(\d{1,2})\b(?!\s*(?:am|pm|:|\d))")
    for m in list(pat_ambig_at.finditer(working)):
        num = int(m.group(1))
        if 0 <= num <= 23:
            questions.append(
                f"Time '{m.group(0).strip()}' is ambiguous — please add AM/PM or use 24-hour HH:MM."
            )
            working = _remove_span(working, m.start(), m.end())

    if len(set(parsed_times)) > 1:
        questions.append(
            "Multiple times found (" + ", ".join(parsed_times) + ") — which time should be used?"
        )
        start_time: str | None = parsed_times[0]
    elif parsed_times:
        start_time = parsed_times[0]
    else:
        start_time = None

    if reminder_requested and reminder_mode != REMINDER_NONE and start_time is None:
        questions.append("A reminder offset requires a start time (for example '11 AM' or '14:30').")
    if item_kind == "reminder" and start_time is None:
        questions.append("A reminder requires a scheduled notification time (for example '4 PM' or '16:00').")
    if item_kind == "reminder" and repeat_mode != REPEAT_ONCE:
        kind_uncertain = True
        questions.append(
            "Reminders are for one day's work, whereas repeating items are Daily Tasks — please choose Task or Reminder below."
        )

    # 6. Clean remaining title and detect task_type / reminder_category / call_person
    cleaned = re.sub(r"\s+", " ", working).strip(" ,;-")
    # Strip dangling trailing prepositions left after removing time/date tokens
    cleaned = re.sub(r"(?i)\s+(?:at|on|@)$", "", cleaned).strip(" ,;-")
    if stripped_reminder_prefix and cleaned and cleaned[0].islower():
        cleaned = cleaned[0].upper() + cleaned[1:]

    if not cleaned:
        questions.append("What is the title? (Only date/time/modifiers were found.)")

    task_type = TYPE_TASK
    call_person = ""
    if re.search(r"(?i)\bcall\b", cleaned):
        task_type = TYPE_CALL
        call_person = _extract_call_person(cleaned)
    elif re.search(r"(?i)\bmeeting\b", cleaned):
        task_type = TYPE_MEETING
    elif re.search(r"(?i)\broutine\b", cleaned):
        task_type = TYPE_ROUTINE

    reminder_category = (
        _detect_reminder_category(cleaned)
        if item_kind == "reminder"
        else (REMINDER_CATEGORY_CALL if task_type == TYPE_CALL else REMINDER_CATEGORY_WORK)
    )

    preview_reminder_time: str | None = None
    if reminder_mode != REMINDER_NONE and start_time is not None:
        fire_dt = compute_reminder_fire_at(
            due_date,
            start_time,
            reminder_mode,
            custom_minutes,
        )
        if fire_dt is not None:
            preview_reminder_time = f"{fire_dt.strftime('%H:%M')} ({format_time_12h(fire_dt.strftime('%H:%M'))})"

    needs_clarification = len(questions) > 0
    return QuickAddParseResult(
        raw_text=raw,
        ok=not needs_clarification,
        needs_clarification=needs_clarification,
        title=cleaned,
        due_date=due_date.isoformat(),
        start_time=start_time,
        priority=priority,
        important=important,
        task_type=task_type,
        call_person=call_person,
        repeat_mode=repeat_mode,
        reminder_mode=reminder_mode,
        custom_minutes=custom_minutes,
        explicit_date=explicit_date,
        item_kind=item_kind,
        kind_uncertain=kind_uncertain,
        reminder_category=reminder_category,
        warn_10m_before=warn_10m_before,
        preview_reminder_time=preview_reminder_time,
        questions=questions,
        warnings=warnings,
    )


def format_reminder_preview(res: QuickAddParseResult) -> str:
    """Human-readable reminder summary for Quick Add preview."""
    if res.item_kind == "reminder":
        t_part = res.preview_reminder_time or (format_time_12h(res.start_time) if res.start_time else "Time needed")
        return f"Reminder ({res.reminder_category}) -> {t_part}"
    if res.reminder_mode == REMINDER_NONE:
        return "At scheduled time" if res.start_time else "None"
    label = REMINDER_LABELS.get(res.reminder_mode, res.reminder_mode)
    if res.reminder_mode == REMINDER_CUSTOM and res.custom_minutes:
        label = f"{res.custom_minutes} min before"
    if res.preview_reminder_time:
        return f"{label} -> {res.preview_reminder_time}"
    return label
