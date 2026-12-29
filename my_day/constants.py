"""Paths, timezone and constants for My Day.

All data stays local under ~/.local/share/my-day and ~/.config/my-day.
No network, no cloud, no telemetry.
"""
from __future__ import annotations

import os
from zoneinfo import ZoneInfo

APP_NAME = "My Day"
APP_NAME_LOWER = "my-day"

HOME = os.path.expanduser("~")
DATA_DIR = os.environ.get("XDG_DATA_HOME", os.path.join(HOME, ".local", "share"))
CONFIG_DIR = os.environ.get("XDG_CONFIG_HOME", os.path.join(HOME, ".config"))

APP_DATA_DIR = os.path.join(DATA_DIR, APP_NAME_LOWER)
APP_CONFIG_DIR = os.path.join(CONFIG_DIR, APP_NAME_LOWER)

DB_PATH = os.path.join(APP_DATA_DIR, APP_NAME_LOWER + ".db")
SETTINGS_PATH = os.path.join(APP_CONFIG_DIR, "settings.json")

# Everything is local Asia/Kolkata time - never UTC, so no day-shift bugs.
TZ = ZoneInfo("Asia/Kolkata")

# Default clock time used when a task has a date but no start time.
DEFAULT_REMINDER_TIME = "09:00"

PRIORITIES = ["low", "normal", "high"]
TASK_TYPES = ["Task", "Call", "Meeting", "Daily routine"]
REPEAT_MODES = ["once", "daily", "weekdays", "weekly"]
REMINDER_MODES = [
    ("none", "None"),
    ("at_start", "At start time"),
    ("10min", "10 minutes before"),
    ("1hour", "1 hour before"),
    ("1day", "1 day before"),
    ("custom", "Custom minutes before"),
]

SNOOZE_MINUTES = {"10min": 10, "1hour": 60}

MORNING_BRIEF_DEFAULT = "08:00"
EVENING_BRIEF_DEFAULT = "20:30"

# Accent: clean blue/violet.
ACCENT = "#6366f1"      # indigo
ACCENT_HOVER = "#4f46e5"
VIOLET = "#8b5cf6"

# How far ahead reminder schedule rows are pre-generated for repeating tasks.
SCHEDULE_DAYS_AHEAD = 180
# How far back the reminder checker (re)generates today/tomorrow rows.
SCHEDULE_LOOKBACK_DAYS = 7
