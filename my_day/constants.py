"""Constants, paths, theme palettes, and domain enums for My Day."""

from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "My Day"
TIMEZONE_NAME = "Asia/Kolkata"

PRIORITY_LOW = "low"
PRIORITY_NORMAL = "normal"
PRIORITY_HIGH = "high"
PRIORITIES = (PRIORITY_LOW, PRIORITY_NORMAL, PRIORITY_HIGH)
PRIORITY_LABELS = {
    PRIORITY_LOW: "Low",
    PRIORITY_NORMAL: "Normal",
    PRIORITY_HIGH: "High",
}
PRIORITY_RANK = {
    PRIORITY_HIGH: 3,
    PRIORITY_NORMAL: 2,
    PRIORITY_LOW: 1,
}

TYPE_TASK = "Task"
TYPE_CALL = "Call"
TYPE_MEETING = "Meeting"
TYPE_ROUTINE = "Daily routine"
TASK_TYPES = (TYPE_TASK, TYPE_CALL, TYPE_MEETING, TYPE_ROUTINE)

REPEAT_ONCE = "once"
REPEAT_DAILY = "daily"
REPEAT_WEEKDAYS = "weekdays"
REPEAT_WEEKLY = "weekly"
REPEAT_MODES = (REPEAT_ONCE, REPEAT_DAILY, REPEAT_WEEKDAYS, REPEAT_WEEKLY)
REPEATING_MODES = (REPEAT_DAILY, REPEAT_WEEKDAYS, REPEAT_WEEKLY)
REPEAT_LABELS = {
    REPEAT_ONCE: "Once",
    REPEAT_DAILY: "Daily",
    REPEAT_WEEKDAYS: "Weekdays (Mon-Fri)",
    REPEAT_WEEKLY: "Weekly",
}

REMINDER_BEHAVIOR_ONE_TIME = "one_time"
REMINDER_BEHAVIOR_ASK_NEXT = "ask_next"
REMINDER_BEHAVIORS = (REMINDER_BEHAVIOR_ONE_TIME, REMINDER_BEHAVIOR_ASK_NEXT)
REMINDER_BEHAVIOR_LABELS = {
    REMINDER_BEHAVIOR_ONE_TIME: "One time",
    REMINDER_BEHAVIOR_ASK_NEXT: "Ask next reminder",
}

REMINDER_CATEGORY_WORK = "Work"
REMINDER_CATEGORY_CALL = "Call"
REMINDER_CATEGORY_MEETING = "Meeting"
REMINDER_CATEGORY_PAYMENT = "Payment"
REMINDER_CATEGORY_PERSONAL = "Personal"
REMINDER_CATEGORY_OTHER = "Other"
REMINDER_CATEGORIES = (
    REMINDER_CATEGORY_WORK,
    REMINDER_CATEGORY_CALL,
    REMINDER_CATEGORY_MEETING,
    REMINDER_CATEGORY_PAYMENT,
    REMINDER_CATEGORY_PERSONAL,
    REMINDER_CATEGORY_OTHER,
)

REMINDER_ITEM_KIND_REMINDER = "reminder"
REMINDER_ITEM_KIND_TASK_NOTIFY = "task_notify"

REMINDER_STAGE_MAIN = "main"
REMINDER_STAGE_WARN_10M = "warn_10m"

REMINDER_STATUS_WAITING = "waiting"
REMINDER_STATUS_DUE = "due"
REMINDER_STATUS_WAITING_CHOICE = "waiting_choice"
REMINDER_STATUS_DONE = "done"
REMINDER_STATUS_REMOVED = "removed"
REMINDER_STATUS_CANCELLED = "cancelled"
REMINDER_STATUS_FIRED = "fired"

REMINDER_NONE = "none"
REMINDER_AT_START = "at_start"
REMINDER_10M = "10m_before"
REMINDER_1H = "1h_before"
REMINDER_1D = "1d_before"
REMINDER_CUSTOM = "custom"
REMINDER_MODES = (
    REMINDER_NONE,
    REMINDER_AT_START,
    REMINDER_10M,
    REMINDER_1H,
    REMINDER_1D,
    REMINDER_CUSTOM,
)
REMINDER_LABELS = {
    REMINDER_NONE: "None",
    REMINDER_AT_START: "At start time",
    REMINDER_10M: "10 min before",
    REMINDER_1H: "1 hour before",
    REMINDER_1D: "1 day before",
    REMINDER_CUSTOM: "Custom",
}

TEMPLATE_CATEGORIES = ("Workday", "Holiday", "Custom")

IMPORTANT_REPEAT_MINUTES = 10


def get_db_path(override: str | Path | None = None) -> Path:
    """Return SQLite database path (~/.local/share/my-day/my-day.db by default)."""
    if override is not None:
        return Path(override).expanduser()
    env_db = os.environ.get("MY_DAY_DB")
    if env_db:
        return Path(env_db).expanduser()
    data_home = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(data_home).expanduser() / "my-day" / "my-day.db"


def get_config_dir(override: str | Path | None = None) -> Path:
    """Return config directory (~/.config/my-day by default)."""
    if override is not None:
        return Path(override).expanduser()
    env_cfg = os.environ.get("MY_DAY_CONFIG_DIR")
    if env_cfg:
        return Path(env_cfg).expanduser()
    cfg_home = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(cfg_home).expanduser() / "my-day"


def get_settings_path(config_dir: str | Path | None = None) -> Path:
    """Return path to settings.json inside config directory."""
    return get_config_dir(config_dir) / "settings.json"


LIGHT_THEME = {
    "bg": "#F5F7FC",
    "surface": "#FFFFFF",
    "surface_alt": "#EEF2FA",
    "card_border": "#DCE3F0",
    "text": "#171C2B",
    "text_muted": "#5A657D",
    "accent": "#4F5BD5",
    "accent_hover": "#3F4BC4",
    "accent_soft": "#E8EBFF",
    "accent_text": "#FFFFFF",
    "violet": "#7C3AED",
    "violet_soft": "#F1E8FF",
    "reminder": "#0F766E",
    "reminder_hover": "#0D655E",
    "reminder_soft": "#CCFBF1",
    "reminder_border": "#14B8A6",
    "success": "#15803D",
    "success_soft": "#DCFCE7",
    "warning": "#B45309",
    "warning_soft": "#FEF3C7",
    "danger": "#B91C1C",
    "danger_soft": "#FEE2E2",
    "selected_bg": "#4F5BD5",
    "selected_text": "#FFFFFF",
    "today_border": "#4F5BD5",
}

DARK_THEME = {
    "bg": "#111520",
    "surface": "#192030",
    "surface_alt": "#222B40",
    "card_border": "#2E3A54",
    "text": "#EDF2FF",
    "text_muted": "#9AA7C2",
    "accent": "#6B78FF",
    "accent_hover": "#7E8AFF",
    "accent_soft": "#242C4E",
    "accent_text": "#FFFFFF",
    "violet": "#A78BFA",
    "violet_soft": "#2D234B",
    "reminder": "#2DD4BF",
    "reminder_hover": "#5EEAD4",
    "reminder_soft": "#133A37",
    "reminder_border": "#2DD4BF",
    "success": "#4ADE80",
    "success_soft": "#163325",
    "warning": "#FBBF24",
    "warning_soft": "#3B2B14",
    "danger": "#F87171",
    "danger_soft": "#3B1A1E",
    "selected_bg": "#6B78FF",
    "selected_text": "#FFFFFF",
    "today_border": "#818CF8",
}
