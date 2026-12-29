"""Reusable widgets for My Day."""
from __future__ import annotations

from datetime import date, datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QMenu, QPushButton,
                               QVBoxLayout, QWidget)

from .constants import ACCENT, ACCENT_HOVER, VIOLET


class TaskRow(QWidget):
    """One task row: big checkbox, title, meta badges, edit/delete."""
    toggled = Signal(int, object, str)      # task_id, occurrence_date, new status
    edit_requested = Signal(dict)           # task dict
    delete_requested = Signal(int)          # task_id

    def __init__(self, task: dict, instance_status: str,
                 occurrence_date: date, parent=None):
        super().__init__(parent)
        self.task = task
        self.occurrence_date = occurrence_date
        self.setObjectName("TaskRow")

        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(10)

        self.checkbox = QPushButton("")
        self.checkbox.setCheckable(True)
        self.checkbox.setFixedSize(34, 34)
        self.checkbox.setObjectName("TaskCheckbox")
        self.checkbox.setChecked(instance_status == "done")
        self.checkbox.clicked.connect(self._on_toggled)
        lay.addWidget(self.checkbox)

        info = QVBoxLayout()
        info.setSpacing(2)
        self.title_label = QLabel(task["title"])
        self.title_label.setObjectName("TaskTitle")
        f = self.title_label.font()
        f.setPointSize(13)
        self.title_label.setFont(f)
        info.addWidget(self.title_label)

        meta_parts = []
        if task["start_time"]:
            meta_parts.append(task["start_time"])
        if task["task_type"] != "Task":
            meta_parts.append(task["task_type"])
        if task["important"]:
            meta_parts.append("!")
        self.meta_label = QLabel("   ".join(meta_parts))
        self.meta_label.setObjectName("TaskMeta")
        mf = self.meta_label.font()
        mf.setPointSize(10)
        self.meta_label.setFont(mf)
        info.addWidget(self.meta_label)
        lay.addLayout(info, stretch=1)

        self.edit_btn = QPushButton("Edit")
        self.edit_btn.setObjectName("PlainButton")
        self.edit_btn.setFixedSize(52, 28)
        self.edit_btn.clicked.connect(lambda: self.edit_requested.emit(self.task))
        lay.addWidget(self.edit_btn)

        self.del_btn = QPushButton("Delete")
        self.del_btn.setObjectName("PlainButton")
        self.del_btn.setFixedSize(56, 28)
        self.del_btn.clicked.connect(lambda: self.delete_requested.emit(task["id"]))
        lay.addWidget(self.del_btn)

        self._refresh_style(instance_status)

    def _on_toggled(self):
        new_status = "done" if self.checkbox.isChecked() else "pending"
        completed_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S") \
            if new_status == "done" else None
        self.toggled.emit(self.task["id"], self.occurrence_date, new_status)
        self._refresh_style(new_status, completed_at)

    def _refresh_style(self, status: str = None,
                       completed_at: str = None):
        done = (status or ("done" if self.checkbox.isChecked() else "pending")) == "done"
        self.checkbox.setChecked(done)
        f = self.title_label.font()
        f.setStrikeOut(done)
        self.title_label.setFont(f)
        if done:
            self.title_label.setStyleSheet("color: #9ca3af;")
            self.meta_label.setStyleSheet("color: #9ca3af;")
        else:
            self.title_label.setStyleSheet("")
            self.meta_label.setStyleSheet("")
        # priority dot
        prio = self.task.get("priority", "normal")
        colors = {"high": "#ef4444", "normal": "#6366f1", "low": "#6b7280"}
        self.checkbox.setStyleSheet(
            f"QPushButton#TaskCheckbox {{ border: 2px solid {colors[prio]}; "
            f"border-radius: 17px; background: white; }} "
            f"QPushButton#TaskCheckbox:checked {{ background: {colors[prio]}; }}"
        )


class ReminderCard(QWidget):
    """Screen-reminder card: title, time, Snooze / Done."""
    snooze_requested = Signal(int, object, int)   # task_id, date, minutes
    done_requested = Signal(int, object)           # task_id, date

    def __init__(self, task: dict, occurrence_date: date, parent=None):
        super().__init__(parent)
        self.task = task
        self.occurrence_date = occurrence_date
        self.setObjectName("ReminderCard")

        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(10)

        info = QVBoxLayout()
        info.setSpacing(2)
        title = QLabel(f"<b>{task['title']}</b>")
        title.setObjectName("ReminderTitle")
        info.addWidget(title)
        when = task["start_time"] or task["due_date"]
        kind = f"Call {task['call_person']}" if task["task_type"] == "Call" and task["call_person"] else task["task_type"]
        sub = QLabel(f"{when}  ·  {kind}")
        sub.setObjectName("ReminderSub")
        info.addWidget(sub)
        lay.addLayout(info, stretch=1)

        self.snooze_btn = QPushButton("Snooze")
        self.snooze_btn.setObjectName("PlainButton")
        snooze_menu = QMenu(self)
        for mins, label in ((10, "10 minutes"), (60, "1 hour"),
                            (None, "Tomorrow")):
            act = snooze_menu.addAction(label)
            act.setData(mins)
        snooze_menu.triggered.connect(
            lambda act: self.snooze_requested.emit(
                task["id"], occurrence_date,
                act.data() if act.data() is not None else -1))
        self.snooze_btn.setMenu(snooze_menu)
        lay.addWidget(self.snooze_btn)

        self.done_btn = QPushButton("Done")
        self.done_btn.setObjectName("AccentButton")
        self.done_btn.clicked.connect(
            lambda: self.done_requested.emit(task["id"], occurrence_date))
        lay.addWidget(self.done_btn)


class PlainButton(QPushButton):
    def __init__(self, text, parent=None):
        super().__init__(text, parent)
        self.setObjectName("PlainButton")


class AccentButton(QPushButton):
    def __init__(self, text, parent=None):
        super().__init__(text, parent)
        self.setObjectName("AccentButton")


def section_label(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("SectionLabel")
    f = lab.font()
    f.setPointSize(11)
    f.setBold(True)
    lab.setFont(f)
    return lab
