"""Completed history page: by date, searchable."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from PySide6.QtWidgets import (QHBoxLayout, QLabel, QLineEdit, QVBoxLayout,
                               QWidget)

from .db import Database, local_now, today_str
from .widgets import TaskRow, section_label


class CompletedPage(QWidget):
    def __init__(self, db: Database, parent=None):
        super().__init__(parent)
        self.db = db
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(10)

        head = QHBoxLayout()
        head.addWidget(QLabel("Completed history"))
        head.addStretch()
        lay.addLayout(head)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search completed tasks...")
        self.search.textChanged.connect(self.refresh)
        lay.addWidget(self.search)

        lay.addWidget(section_label("Completed by date"))
        self.container = QVBoxLayout()
        self.container.setSpacing(6)
        lay.addLayout(self.container)
        lay.addStretch()

        self.refresh()

    def refresh(self):
        self._clear_layout(self.container)
        query = self.search.text().strip().lower()
        # Group completed instances by occurrence date, newest first.
        by_date = {}
        rows = self.db.conn.execute(
            """SELECT ti.*, t.title, t.notes, t.start_time, t.priority,
                      t.important, t.task_type, t.call_person
               FROM task_instances ti JOIN tasks t ON t.id = ti.task_id
               WHERE ti.status = 'done'
               ORDER BY ti.completed_at DESC""").fetchall()
        for row in rows:
            item = dict(row)
            if query and query not in (item["title"] or "").lower() \
                    and query not in (item["notes"] or "").lower():
                continue
            by_date.setdefault(item["occurrence_date"], []).append(item)

        if not by_date:
            self.container.addWidget(QLabel("No completed tasks yet."))
            return
        for d_iso in sorted(by_date.keys(), reverse=True):
            lay = QVBoxLayout()
            lay.setSpacing(2)
            d = date.fromisoformat(d_iso)
            lab = QLabel(d.strftime("%A %d %B %Y") +
                         f"  ({len(by_date[d_iso])})")
            f = lab.font(); f.setBold(True); f.setPointSize(11)
            lab.setFont(f)
            lay.addWidget(lab)
            for item in by_date[d_iso]:
                task = {k: item[k] for k in
                        ("title", "notes", "start_time", "priority", "important",
                         "task_type", "call_person")}
                row = TaskRow(task, "done", d)
                row.checkbox.setEnabled(False)
                row.edit_btn.setEnabled(False)
                row.del_btn.setEnabled(False)
                lay.addWidget(row)
            self.container.addLayout(lay)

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
                    CompletedPage._clear_layout(sub)
