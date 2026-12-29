"""Daily tasks page: master list of all tasks."""
from __future__ import annotations

from datetime import date, datetime

from PySide6.QtWidgets import (QHBoxLayout, QLabel, QMessageBox, QPushButton,
                               QVBoxLayout, QWidget)

from .db import Database, local_now, today_str
from .task_dialog import TaskDialog
from .widgets import AccentButton, PlainButton, section_label, TaskRow


class DailyTasksPage(QWidget):
    def __init__(self, db: Database, parent=None):
        super().__init__(parent)
        self.db = db
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(10)

        head = QHBoxLayout()
        head.addWidget(QLabel("Daily tasks"))
        head.addStretch()
        self.add_btn = QPushButton("+ Add task")
        self.add_btn.setObjectName("AccentButton")
        head.addWidget(self.add_btn)
        lay.addLayout(head)

        self.filter_label = QLabel("All tasks")
        lay.addWidget(self.filter_label)

        self.container = QVBoxLayout()
        self.container.setSpacing(4)
        lay.addLayout(self.container)
        lay.addStretch()

        self.refresh()

    def refresh(self):
        self._clear_layout(self.container)
        today = local_now().date()
        for task in self.db.all_tasks():
            st = self.db.instance_status(task["id"],
                                         date.fromisoformat(task["due_date"]))
            row = TaskRow(task, st or "pending",
                          date.fromisoformat(task["due_date"]))
            row.toggled.connect(self._on_toggle)
            row.edit_requested.connect(self._edit)
            row.delete_requested.connect(self._delete_task)
            self.container.addWidget(row)

    def _on_toggle(self, task_id: int, d: date, new_status: str):
        completed_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S") \
            if new_status == "done" else None
        self.db.set_instance(task_id, d, new_status, completed_at)
        self.refresh()

    def _edit(self, task: dict):
        dlg = TaskDialog(self.db, task, self)
        if dlg.exec():
            self.refresh()

    def _delete_task(self, task_id: int):
        task = self.db.get_task(task_id)
        if not task:
            return
        from PySide6.QtWidgets import QMessageBox
        if QMessageBox.question(
                self, "Delete task",
                f'Delete "{task["title"]}"? This cannot be undone.',
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self.db.delete_task(task_id)
        self.refresh()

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
                    DailyTasksPage._clear_layout(sub)
