"""CLI entrypoint for My Day (GUI and lightweight headless --check-reminders)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .constants import get_db_path, get_settings_path
from .db import Database
from .reminders import run_reminder_check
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
