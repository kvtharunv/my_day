"""Local timezone (Asia/Kolkata) date/time helpers with zero UTC day shift."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .constants import (
    REMINDER_10M,
    REMINDER_1D,
    REMINDER_1H,
    REMINDER_AT_START,
    REMINDER_CUSTOM,
    REMINDER_NONE,
    TIMEZONE_NAME,
)

LOCAL_TZ = ZoneInfo(TIMEZONE_NAME)


def now_local(now: datetime | None = None) -> datetime:
    """Return timezone-aware datetime in Asia/Kolkata."""
    if now is None:
        return datetime.now(LOCAL_TZ)
    if now.tzinfo is None:
        return now.replace(tzinfo=LOCAL_TZ)
    return now.astimezone(LOCAL_TZ)


def today_local(now: datetime | None = None) -> date:
    """Return current local date in Asia/Kolkata."""
    return now_local(now).date()


def date_for_dt(dt: datetime) -> date:
    """Return the local Asia/Kolkata calendar date for any datetime (no UTC shift)."""
    return now_local(dt).date()


def parse_date(value: str | date) -> date:
    """Parse YYYY-MM-DD string or pass through date."""
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    return date.fromisoformat(str(value).strip())


def parse_time_hhmm(value: str | None) -> time | None:
    """Parse HH:MM 24-hour string into a time object."""
    if not value:
        return None
    text = value.strip()
    parts = text.split(":")
    if len(parts) != 2:
        raise ValueError(f"Invalid time format: {value!r}")
    hour = int(parts[0])
    minute = int(parts[1])
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(f"Time out of range: {value!r}")
    return time(hour=hour, minute=minute)


def combine_local(day: str | date, hhmm: str | time) -> datetime:
    """Combine local date and time in Asia/Kolkata."""
    d = parse_date(day)
    t = hhmm if isinstance(hhmm, time) else parse_time_hhmm(hhmm)
    if t is None:
        t = time(0, 0)
    return datetime(d.year, d.month, d.day, t.hour, t.minute, 0, tzinfo=LOCAL_TZ)


def parse_iso_local(value: str | None) -> datetime | None:
    """Parse stored ISO datetime string into timezone-aware Asia/Kolkata datetime."""
    if not value:
        return None
    raw = value.strip()
    # Accept both 'YYYY-MM-DDTHH:MM:SS+05:30' and 'YYYY-MM-DD HH:MM:SS'
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=LOCAL_TZ)
    return dt.astimezone(LOCAL_TZ)


def format_iso_local(dt: datetime) -> str:
    """Format datetime as timezone-aware local ISO-8601 string."""
    return now_local(dt).replace(microsecond=0).isoformat()


def format_time_12h(hhmm: str | None) -> str:
    """Format HH:MM as human-readable 24h + 12h or clean HH:MM (12h)."""
    t = parse_time_hhmm(hhmm)
    if t is None:
        return "Anytime"
    return datetime(2000, 1, 1, t.hour, t.minute).strftime("%I:%M %p").lstrip("0")


def format_time_display(hhmm: str | None) -> str:
    """Format HH:MM showing 24h and 12h clearly, e.g. '11:00 (11:00 AM)' or '18:00 (6:00 PM)'."""
    t = parse_time_hhmm(hhmm)
    if t is None:
        return "Anytime"
    twenty_four = f"{t.hour:02d}:{t.minute:02d}"
    twelve = datetime(2000, 1, 1, t.hour, t.minute).strftime("%I:%M %p").lstrip("0")
    return f"{twenty_four} ({twelve})"


def format_date_header(d: date | str) -> str:
    """Format date like 'Tuesday, 29 Dec 2026'."""
    day = parse_date(d)
    return day.strftime("%A, %d %b %Y")


def compute_reminder_fire_at(
    occurrence_date: str | date,
    start_time: str | None,
    reminder_mode: str,
    custom_minutes: int = 0,
    custom_at: str | None = None,
) -> datetime | None:
    """Compute local reminder trigger datetime for an occurrence, or None if no reminder."""
    if not reminder_mode or reminder_mode == REMINDER_NONE:
        return None

    occ = parse_date(occurrence_date)

    if reminder_mode == REMINDER_CUSTOM and custom_at:
        parsed_custom = parse_iso_local(custom_at)
        if parsed_custom is not None:
            # If this is a repeating occurrence on a later day, keep time-of-day on occ
            # unless custom_at was specifically set for that occurrence date.
            if parsed_custom.date() == occ:
                return parsed_custom
            if not start_time:
                return datetime(
                    occ.year,
                    occ.month,
                    occ.day,
                    parsed_custom.hour,
                    parsed_custom.minute,
                    0,
                    tzinfo=LOCAL_TZ,
                )
            return parsed_custom

    if not start_time:
        # Fallback for untimed tasks when user picks a relative/at-start reminder: 09:00 local
        base_dt = combine_local(occ, time(9, 0))
    else:
        base_dt = combine_local(occ, start_time)

    if reminder_mode == REMINDER_AT_START:
        return base_dt
    if reminder_mode == REMINDER_10M:
        return base_dt - timedelta(minutes=10)
    if reminder_mode == REMINDER_1H:
        return base_dt - timedelta(hours=1)
    if reminder_mode == REMINDER_1D:
        return base_dt - timedelta(days=1)
    if reminder_mode == REMINDER_CUSTOM:
        mins = max(0, int(custom_minutes or 0))
        return base_dt - timedelta(minutes=mins)
    return None
