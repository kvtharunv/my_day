"""My Day application: PySide6 window + headless reminder checker entry."""
from __future__ import annotations

import sys
from datetime import datetime

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QMainWindow,
                               QPushButton, QStackedWidget, QVBoxLayout,
                               QWidget)

from . import reminders
from .constants import APP_NAME, ACCENT
from .calendar_page import CalendarPage
from .completed_page import CompletedPage
from .db import Database
from .daily_tasks_page import DailyTasksPage
from .quick_add_dialog import QuickAddDialog
from .settings_page import SettingsPage
from .today_page import TodayPage

STYLESHEET = f"""
QWidget {{ font-size: 13px; }}
QMainWindow {{ background: #f8fafc; }}
QPushButton#AccentButton {{
    background: {ACCENT}; color: white; border: none; border-radius: 6px;
    padding: 6px 14px; font-weight: 600;
}}
QPushButton#AccentButton:hover {{ background: #4f46e5; }}
QPushButton#PlainButton {{
    background: #ffffff; border: 1px solid #d1d5db; border-radius: 6px;
    padding: 4px 10px;
}}
QPushButton#PlainButton:hover {{ background: #f3f4f6; }}
QPushButton#NotifySwitch {{
    background: #e5e7eb; border: 2px solid #9ca3af; border-radius: 17px;
    font-weight: bold; font-size: 12px;
}}
QPushButton#NotifySwitch:checked {{
    background: {ACCENT}; border-color: {ACCENT}; color: white;
}}
QPushButton#BriefToggle {{
    text-align: left; background: #ffffff; border: 1px solid #d1d5db;
    border-radius: 6px; padding: 6px 10px; font-weight: 600;
}}
QPushButton#BriefToggle:checked {{ background: #e0e7ff; border-color: {ACCENT}; }}
QPushButton#TabButton {{
    background: #f8fafc; border: none; border-bottom: 3px solid transparent;
    padding: 6px 14px; font-weight: 600; color: #4b5563;
}}
QPushButton#TabButton:checked {{
    background: #e0e7ff; border-bottom: 3px solid {ACCENT}; color: #4f46e5;
}}
QPushButton#TabButton:hover {{ background: #f3f4f6; }}
QLabel#SectionLabel {{ color: #374151; }}
QLabel#Preview {{ color: #374151; }}
QProgressBar {{ border: 1px solid #d1d5db; border-radius: 6px; text-align: center; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 5px; }}
QDateEdit, QTimeEdit, QComboBox, QLineEdit, QTextEdit {{
    padding: 4px 6px; border: 1px solid #d1d5db; border-radius: 6px;
    background: white;
}}
"""


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1200, 760)

        self.db = Database()

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---------- Header ----------
        header = QWidget()
        header.setFixedHeight(56)
        header.setStyleSheet("background: #ffffff; border-bottom: 1px solid #e5e7eb;")
        h = QHBoxLayout(header)
        h.setContentsMargins(16, 0, 16, 0)
        title = QLabel(APP_NAME)
        tf = title.font(); tf.setPointSize(18); tf.setBold(True)
        title.setFont(tf)
        h.addWidget(title)
        h.addStretch()
        self.date_label = QLabel()
        dlf = self.date_label.font(); dlf.setPointSize(13); dlf.setBold(True)
        self.date_label.setFont(dlf)
        h.addWidget(self.date_label)
        self.settings_btn = QPushButton("Settings")
        self.settings_btn.setObjectName("PlainButton")
        self.settings_btn.clicked.connect(lambda: self._switch_page(4))
        h.addWidget(self.settings_btn)
        self.add_btn = QPushButton("+ Add task")
        self.add_btn.setObjectName("AccentButton")
        self.add_btn.setFixedSize(110, 34)
        h.addWidget(self.add_btn)
        root.addWidget(header)

        # ---------- Pages ----------
        self.stack = QStackedWidget()
        self.today_page = TodayPage(self.db)
        self.calendar_page = CalendarPage(self.db)
        self.daily_page = DailyTasksPage(self.db)
        self.completed_page = CompletedPage(self.db)
        self.settings_page = SettingsPage(self.db)
        for page in (self.today_page, self.calendar_page, self.daily_page,
                     self.completed_page, self.settings_page):
            self.stack.addWidget(page)
        root.addWidget(self.stack, stretch=1)

        # ---------- Bottom tabs ----------
        tabs = QWidget()
        tabs.setFixedHeight(44)
        tabs.setStyleSheet("background: #ffffff; border-top: 1px solid #e5e7eb;")
        t = QHBoxLayout(tabs)
        t.setContentsMargins(0, 0, 0, 0)
        t.setSpacing(0)
        self.tab_buttons = []
        labels = [("Today", 0), ("Calendar", 1), ("Daily tasks", 2), ("Completed", 3)]
        for label, idx in labels:
            b = QPushButton(label)
            b.setCheckable(True)
            b.setObjectName("TabButton")
            b.clicked.connect(lambda _, i=idx: self._switch_page(i))
            self.tab_buttons.append(b)
            t.addWidget(b)
        t.addStretch()
        root.addWidget(tabs)

        self.add_btn.clicked.connect(self._quick_add)
        self.today_page.add_btn.clicked.connect(self._quick_add)
        self._switch_page(0)

    # ---------------------------------------------------------------- pages
    def _switch_page(self, idx: int):
        self.stack.setCurrentIndex(idx)
        for i, b in enumerate(self.tab_buttons):
            b.setChecked(i == idx)
        page = self.stack.widget(idx)
        if hasattr(page, "refresh"):
            page.refresh()
        self.date_label.setText(datetime.now().strftime("%A %d %B %Y"))

    # ---------------------------------------------------------------- actions
    def _quick_add(self):
        dlg = QuickAddDialog(self.db, self)
        if dlg.exec():
            fields = dlg.get_fields()
            if fields:
                self.db.add_task(fields)
                self.today_page.refresh()
                self.calendar_page._build_grid()

    def showEvent(self, event):
        super().showEvent(event)
        self.today_page.refresh()
        # Run the reminder checker so due popups fire even if the timer
        # hasn't run in a while (e.g. laptop was asleep).
        reminders.run_checker()

    def closeEvent(self, event):
        self.db.close()
        event.accept()


def main():
    if "--check-reminders" in sys.argv:
        sys.exit(reminders.main())
    run_app()


def run_app():
    app = QApplication(sys.argv)
    app.setStyleSheet(STYLESHEET)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
