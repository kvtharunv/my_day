"""Main PySide6 Qt Widgets application window for My Day."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
    QMainWindow,
)

from .constants import APP_NAME, REPEAT_ONCE
from .db import Database
from .dialogs import (
    ApplyTemplateDialog,
    QuickAddPreviewDialog,
    SettingsDialog,
    TaskEditorDialog,
)
from .pages import CalendarPage, CompletedPage, DailyTasksPage, TodayPage
from .quick_add import parse_quick_add
from .reminders import dismiss_reminder, snooze_reminder
from .settings import SettingsStore
from .timeutil import format_date_header, now_local, today_local
from .widgets import build_app_stylesheet, resolve_theme_name


class MyDayMainWindow(QMainWindow):
    """Top-level window with header, stacked views, and 4 approved bottom tabs."""

    def __init__(
        self,
        db: Database,
        settings_store: SettingsStore,
        *,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.db = db
        self.settings_store = settings_store
        self.setWindowTitle(APP_NAME)
        self.resize(1120, 740)

        central = QWidget(self)
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # HEADER: "My Day", today's date, notification state pill, Settings, "+ Add task"
        header = QFrame(central)
        header.setObjectName("HeaderBar")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(16, 10, 16, 10)
        hl.setSpacing(12)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        app_lbl = QLabel(APP_NAME, header)
        app_lbl.setObjectName("HeaderTitle")
        self.date_lbl = QLabel(format_date_header(today_local()), header)
        self.date_lbl.setObjectName("MutedLabel")
        title_col.addWidget(app_lbl)
        title_col.addWidget(self.date_lbl)
        hl.addLayout(title_col)
        hl.addStretch(1)

        self.notif_badge_btn = QPushButton("", header)
        self.notif_badge_btn.clicked.connect(self.open_settings)
        hl.addWidget(self.notif_badge_btn)

        settings_btn = QPushButton("Settings", header)
        settings_btn.clicked.connect(self.open_settings)
        hl.addWidget(settings_btn)

        add_btn = QPushButton("+ Add task", header)
        add_btn.setObjectName("PrimaryBtn")
        add_btn.clicked.connect(lambda: self.open_add_task(today_local().isoformat()))
        hl.addWidget(add_btn)

        root.addWidget(header)

        # STACKED PAGES
        self.stack = QStackedWidget(central)
        self.today_page = TodayPage(db, settings_store, parent=self.stack)
        self.calendar_page = CalendarPage(db, parent=self.stack)
        self.daily_page = DailyTasksPage(db, parent=self.stack)
        self.completed_page = CompletedPage(db, settings_store, parent=self.stack)

        self.stack.addWidget(self.today_page)
        self.stack.addWidget(self.calendar_page)
        self.stack.addWidget(self.daily_page)
        self.stack.addWidget(self.completed_page)
        root.addWidget(self.stack, 1)

        # BOTTOM TABS: Today | Calendar | Daily tasks | Completed
        bottom = QFrame(central)
        bottom.setObjectName("BottomTabBar")
        bl = QHBoxLayout(bottom)
        bl.setContentsMargins(16, 8, 16, 8)
        bl.setSpacing(8)
        bl.addStretch(1)

        self.tab_group = QButtonGroup(self)
        self.tab_buttons: list[QPushButton] = []
        for idx, label in enumerate(("Today", "Calendar", "Daily tasks", "Completed")):
            btn = QPushButton(label, bottom)
            btn.setObjectName("TabBtn")
            btn.setCheckable(True)
            btn.setMinimumWidth(120)
            btn.clicked.connect(lambda _=False, i=idx: self.switch_tab(i))
            self.tab_group.addButton(btn, idx)
            self.tab_buttons.append(btn)
            bl.addWidget(btn)
        self.tab_buttons[0].setChecked(True)
        bl.addStretch(1)
        root.addWidget(bottom)

        # Connect page signals
        self.today_page.quickAddRequested.connect(self.handle_quick_add)
        self.today_page.addTaskOnDate.connect(self.open_add_task)
        self.today_page.editTask.connect(self.open_edit_task)
        self.today_page.deleteTask.connect(self.handle_delete_task)
        self.today_page.skipTask.connect(self.handle_skip_task)
        self.today_page.toggleTaskDone.connect(self.handle_toggle_done)
        self.today_page.snoozeReminder.connect(self.handle_snooze)
        self.today_page.dismissReminder.connect(self.handle_dismiss)
        self.today_page.movePendingTo.connect(self.handle_move_pending)
        self.today_page.moveUnfinishedTomorrow.connect(self.handle_move_unfinished_tomorrow)
        self.today_page.applyTemplateOnDate.connect(self.open_apply_template)
        self.today_page.loadSampleDay.connect(self.handle_load_sample_day)

        self.calendar_page.addTaskOnDate.connect(self.open_add_task)
        self.calendar_page.editTask.connect(self.open_edit_task)
        self.calendar_page.deleteTask.connect(self.handle_delete_task)
        self.calendar_page.skipTask.connect(self.handle_skip_task)
        self.calendar_page.toggleTaskDone.connect(self.handle_toggle_done)
        self.calendar_page.snoozeReminder.connect(self.handle_snooze)
        self.calendar_page.applyTemplateOnDate.connect(self.open_apply_template)

        self.daily_page.addDailyTask.connect(
            lambda: self.open_add_task(today_local().isoformat(), preset_repeat="daily")
        )
        self.daily_page.editTask.connect(self.open_edit_task)
        self.daily_page.deleteSeriesOrDay.connect(self.handle_delete_task)
        self.daily_page.skipToday.connect(self.handle_skip_task)
        self.daily_page.dataChanged.connect(self.refresh_all)

        self.completed_page.undoComplete.connect(lambda tid, d: self.handle_toggle_done(tid, d, False))

        # Periodic sync with external --check-reminders updates
        self._last_db_mtime = self._current_db_mtime()
        self.sync_timer = QTimer(self)
        self.sync_timer.setInterval(15_000)
        self.sync_timer.timeout.connect(self._periodic_sync)
        self.sync_timer.start()

        self.apply_theme_and_refresh()

    def _current_db_mtime(self) -> float:
        try:
            return self.db.db_path.stat().st_mtime
        except OSError:
            return 0.0

    def _periodic_sync(self) -> None:
        self.date_lbl.setText(format_date_header(today_local()))
        mtime = self._current_db_mtime()
        if mtime != self._last_db_mtime:
            self._last_db_mtime = mtime
        self.refresh_all()

    def switch_tab(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        self.tab_buttons[index].setChecked(True)
        self.refresh_all()

    def apply_theme_and_refresh(self) -> None:
        settings = self.settings_store.load()
        theme_name = resolve_theme_name(str(settings.get("theme", "system")))
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(build_app_stylesheet(theme_name))
        self.current_theme = theme_name

        notif_on = bool(settings.get("notifications_on", True))
        self.notif_badge_btn.setText(f"🔔 Notifications: {'ON' if notif_on else 'OFF'}")
        self.refresh_all()

    def refresh_all(self) -> None:
        theme = getattr(self, "current_theme", "light")
        settings = self.settings_store.load()
        notif_on = bool(settings.get("notifications_on", True))
        self.notif_badge_btn.setText(f"🔔 Notifications: {'ON' if notif_on else 'OFF'}")
        self.date_lbl.setText(format_date_header(today_local()))

        self.today_page.refresh(theme)
        self.calendar_page.refresh(theme)
        self.daily_page.refresh(theme)
        self.completed_page.refresh(theme)

    # ---------------------------------------------------------------- Actions
    def open_add_task(self, target_date: str, *, preset_repeat: str | None = None) -> None:
        init = {"repeat_mode": preset_repeat} if preset_repeat else None
        dlg = TaskEditorDialog(initial_data=init, default_date=target_date, parent=self)
        if dlg.exec() == TaskEditorDialog.DialogCode.Accepted:
            self.db.create_task(**dlg.values(), now=now_local())
            self.refresh_all()

    def open_edit_task(self, task_id: int) -> None:
        task = self.db.get_task(task_id)
        if task is None:
            return
        dlg = TaskEditorDialog(task=task, parent=self)
        if dlg.exec() == TaskEditorDialog.DialogCode.Accepted:
            self.db.update_task(task_id, **dlg.values(), now=now_local())
            self.refresh_all()

    def handle_quick_add(self, raw_text: str) -> None:
        parsed = parse_quick_add(raw_text, now=now_local())
        dlg = QuickAddPreviewDialog(parsed, parent=self)
        if dlg.exec() == QuickAddPreviewDialog.DialogCode.Accepted and dlg.edited_values:
            self.db.create_task(**dlg.edited_values, now=now_local())
            self.today_page.quick_add.clear_text()
            self.refresh_all()

    def handle_toggle_done(self, task_id: int, occ_date: str, done: bool) -> None:
        self.db.set_occurrence_done(task_id, occ_date, done=done, now=now_local())
        self.refresh_all()

    def handle_skip_task(self, task_id: int, occ_date: str) -> None:
        task = self.db.get_task(task_id)
        if task is None:
            return
        box = QMessageBox(self)
        box.setWindowTitle("Skip Repeating Task")
        box.setText(f"Skip '{task.title}'?")
        only_day = box.addButton("Only this day", QMessageBox.ButtonRole.AcceptRole)
        whole_series = box.addButton("Delete whole series", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        clicked = box.clickedButton()
        if clicked == only_day:
            self.db.skip_occurrence(task_id, occ_date)
            self.refresh_all()
        elif clicked == whole_series:
            self._confirm_delete_whole_task(task_id, task.title)

    def handle_delete_task(self, task_id: int, occ_date: str) -> None:
        task = self.db.get_task(task_id)
        if task is None:
            return
        if task.repeat_mode == REPEAT_ONCE:
            ans = QMessageBox.question(
                self,
                "Delete Task",
                f"Delete '{task.title}'? This cannot be undone.",
            )
            if ans == QMessageBox.StandardButton.Yes:
                self.db.delete_task(task_id)
                self.refresh_all()
            return

        # Repeating task: offer Only this day vs Whole series
        box = QMessageBox(self)
        box.setWindowTitle("Delete Repeating Task")
        box.setText(f"'{task.title}' is a repeating task. Delete only {occ_date} or the whole series?")
        only_day = box.addButton("Only this day", QMessageBox.ButtonRole.AcceptRole)
        whole_series = box.addButton("Whole series", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        clicked = box.clickedButton()
        if clicked == only_day:
            self.db.skip_occurrence(task_id, occ_date)
            self.refresh_all()
        elif clicked == whole_series:
            self._confirm_delete_whole_task(task_id, task.title)

    def _confirm_delete_whole_task(self, task_id: int, title: str) -> None:
        ans = QMessageBox.question(
            self,
            "Confirm Delete Series",
            f"Delete the entire repeating series '{title}'?",
        )
        if ans == QMessageBox.StandardButton.Yes:
            self.db.delete_task(task_id)
            self.refresh_all()

    def handle_snooze(self, task_id: int, occ_date: str, choice: str) -> None:
        target_dt = snooze_reminder(self.db, task_id, occ_date, choice, now=now_local())
        self.refresh_all()
        QMessageBox.information(
            self,
            "Reminder Snoozed",
            f"Reminder snoozed until {target_dt.strftime('%Y-%m-%d %I:%M %p')}.",
        )

    def handle_dismiss(self, task_id: int, occ_date: str) -> None:
        dismiss_reminder(self.db, task_id, occ_date)
        self.refresh_all()

    def handle_move_pending(self, task_id: int, target_date: str) -> None:
        self.db.move_task_to_date(task_id, target_date, now=now_local())
        self.refresh_all()

    def handle_move_unfinished_tomorrow(self) -> None:
        moved, repeating_open = self.db.move_unfinished_to_tomorrow(now=now_local())
        self.refresh_all()
        msg = f"Moved {len(moved)} unfinished one-time task(s) to tomorrow."
        if repeating_open:
            msg += f" ({repeating_open} repeating task(s) already recur automatically.)"
        QMessageBox.information(self, "Moved to Tomorrow", msg)

    def open_apply_template(self, target_date: str) -> None:
        dlg = ApplyTemplateDialog(self.db, default_date=target_date, parent=self)
        if not dlg.templates:
            dlg.exec()
            return
        if dlg.exec() == ApplyTemplateDialog.DialogCode.Accepted:
            tid, chosen_date, weekdays_mode = dlg.selected_options()
            res = self.db.apply_template(tid, target_date=chosen_date, weekdays_mode=weekdays_mode)
            self.refresh_all()
            msg = f"Applied '{res.template_name}' ({chosen_date}): added {len(res.created_titles)} task(s)."
            if res.skipped_titles:
                msg += (
                    f"\n\nSkipped {len(res.skipped_titles)} duplicate(s):\n• "
                    + "\n• ".join(res.skipped_titles)
                )
            QMessageBox.information(self, "Template Applied", msg)

    def handle_load_sample_day(self) -> None:
        added = self.db.load_sample_day(now=now_local())
        self.refresh_all()
        QMessageBox.information(
            self,
            "Sample Day",
            f"Added {added} sample task(s)." if added else "Sample tasks already loaded.",
        )

    def open_settings(self) -> None:
        dlg = SettingsDialog(
            self.db,
            self.settings_store,
            theme_name=getattr(self, "current_theme", "light"),
            parent=self,
        )
        dlg.settingsChanged.connect(self.apply_theme_and_refresh)
        dlg.dataChanged.connect(self.refresh_all)
        dlg.exec()


def launch_gui(db_path: Path | None = None, config_dir: Path | None = None) -> int:
    """Launch the PySide6 Qt Widgets GUI application."""
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName("my-day")

    db = Database(db_path)
    settings_store = SettingsStore(config_dir / "settings.json" if config_dir else None)

    window = MyDayMainWindow(db, settings_store)
    window.show()
    return app.exec()
