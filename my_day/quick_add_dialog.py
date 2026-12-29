"""Quick-add dialog: plain-words input with a confirmable preview."""
from __future__ import annotations

from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QLabel,
                               QMessageBox, QPlainTextEdit, QPushButton,
                               QVBoxLayout)

from .db import Database
from .quick_add import parse


class QuickAddDialog(QDialog):
    def __init__(self, db: Database, parent=None):
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("Quick add")
        self.setMinimumWidth(560)

        lay = QVBoxLayout(self)

        lay.addWidget(QLabel("Task in your own words:"))
        self.edit = QPlainTextEdit()
        self.edit.setPlaceholderText(
            'e.g. "Call someone tomorrow 11 AM remind 10 min before"')
        self.edit.setMaximumHeight(100)
        lay.addWidget(self.edit)

        btn_lay = QHBoxLayout()
        self.parse_btn = QPushButton("Parse")
        self.parse_btn.setObjectName("AccentButton")
        self.parse_btn.clicked.connect(self._parse)
        btn_lay.addWidget(self.parse_btn)
        btn_lay.addStretch()
        lay.addLayout(btn_lay)

        self.preview = QLabel("")
        self.preview.setWordWrap(True)
        self.preview.setObjectName("Preview")
        lay.addWidget(self.preview)

        self.result = None

        act = QHBoxLayout()
        self.edit_btn = QPushButton("Edit fields")
        self.edit_btn.setEnabled(False)
        self.edit_btn.clicked.connect(self._edit_fields)
        self.save_btn = QPushButton("Save")
        self.save_btn.setObjectName("AccentButton")
        self.save_btn.setEnabled(False)
        self.save_btn.clicked.connect(self.accept)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        act.addWidget(self.edit_btn)
        act.addWidget(self.save_btn)
        act.addStretch()
        act.addWidget(cancel)
        lay.addLayout(act)

        self.edit.textChanged.connect(self._text_changed)

    def _text_changed(self):
        self.preview.setText("")
        self.edit_btn.setEnabled(False)
        self.save_btn.setEnabled(False)
        self.result = None

    def _parse(self):
        from .quick_add import parse
        result = parse(self.edit.toPlainText())
        self.result = result
        if not result.ok:
            self.preview.setText(f"<b>Couldn't understand:</b> {result.problems[0]}")
            self.preview.setStyleSheet("color: #ef4444;")
            self.edit_btn.setEnabled(False)
            self.save_btn.setEnabled(False)
            return
        self.preview.setText(f"<b>{result.preview}</b>")
        self.preview.setStyleSheet("")
        self.edit_btn.setEnabled(True)
        self.save_btn.setEnabled(True)

    def _edit_fields(self):
        from .task_dialog import TaskDialog
        dlg = TaskDialog(self.db, self._task_fields(), self)
        if dlg.exec():
            self.result = "saved"
            self.accept()

    def _task_fields(self):
        r = self.result
        return {
            "title": r.title,
            "notes": "",
            "due_date": r.due_date.isoformat() if r.due_date else None,
            "start_time": r.start_time or None,
            "priority": "high" if r.important else "normal",
            "important": 1 if r.important else 0,
            "task_type": r.task_type,
            "call_person": r.call_person,
            "call_phone": r.call_phone,
            "repeat_mode": r.repeat_mode,
            "reminder_mode": r.reminder_mode,
            "custom_minutes": r.custom_minutes,
        }

    def get_fields(self):
        return self._task_fields() if self.result == "saved" else None
