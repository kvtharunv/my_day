"""Month calendar page with per-date open-task marks."""
from __future__ import annotations

import calendar
from datetime import date, timedelta

from datetime import datetime

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QVBoxLayout, QWidget)

from .constants import ACCENT
from .db import Database, local_now, parse_date
from .task_dialog import TaskDialog
from .widgets import AccentButton, PlainButton, section_label, TaskRow


class CalendarPage(QWidget):
    def __init__(self, db: Database, parent=None):
        super().__init__(parent)
        self.db = db
        self.today = local_now().date()
        self.view = self.today.replace(day=1)
        self.selected: date | None = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(10)

        head = QHBoxLayout()
        self.month_label = QLabel()
        mf = self.month_label.font(); mf.setPointSize(16); mf.setBold(True)
        self.month_label.setFont(mf)
        head.addWidget(self.month_label)
        head.addStretch()
        self.prev_btn = QPushButton("◀ Prev month")
        self.next_btn = QPushButton("Next month ▶")
        self.today_btn = QPushButton("Today")
        for b in (self.prev_btn, self.next_btn, self.today_btn):
            b.setFixedSize(110, 30)
        self.prev_btn.clicked.connect(self._prev_month)
        self.next_btn.clicked.connect(self._next_month)
        self.today_btn.clicked.connect(self._go_today)
        head.addWidget(self.prev_btn); head.addWidget(self.next_btn); head.addWidget(self.today_btn)
        lay.addLayout(head)

        self.grid = QGridLayout()
        self.grid.setSpacing(4)
        lay.addLayout(self.grid, stretch=1)

        self.day_label = QLabel()
        df = self.day_label.font(); df.setPointSize(13); df.setBold(True)
        self.day_label.setFont(df)
        lay.addWidget(self.day_label)

        self.day_container = QVBoxLayout()
        self.day_container.setSpacing(4)
        lay.addLayout(self.day_container)

        add_lay = QHBoxLayout()
        self.add_day_btn = QPushButton("Add task on this date")
        self.add_day_btn.setObjectName("AccentButton")
        self.add_day_btn.setEnabled(False)
        self.add_day_btn.clicked.connect(self._add_on_selected)
        add_lay.addWidget(self.add_day_btn)
        add_lay.addStretch()
        lay.addLayout(add_lay)

        lay.addStretch()
        self._build_grid()

    # ---------------------------------------------------------------- grid
    def _add_on_selected(self):
        if not self.selected:
            return
        dlg = TaskDialog(self.db, None, self)
        if dlg.exec():
            tasks = self.db.all_tasks()
            if tasks:
                task = tasks[-1]
                self.db.update_task(task["id"], {"due_date": self.selected.isoformat()})
            self._select_date(self.selected)
    def _build_grid(self):
        while self.grid.count():
            item = self.grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        self.month_label.setText(self.view.strftime("%B %Y"))
        cal = calendar.Calendar(firstweekday=calendar.MONDAY)
        week_days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        for c, wd in enumerate(week_days):
            lab = QLabel(wd)
            lab.setAlignment(Qt.AlignCenter)
            lab.setStyleSheet("font-weight: bold; color: #6b7280;")
            self.grid.addWidget(lab, 0, c)

        weeks = cal.monthdatescalendar(self.view.year, self.view.month)
        for r, week in enumerate(weeks, start=1):
            for c, d in enumerate(week):
                cell = QWidget()
                cell.setFixedSize(120, 78)
                cl = QVBoxLayout(cell)
                cl.setContentsMargins(4, 2, 4, 2)
                cl.setSpacing(2)
                num = QLabel(str(d.day))
                num.setAlignment(Qt.AlignCenter | Qt.AlignTop)
                nf = num.font(); nf.setPointSize(11); num.setFont(nf)
                cl.addWidget(num)
                mark = QLabel("")
                mark.setAlignment(Qt.AlignCenter)
                mark.setFixedHeight(14)
                cl.addWidget(mark)
                cl.addStretch()
                cell.setProperty("date", d.isoformat())
                cell.mousePressEvent = lambda _, ev, dd=d: self._select_date(dd)
                self.grid.addWidget(cell, r, c)
                self._decorate_cell(cell, num, mark, d)

    def _decorate_cell(self, cell: QWidget, num: QLabel, mark: QLabel, d: date):
        # Today highlight
        if d == self.today:
            cell.setStyleSheet("background: #e0e7ff; border-radius: 6px;")
            num.setStyleSheet("font-weight: bold; color: #6366f1;")
        elif d == self.selected:
            cell.setStyleSheet("background: #c7d2fe; border-radius: 6px;")
        else:
            cell.setStyleSheet("")

        # Open task count / full completion mark
        open_count = self.db.open_task_count(d)
        fully = self.db.date_fully_completed(d)
        if fully:
            mark.setText("✓ done")
            mark.setStyleSheet("color: #16a34a; font-weight: bold;")
        elif open_count > 0:
            mark.setText(f"· {open_count}" if open_count > 1 else "•")
            mark.setStyleSheet("color: #6366f1;")
        else:
            mark.setText("")

        # Dim days outside the month
        if d.month != self.view.month:
            num.setStyleSheet((num.styleSheet() or "") + " color: #9ca3af;")
            cell.setStyleSheet((cell.styleSheet() or "") + " background: #f9fafb;")

    def _select_date(self, d: date):
        self.selected = d
        self._build_grid()
        self.day_label.setText(d.strftime("%A %d %B %Y"))
        self._clear_layout(self.day_container)
        tasks = self.db.tasks_for_date(d)
        if not tasks:
            empty = QLabel("No work on this date.")
            empty.setStyleSheet("color: #6b7280;")
            self.day_container.addWidget(empty)
        else:
            for t in tasks:
                row = TaskRow(t, t["instance_status"], d)
                row.toggled.connect(self._on_toggle)
                row.edit_requested.connect(self._edit)
                row.delete_requested.connect(self._delete_task)
                self.day_container.addWidget(row)
        self.add_day_btn.setEnabled(True)

    def _prev_month(self):
        first = self.view.replace(day=1)
        self.view = (first - timedelta(days=1)).replace(day=1)
        self._build_grid()

    def _next_month(self):
        if self.view.month == 12:
            self.view = self.view.replace(year=self.view.year + 1, month=1)
        else:
            self.view = self.view.replace(month=self.view.month + 1)
        self._build_grid()

    def _go_today(self):
        self.view = self.today.replace(day=1)
        self.selected = self.today
        self._build_grid()
        self._select_date(self.today)

    def _add_on_selected(self):
        if not self.selected:
            return
        dlg = TaskDialog(self.db, None, self)
        if dlg.exec():
            # ensure the new task lands on the selected date (TaskDialog sets
            # its own date default; nudge it to the selected date)
            task = self.db.all_tasks()[-1] if self.db.all_tasks() else None
            if task:
                self.db.update_task(task["id"], {"due_date": self.selected.isoformat()})
            self._select_date(self.selected)

    def _on_toggle(self, task_id: int, d: date, new_status: str):
        completed_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S") \
            if new_status == "done" else None
        self.db.set_instance(task_id, d, new_status, completed_at)
        self._select_date(self.selected)

    def _edit(self, task: dict):
        dlg = TaskDialog(self.db, task, self)
        if dlg.exec():
            self._select_date(self.selected)

    def _delete_task(self, task_id: int):
        from PySide6.QtWidgets import QMessageBox
        task = self.db.get_task(task_id)
        if not task:
            return
        if QMessageBox.question(
                self, "Delete task",
                f'Delete "{task["title"]}"? This cannot be undone.',
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self.db.delete_task(task_id)
        self._select_date(self.selected)

    @staticmethod
    def _clear_layout(layout):
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
            else:
                sub = item.layout()
                if sub:
                    CalendarPage._clear_layout(sub)


from datetime import datetime  # noqa: E402
