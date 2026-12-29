"""Add / edit task dialog."""
from __future__ import annotations

from datetime import date, datetime

from PySide6.QtCore import QDate, QTime, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDateEdit, QDialog,
                               QDialogButtonBox, QHBoxLayout, QLabel,
                               QLineEdit, QMessageBox, QPushButton, QSpinBox,
                               QTextEdit, QTimeEdit, QVBoxLayout, QWidget)

from .constants import PRIORITIES, REMINDER_MODES, TASK_TYPES
from .db import Database, parse_time


class TaskDialog(QDialog):
    def __init__(self, db: Database, task: dict = None, parent=None):
        super().__init__(parent)
        self.db = db
        self.task = task
        self.setWindowTitle("Edit task" if task else "Add task")
        self.setMinimumWidth(520)

        lay = QVBoxLayout(self)

        self.title = QLineEdit(task["title"] if task else "")
        self.title.setPlaceholderText("What needs to be done?")
        lay.addWidget(QLabel("Title"))
        lay.addWidget(self.title)

        self.notes = QTextEdit(task["notes"] if task else "")
        self.notes.setPlaceholderText("Notes (optional)")
        self.notes.setMaximumHeight(80)
        lay.addWidget(QLabel("Notes"))
        lay.addWidget(self.notes)

        # Date
        date_lay = QHBoxLayout()
        self.due_date = QDateEdit()
        self.due_date.setCalendarPopup(True)
        d = date.fromisoformat(task["due_date"]) if task else date.today()
        self.due_date.setDate(QDate(d.year, d.month, d.day))
        date_lay.addWidget(QLabel("Date"))
        date_lay.addWidget(self.due_date)
        lay.addLayout(date_lay)

        # Start time
        time_lay = QHBoxLayout()
        self.no_time = QCheckBox("No specific time")
        self.no_time.setChecked(not task or not task["start_time"])
        self.start_time = QTimeEdit()
        self.start_time.setDisplayFormat("hh:mm AP")
        if task and task["start_time"]:
            pt = parse_time(task["start_time"])
            self.start_time.setTime(QTime(pt.hour, pt.minute) if pt else QTime(9, 0))
        self.start_time.setEnabled(not self.no_time.isChecked())
        self.no_time.toggled.connect(self.start_time.setDisabled)
        time_lay.addWidget(self.no_time)
        time_lay.addWidget(QLabel("Start time"))
        time_lay.addWidget(self.start_time)
        lay.addLayout(time_lay)

        # Priority / Important / Type
        p_lay = QHBoxLayout()
        self.priority = QComboBox()
        self.priority.addItems(PRIORITIES)
        if task:
            self.priority.setCurrentText(task["priority"])
        self.important = QCheckBox("Important")
        self.important.setChecked(bool(task and task["important"]))
        self.task_type = QComboBox()
        self.task_type.addItems(TASK_TYPES)
        if task:
            self.task_type.setCurrentText(task["task_type"])
        p_lay.addWidget(QLabel("Priority"))
        p_lay.addWidget(self.priority)
        p_lay.addWidget(self.important)
        p_lay.addWidget(QLabel("Type"))
        p_lay.addWidget(self.task_type)
        lay.addLayout(p_lay)

        # Call fields
        self.call_w = QWidget()
        c_lay = QHBoxLayout(self.call_w)
        c_lay.setContentsMargins(0, 0, 0, 0)
        self.call_person = QLineEdit(task["call_person"] if task else "")
        self.call_person.setPlaceholderText("Person's name")
        self.call_phone = QLineEdit(task["call_phone"] if task else "")
        self.call_phone.setPlaceholderText("Phone (optional)")
        self.copy_btn = QPushButton("Copy number")
        self.copy_btn.setFixedSize(90, 26)
        self.copy_btn.clicked.connect(self._copy_number)
        self.tel_lab = QLabel()
        self.tel_lab.setTextInteractionFlags(Qt.TextBrowserInteraction)
        self.tel_lab.setOpenExternalLinks(True)
        c_lay.addWidget(QLabel("Call:"))
        c_lay.addWidget(self.call_person)
        c_lay.addWidget(self.call_phone)
        c_lay.addWidget(self.copy_btn)
        c_lay.addWidget(self.tel_lab)
        lay.addWidget(self.call_w)
        self.task_type.currentTextChanged.connect(self._type_changed)
        self._type_changed(self.task_type.currentText())

        # Repeat
        r_lay = QHBoxLayout()
        self.repeat_mode = QComboBox()
        self.repeat_mode.addItems(["Once", "Daily", "Weekdays (Mon-Fri)", "Weekly"])
        if task:
            self.repeat_mode.setCurrentText({
                "once": "Once", "daily": "Daily",
                "weekdays": "Weekdays (Mon-Fri)", "weekly": "Weekly",
            }.get(task["repeat_mode"], "Once"))
        self.repeat_mode.currentTextChanged.connect(self._repeat_changed)
        r_lay.addWidget(QLabel("Repeat"))
        r_lay.addWidget(self.repeat_mode)
        lay.addLayout(r_lay)

        # Reminder
        rem_lay = QHBoxLayout()
        self.reminder_mode = QComboBox()
        for key, label in REMINDER_MODES:
            self.reminder_mode.addItem(label, key)
        if task:
            self.reminder_mode.setCurrentText({
                "none": "None", "at_start": "At start time",
                "10min": "10 minutes before", "1hour": "1 hour before",
                "1day": "1 day before", "custom": "Custom minutes before",
            }.get(task["reminder_mode"], "None"))
        self.custom_minutes = QSpinBox()
        self.custom_minutes.setRange(1, 10080)
        self.custom_minutes.setValue(task["custom_minutes"] if task else 10)
        self.custom_minutes.setSuffix(" min before")
        self.custom_minutes.setEnabled(task and task["reminder_mode"] == "custom")
        self.reminder_mode.currentIndexChanged.connect(self._reminder_changed)
        rem_lay.addWidget(QLabel("Remind me"))
        rem_lay.addWidget(self.reminder_mode)
        rem_lay.addWidget(self.custom_minutes)
        lay.addLayout(rem_lay)

        # Buttons
        btns = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        btns.button(QDialogButtonBox.Save).setText("Save")
        btns.button(QDialogButtonBox.Save).setObjectName("AccentButton")
        btns.accepted.connect(self._save)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

        self._apply_styles()

    def _type_changed(self, text: str):
        is_call = text == "Call"
        self.call_w.setVisible(is_call)
        if is_call and self.call_phone.text():
            self.tel_lab.setText(
                f'<a href="tel:{self.call_phone.text()}">📞 {self.call_phone.text()}</a>')
        else:
            self.tel_lab.setText("")

    def _repeat_changed(self, text: str):
        # Weekly on weekdays makes no sense; keep simple.
        pass

    def _reminder_changed(self):
        is_custom = self.reminder_mode.currentData() == "custom"
        self.custom_minutes.setEnabled(is_custom)

    def _copy_number(self):
        num = self.call_phone.text().strip()
        if num:
            QGuiApplication.clipboard().setText(num)  # type: ignore[name-defined]

    def _apply_styles(self):
        pass

    def _save(self):
        if not self.title.text().strip():
            QMessageBox.warning(self, "My Day", "Please enter a title.")
            return
        fields = {
            "title": self.title.text().strip(),
            "notes": self.notes.toPlainText().strip(),
            "due_date": self.due_date.date().toPython().isoformat(),
            "start_time": "" if self.no_time.isChecked() else self.start_time.time().toString("HH:mm"),
            "priority": self.priority.currentText(),
            "important": 1 if self.important.isChecked() else 0,
            "task_type": self.task_type.currentText(),
            "call_person": self.call_person.text().strip(),
            "call_phone": self.call_phone.text().strip(),
            "repeat_mode": {"Once": "once", "Daily": "daily",
                            "Weekdays (Mon-Fri)": "weekdays",
                            "Weekly": "weekly"}[self.repeat_mode.currentText()],
            "reminder_mode": self.reminder_mode.currentData(),
            "custom_minutes": self.custom_minutes.value(),
        }
        if self.task:
            self.db.update_task(self.task["id"], fields)
        else:
            self.db.add_task(fields)
        self.accept()
