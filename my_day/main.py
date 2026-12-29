"""CLI entrypoint for My Day (GUI, headless --check-reminders, and --popup-watch)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .constants import APP_NAME, get_db_path, get_settings_path
from .db import Database
from .notify import run_popup_watch
from .reminders import mark_reminder_done, run_reminder_check, schedule_next_reminder
from .settings import SettingsStore


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="my-day",
        description="My Day — local-only to-do and screen-reminder app",
    )
    parser.add_argument(
        "--check-reminders",
        action="store_true",
        help="Run headless reminder & brief check once and send Fedora notify-send popups",
    )
    parser.add_argument(
        "--popup-watch",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    parser.add_argument("--reminder-id", type=int, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--step-seq", type=int, default=0, help=argparse.SUPPRESS)
    parser.add_argument("--title", type=str, default=APP_NAME, help=argparse.SUPPRESS)
    parser.add_argument("--body", type=str, default="", help=argparse.SUPPRESS)
    parser.add_argument("--urgency", type=str, default="normal", help=argparse.SUPPRESS)
    parser.add_argument("--app-name", type=str, default=APP_NAME, help=argparse.SUPPRESS)
    parser.add_argument("--icon", type=str, default="appointment-soon", help=argparse.SUPPRESS)
    parser.add_argument("--action", action="append", default=[], help=argparse.SUPPRESS)
    parser.add_argument("--status-file", type=Path, default=None, help=argparse.SUPPRESS)
    parser.add_argument(
        "--db",
        type=Path,
        default=None,
        help="Optional override path for SQLite database",
    )
    parser.add_argument(
        "--config-dir",
        type=Path,
        default=None,
        help="Optional override directory for settings.json",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"my-day {__version__}",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    db_path = get_db_path(args.db)
    settings_path = (
        args.config_dir / "settings.json"
        if args.config_dir is not None
        else get_settings_path()
    )

    if args.popup_watch:
        # Headless non-blocking popup action watcher: strictly avoids importing PySide6
        chosen = run_popup_watch(
            title=args.title,
            body=args.body,
            urgency=args.urgency,
            app_name=args.app_name,
            icon=args.icon,
            actions=args.action,
            status_file=args.status_file,
        )
        if args.reminder_id is not None and chosen in ("done", "snooze_10m"):
            db = Database(db_path)
            if chosen == "done":
                mark_reminder_done(
                    db,
                    args.reminder_id,
                    expected_step_seq=args.step_seq,
                    source="popup",
                )
            elif chosen == "snooze_10m":
                schedule_next_reminder(
                    db,
                    args.reminder_id,
                    "10m",
                    expected_step_seq=args.step_seq,
                    source="popup",
                )
        return 0

    if args.check_reminders:
        # Headless path: strictly avoids importing PySide6 to keep memory tiny
        db = Database(db_path)
        settings_store = SettingsStore(settings_path)
        summary = run_reminder_check(db, settings_store)
        print(
            f"my-day check-reminders: sent={summary.sent} skipped={summary.skipped} "
            f"failed={summary.failed} briefs_sent={summary.briefs_sent}"
        )
        return 0

    from .app import launch_gui

    return launch_gui(db_path=db_path, config_dir=args.config_dir)


if __name__ == "__main__":
    sys.exit(main())
