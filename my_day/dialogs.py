"""Dialogs for Task editing, Standalone Reminders, Custom Next-Reminder, Quick-Add preview, Templates, and Settings."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from PySide6.QtCore import QDate, Qt, QTime, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextEdit,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from .constants import (
    DARK_THEME,
    LIGHT_THEME,
    PRIORITIES,
    PRIORITY_LABELS,
    PRIORITY_NORMAL,
    REMINDER_10M,
    REMINDER_1D,
    REMINDER_1H,
    REMINDER_AT_START,
    REMINDER_BEHAVIOR_ASK_NEXT,
    REMINDER_BEHAVIOR_ONE_TIME,
    REMINDER_CUSTOM,
    REMINDER_LABELS,
    REMINDER_MODES,
    REMINDER_NONE,
    REPEAT_DAILY,
    REPEAT_LABELS,
    REPEAT_MODES,
    REPEAT_ONCE,
    REPEATING_MODES,
    TASK_TYPES,
    TEMPLATE_CATEGORIES,
    TYPE_CALL,
    TYPE_TASK,
)
from .db import Database, ReminderRecord, TaskRecord
from .notify import send_desktop_notification
from .quick_add import QuickAddParseResult, format_reminder_preview
from .settings import SettingsStore
from .timeutil import (
    LOCAL_TZ,
    combine_local,
    format_iso_local,
    now_local,
    parse_date,
    parse_iso_local,
    parse_time_hhmm,
    today_local,
)


class ReminderBehaviorGroup(QGroupBox):
    """Two explicit radio choices for reminder behavior (no hidden default)."""

    selectionChanged = Signal()

    def __init__(self, initial_behavior: str | None = None, parent: QWidget | None = None) -> None:
        super().__init__("After this reminder pops up (required choice)", parent)
        layout = QVBoxLayout(self)
        layout.setSpacing(8)

        self.group = QButtonGroup(self)
        self.group.setExclusive(True)

        self.rb_one_time = QRadioButton("A) Remind only one time", self)
        self.rb_one_time.setStyleSheet("font-weight: 700; font-size: 13px;")
        desc_a = QLabel(
            "Pop up once at the set time, then automatically remove from active Reminders and "
            "record in history. Never pops up again (even if Important).",
            self,
        )
        desc_a.setObjectName("MutedLabel")
        desc_a.setWordWrap(True)
        desc_a.setContentsMargins(24, 0, 0, 4)

        self.rb_ask_next = QRadioButton("B) Ask me for the next reminder", self)
        self.rb_ask_next.setStyleSheet("font-weight: 700; font-size: 13px;")
        desc_b = QLabel(
            "Pop up at the set time, then ask 'Next reminder when?' (10 min / 1 hour / "
            "Tomorrow same time / Custom / Done). Stays waiting without repeating until you choose.",
            self,
        )
        desc_b.setObjectName("MutedLabel")
        desc_b.setWordWrap(True)
        desc_b.setContentsMargins(24, 0, 0, 0)

        self.group.addButton(self.rb_one_time)
        self.group.addButton(self.rb_ask_next)
        self.rb_one_time.toggled.connect(self.selectionChanged.emit)
        self.rb_ask_next.toggled.connect(self.selectionChanged.emit)

        layout.addWidget(self.rb_one_time)
        layout.addWidget(desc_a)
        layout.addWidget(self.rb_ask_next)
        layout.addWidget(desc_b)

        if initial_behavior == REMINDER_BEHAVIOR_ONE_TIME:
            self.rb_one_time.setChecked(True)
        elif initial_behavior == REMINDER_BEHAVIOR_ASK_NEXT:
            self.rb_ask_next.setChecked(True)

    def selected_behavior(self) -> str | None:
        if self.rb_one_time.isChecked():
            return REMINDER_BEHAVIOR_ONE_TIME
        if self.rb_ask_next.isChecked():
            return REMINDER_BEHAVIOR_ASK_NEXT
        return None


class ReminderEditorDialog(QDialog):
    """Create or edit a standalone reminder (no task required) with A/B behavior choice."""

    def __init__(
        self,
        *,
        reminder: ReminderRecord | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Edit Reminder" if reminder else "Add Reminder")
        self.setMinimumWidth(480)

        root = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(10)

        self.title_edit = QLineEdit(reminder.title if reminder else "", self)
        self.title_edit.setPlaceholderText("What should My Day remind you about?")
        form.addRow("Title *", self.title_edit)

        self.person_edit = QLineEdit(reminder.call_person if reminder else "", self)
        self.person_edit.setPlaceholderText("Optional person name (for Call reminders)")
        form.addRow("Call person", self.person_edit)

        self.phone_edit = QLineEdit(reminder.call_phone if reminder else "", self)
        self.phone_edit.setPlaceholderText("Optional phone number")
        form.addRow("Call phone", self.phone_edit)

        default_dt = (
            parse_iso_local(reminder.fire_at)
            if reminder is not None
            else (now_local() + timedelta(minutes=10))
        )
        assert default_dt is not None

        self.date_edit = QDateEdit(self)
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setDate(QDate(default_dt.year, default_dt.month, default_dt.day))
        form.addRow("Date *", self.date_edit)

        self.time_edit = QTimeEdit(self)
        self.time_edit.setDisplayFormat("HH:mm (hh:mm AP)")
        self.time_edit.setTime(QTime(default_dt.hour, default_dt.minute))
        form.addRow("Time *", self.time_edit)

        self.important_cb = QCheckBox("★ Important (urgent popup style)", self)
        self.important_cb.setChecked(reminder.important if reminder else False)
        form.addRow("", self.important_cb)

        root.addLayout(form)

        # Explicitly ask A vs B with NO hidden default on brand-new reminders
        init_beh = reminder.behavior if reminder is not None else None
        self.behavior_group = ReminderBehaviorGroup(initial_behavior=init_beh, parent=self)
        root.addWidget(self.behavior_group)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel,
            self,
        )
        buttons.accepted.connect(self._validate_and_accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def _validate_and_accept(self) -> None:
        if not self.title_edit.text().strip():
            QMessageBox.warning(self, "Missing Title", "Please enter a reminder title.")
            return
        if self.behavior_group.selected_behavior() is None:
            QMessageBox.warning(
                self,
                "Choose Reminder Behavior",
                "Please choose Option A (Remind only one time) or Option B (Ask me for the next reminder).",
            )
            return
        self.accept()

    def values(self) -> dict[str, Any]:
        qd = self.date_edit.date()
        qt = self.time_edit.time()
        fire_dt = datetime(qd.year(), qd.month(), qd.day(), qt.hour(), qt.minute(), 0, tzinfo=LOCAL_TZ)
        return {
            "title": self.title_edit.text().strip(),
            "call_person": self.person_edit.text().strip(),
            "call_phone": self.phone_edit.text().strip(),
            "fire_at": fire_dt,
            "important": self.important_cb.isChecked(),
            "behavior": self.behavior_group.selected_behavior() or REMINDER_BEHAVIOR_ONE_TIME,
        }


class CustomDateTimeDialog(QDialog):
    """Pick custom date & time for an Ask-next reminder."""

    def __init__(self, *, title: str, initial_dt: datetime | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Custom Next Reminder")
        self.setMinimumWidth(340)

        dt = initial_dt or (now_local() + timedelta(minutes=30))
        root = QVBoxLayout(self)
        root.addWidget(QLabel(f"Set next reminder for: <b>{title}</b>", self))

        form = QFormLayout()
        self.date_edit = QDateEdit(self)
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setDate(QDate(dt.year, dt.month, dt.day))

        self.time_edit = QTimeEdit(self)
        self.time_edit.setDisplayFormat("HH:mm (hh:mm AP)")
        self.time_edit.setTime(QTime(dt.hour, dt.minute))

        form.addRow("Date", self.date_edit)
        form.addRow("Time", self.time_edit)
        root.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def chosen_datetime(self) -> datetime:
        qd = self.date_edit.date()
        qt = self.time_edit.time()
        return datetime(qd.year(), qd.month(), qd.day(), qt.hour(), qt.minute(), 0, tzinfo=LOCAL_TZ)


class TaskEditorDialog(QDialog):
    """Create or edit a task with optional time, call details, repeat, and A/B reminder."""

    def __init__(
        self,
        *,
        task: TaskRecord | None = None,
        initial_data: dict[str, Any] | None = None,
        default_date: str | None = None,
        daily_only: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.daily_only = daily_only
        self.setWindowTitle(
            ("Edit Daily Task" if daily_only else "Edit Task")
            if task
            else ("Add Daily Task" if daily_only else "Add Task")
        )
        self.setMinimumWidth(480)

        data = initial_data or {}
        root = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(10)

        self.title_edit = QLineEdit(task.title if task else str(data.get("title", "")), self)
        self.title_edit.setPlaceholderText("What needs to be done?")
        form.addRow("Title *", self.title_edit)

        self.notes_edit = QTextEdit(self)
        self.notes_edit.setMaximumHeight(68)
        self.notes_edit.setPlaceholderText("Optional notes...")
        self.notes_edit.setPlainText(task.notes if task else str(data.get("notes", "")))
        form.addRow("Notes", self.notes_edit)

        self.date_edit = QDateEdit(self)
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        init_date = (
            task.due_date
            if task
            else str(data.get("due_date") or default_date or today_local().isoformat())
        )
        d = parse_date(init_date)
        self.date_edit.setDate(QDate(d.year, d.month, d.day))
        form.addRow("Start / due date" if daily_only else "Date", self.date_edit)

        time_row = QHBoxLayout()
        init_time = task.start_time if task else data.get("start_time")
        self.has_time_cb = QCheckBox("Set start time", self)
        self.has_time_cb.setChecked(bool(init_time))
        self.time_edit = QTimeEdit(self)
        self.time_edit.setDisplayFormat("HH:mm (hh:mm AP)")
        if init_time:
            t = parse_time_hhmm(init_time)
            if t:
                self.time_edit.setTime(QTime(t.hour, t.minute))
        else:
            self.time_edit.setTime(QTime(9, 0))
        self.time_edit.setEnabled(self.has_time_cb.isChecked())
        self.has_time_cb.toggled.connect(self.time_edit.setEnabled)
        time_row.addWidget(self.has_time_cb)
        time_row.addWidget(self.time_edit, 1)
        form.addRow("Time", time_row)

        self.type_combo = QComboBox(self)
        for tt in TASK_TYPES:
            self.type_combo.addItem(tt, tt)
        init_type = task.task_type if task else str(data.get("task_type") or TYPE_TASK)
        idx = self.type_combo.findData(init_type)
        if idx >= 0:
            self.type_combo.setCurrentIndex(idx)
        form.addRow("Type", self.type_combo)

        self.call_box = QWidget(self)
        call_form = QFormLayout(self.call_box)
        call_form.setContentsMargins(0, 0, 0, 0)
        self.person_edit = QLineEdit(
            task.call_person if task else str(data.get("call_person", "")),
            self.call_box,
        )
        self.person_edit.setPlaceholderText("Person name")
        self.phone_edit = QLineEdit(
            task.call_phone if task else str(data.get("call_phone", "")),
            self.call_box,
        )
        self.phone_edit.setPlaceholderText("Phone number (optional; never auto-calls)")
        call_form.addRow("Person", self.person_edit)
        call_form.addRow("Phone", self.phone_edit)
        form.addRow("", self.call_box)

        self.type_combo.currentIndexChanged.connect(self._sync_call_visibility)
        self._sync_call_visibility()

        prio_row = QHBoxLayout()
        self.priority_combo = QComboBox(self)
        for p in PRIORITIES:
            self.priority_combo.addItem(PRIORITY_LABELS[p], p)
        init_prio = task.priority if task else str(data.get("priority") or PRIORITY_NORMAL)
        p_idx = self.priority_combo.findData(init_prio)
        if p_idx >= 0:
            self.priority_combo.setCurrentIndex(p_idx)
        self.important_cb = QCheckBox("★ Important", self)
        self.important_cb.setChecked(task.important if task else bool(data.get("important", False)))
        prio_row.addWidget(self.priority_combo)
        prio_row.addWidget(self.important_cb, 1)
        form.addRow("Priority", prio_row)

        self.repeat_combo = QComboBox(self)
        modes = REPEATING_MODES if daily_only else REPEAT_MODES
        for rm in modes:
            self.repeat_combo.addItem(REPEAT_LABELS[rm], rm)
        default_rep = REPEAT_DAILY if daily_only else REPEAT_ONCE
        init_rep = task.repeat_mode if task else str(data.get("repeat_mode") or default_rep)
        r_idx = self.repeat_combo.findData(init_rep)
        if r_idx >= 0:
            self.repeat_combo.setCurrentIndex(r_idx)
        form.addRow("Repeat", self.repeat_combo)

        self.reminder_combo = QComboBox(self)
        for rem in REMINDER_MODES:
            self.reminder_combo.addItem(REMINDER_LABELS[rem], rem)
        init_rem = task.reminder_mode if task else str(data.get("reminder_mode") or REMINDER_NONE)
        rem_idx = self.reminder_combo.findData(init_rem)
        if rem_idx >= 0:
            self.reminder_combo.setCurrentIndex(rem_idx)
        form.addRow("Reminder", self.reminder_combo)

        self.custom_box = QWidget(self)
        custom_layout = QVBoxLayout(self.custom_box)
        custom_layout.setContentsMargins(0, 0, 0, 0)
        custom_row = QHBoxLayout()
        self.custom_kind_combo = QComboBox(self.custom_box)
        self.custom_kind_combo.addItem("Minutes before start time", "minutes")
        self.custom_kind_combo.addItem("Specific date & time", "datetime")

        self.custom_minutes_spin = QSpinBox(self.custom_box)
        self.custom_minutes_spin.setRange(1, 10080)
        self.custom_minutes_spin.setSuffix(" min before")
        init_cmin = task.custom_minutes if task else int(data.get("custom_minutes") or 15)
        self.custom_minutes_spin.setValue(max(1, init_cmin or 15))

        self.custom_dt_row = QWidget(self.custom_box)
        cdt_l = QHBoxLayout(self.custom_dt_row)
        cdt_l.setContentsMargins(0, 0, 0, 0)
        self.custom_date_edit = QDateEdit(self.custom_dt_row)
        self.custom_date_edit.setCalendarPopup(True)
        self.custom_date_edit.setDisplayFormat("yyyy-MM-dd")
        self.custom_time_edit = QTimeEdit(self.custom_dt_row)
        self.custom_time_edit.setDisplayFormat("HH:mm")

        init_cat = task.reminder_custom_at if task else data.get("reminder_custom_at")
        if init_cat:
            parsed_c = parse_iso_local(init_cat)
            if parsed_c is not None:
                self.custom_kind_combo.setCurrentIndex(1)
                self.custom_date_edit.setDate(QDate(parsed_c.year, parsed_c.month, parsed_c.day))
                self.custom_time_edit.setTime(QTime(parsed_c.hour, parsed_c.minute))
        else:
            self.custom_date_edit.setDate(self.date_edit.date())
            self.custom_time_edit.setTime(QTime(9, 0))

        cdt_l.addWidget(self.custom_date_edit)
        cdt_l.addWidget(self.custom_time_edit)

        custom_row.addWidget(self.custom_kind_combo)
        custom_row.addWidget(self.custom_minutes_spin)
        custom_layout.addLayout(custom_row)
        custom_layout.addWidget(self.custom_dt_row)
        form.addRow("Custom rule", self.custom_box)

        root.addLayout(form)

        # Behavior A/B choice shown whenever a reminder is configured
        init_beh = (
            task.reminder_behavior
            if (task and task.reminder_mode != REMINDER_NONE)
            else data.get("reminder_behavior")
        )
        self.behavior_group = ReminderBehaviorGroup(initial_behavior=init_beh, parent=self)
        root.addWidget(self.behavior_group)

        self.reminder_combo.currentIndexChanged.connect(self._sync_custom_visibility)
        self.custom_kind_combo.currentIndexChanged.connect(self._sync_custom_visibility)
        self._sync_custom_visibility()

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel,
            self,
        )
        buttons.accepted.connect(self._validate_and_accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def _sync_call_visibility(self) -> None:
        self.call_box.setVisible(self.type_combo.currentData() == TYPE_CALL)

    def _sync_custom_visibility(self) -> None:
        rem_mode = self.reminder_combo.currentData()
        has_rem = rem_mode != REMINDER_NONE
        is_custom = rem_mode == REMINDER_CUSTOM
        self.custom_box.setVisible(is_custom)
        self.behavior_group.setVisible(has_rem)
        if is_custom:
            use_dt = self.custom_kind_combo.currentData() == "datetime"
            self.custom_minutes_spin.setVisible(not use_dt)
            self.custom_dt_row.setVisible(use_dt)

    def _validate_and_accept(self) -> None:
        if not self.title_edit.text().strip():
            QMessageBox.warning(self, "Missing Title", "Please enter a task title.")
            return
        rem_mode = self.reminder_combo.currentData()
        if rem_mode != REMINDER_NONE and self.behavior_group.selected_behavior() is None:
            QMessageBox.warning(
                self,
                "Choose Reminder Behavior",
                "Please choose Option A (Remind only one time) or Option B (Ask me for the next reminder).",
            )
            return
        if rem_mode in (REMINDER_AT_START, REMINDER_10M, REMINDER_1H, REMINDER_1D) and not self.has_time_cb.isChecked():
            ans = QMessageBox.question(
                self,
                "No Start Time Set",
                "This task has no start time, so the reminder will default to 9:00 AM on the date. Continue?",
            )
            if ans != QMessageBox.StandardButton.Yes:
                return
        self.accept()

    def values(self) -> dict[str, Any]:
        qd = self.date_edit.date()
        due_str = f"{qd.year():04d}-{qd.month():02d}-{qd.day():02d}"
        start_time: str | None = None
        if self.has_time_cb.isChecked():
            qt = self.time_edit.time()
            start_time = f"{qt.hour():02d}:{qt.minute():02d}"

        rem_mode = self.reminder_combo.currentData()
        custom_minutes = 0
        custom_at: str | None = None
        if rem_mode == REMINDER_CUSTOM:
            if self.custom_kind_combo.currentData() == "datetime":
                cd = self.custom_date_edit.date()
                ct = self.custom_time_edit.time()
                dt = datetime(cd.year(), cd.month(), cd.day(), ct.hour(), ct.minute(), 0)
                custom_at = format_iso_local(dt)
            else:
                custom_minutes = int(self.custom_minutes_spin.value())

        beh = self.behavior_group.selected_behavior() or REMINDER_BEHAVIOR_ONE_TIME
        return {
            "title": self.title_edit.text().strip(),
            "notes": self.notes_edit.toPlainText().strip(),
            "due_date": due_str,
            "start_time": start_time,
            "priority": self.priority_combo.currentData(),
            "important": self.important_cb.isChecked(),
            "task_type": self.type_combo.currentData(),
            "call_person": self.person_edit.text().strip() if self.type_combo.currentData() == TYPE_CALL else "",
            "call_phone": self.phone_edit.text().strip() if self.type_combo.currentData() == TYPE_CALL else "",
            "repeat_mode": self.repeat_combo.currentData(),
            "reminder_mode": rem_mode,
            "custom_minutes": custom_minutes,
            "reminder_custom_at": custom_at,
            "reminder_behavior": beh,
        }


class QuickAddPreviewDialog(QDialog):
    """Shows parsed fields from Quick Add and asks before saving; lets user Edit."""

    def __init__(self, parsed: QuickAddParseResult, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.parsed = parsed
        self.edited_values: dict[str, Any] | None = None
        self.setWindowTitle("Quick Add Preview")
        self.setMinimumWidth(480)

        root = QVBoxLayout(self)
        root.setSpacing(10)

        raw_lbl = QLabel(f"Input: “{parsed.raw_text}”", self)
        raw_lbl.setObjectName("MutedLabel")
        raw_lbl.setWordWrap(True)
        root.addWidget(raw_lbl)

        if parsed.needs_clarification:
            box = QFrame(self)
            box.setObjectName("PendingCard")
            bl = QVBoxLayout(box)
            hdr = QLabel("Please clarify before saving (did not guess):", box)
            hdr.setStyleSheet("font-weight: 700;")
            bl.addWidget(hdr)
            for q in parsed.questions:
                ql = QLabel(f"• {q}", box)
                ql.setWordWrap(True)
                bl.addWidget(ql)
            root.addWidget(box)

        if parsed.warnings:
            wbox = QFrame(self)
            wbox.setObjectName("Card")
            wl = QVBoxLayout(wbox)
            for w in parsed.warnings:
                lbl = QLabel(f"ℹ {w}", wbox)
                lbl.setWordWrap(True)
                wl.addWidget(lbl)
            root.addWidget(wbox)

        card = QFrame(self)
        card.setObjectName("Card")
        form = QFormLayout(card)
        form.setContentsMargins(12, 12, 12, 12)
        form.setSpacing(6)
        form.addRow("Title:", QLabel(parsed.title or "(missing)", card))
        form.addRow("Type:", QLabel(parsed.task_type, card))
        if parsed.task_type == TYPE_CALL and parsed.call_person:
            form.addRow("Call person:", QLabel(parsed.call_person, card))
        form.addRow("Date:", QLabel(parsed.due_date, card))
        form.addRow("Time:", QLabel(parsed.start_time or "Anytime", card))
        form.addRow("Repeat:", QLabel(REPEAT_LABELS.get(parsed.repeat_mode, parsed.repeat_mode), card))
        form.addRow("Reminder:", QLabel(format_reminder_preview(parsed), card))
        form.addRow("Important:", QLabel("Yes" if parsed.important else "No", card))
        form.addRow("Priority:", QLabel(PRIORITY_LABELS.get(parsed.priority, parsed.priority), card))
        root.addWidget(card)

        self.behavior_group: ReminderBehaviorGroup | None = None
        if parsed.reminder_mode != REMINDER_NONE:
            self.behavior_group = ReminderBehaviorGroup(initial_behavior=None, parent=self)
            root.addWidget(self.behavior_group)

        btn_row = QHBoxLayout()
        cancel_btn = QPushButton("Cancel", self)
        cancel_btn.clicked.connect(self.reject)

        edit_btn = QPushButton("Edit Details...", self)
        edit_btn.clicked.connect(self._open_editor)

        self.save_btn = QPushButton("Save Task", self)
        self.save_btn.setObjectName("PrimaryBtn")
        self.save_btn.setEnabled(parsed.ok)
        self.save_btn.clicked.connect(self._save_as_parsed)

        btn_row.addWidget(cancel_btn)
        btn_row.addStretch(1)
        btn_row.addWidget(edit_btn)
        btn_row.addWidget(self.save_btn)
        root.addLayout(btn_row)

    def _save_as_parsed(self) -> None:
        beh = REMINDER_BEHAVIOR_ONE_TIME
        if self.behavior_group is not None:
            chosen = self.behavior_group.selected_behavior()
            if chosen is None:
                QMessageBox.warning(
                    self,
                    "Choose Reminder Behavior",
                    "Please choose Option A (Remind only one time) or Option B (Ask me for the next reminder).",
                )
                return
            beh = chosen

        self.edited_values = {
            "title": self.parsed.title,
            "notes": "",
            "due_date": self.parsed.due_date,
            "start_time": self.parsed.start_time,
            "priority": self.parsed.priority,
            "important": self.parsed.important,
            "task_type": self.parsed.task_type,
            "call_person": self.parsed.call_person,
            "call_phone": "",
            "repeat_mode": self.parsed.repeat_mode,
            "reminder_mode": self.parsed.reminder_mode,
            "custom_minutes": self.parsed.custom_minutes,
            "reminder_custom_at": None,
            "reminder_behavior": beh,
        }
        self.accept()

    def _open_editor(self) -> None:
        init = {
            "title": self.parsed.title,
            "due_date": self.parsed.due_date,
            "start_time": self.parsed.start_time,
            "priority": self.parsed.priority,
            "important": self.parsed.important,
            "task_type": self.parsed.task_type,
            "call_person": self.parsed.call_person,
            "repeat_mode": self.parsed.repeat_mode,
            "reminder_mode": self.parsed.reminder_mode,
            "custom_minutes": self.parsed.custom_minutes,
            "reminder_behavior": self.behavior_group.selected_behavior() if self.behavior_group else None,
        }
        dlg = TaskEditorDialog(initial_data=init, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.edited_values = dlg.values()
            self.accept()


class TemplateEditorDialog(QDialog):
    """Create or edit a named Routine Template (Workday / Holiday / Custom)."""

    def __init__(
        self,
        *,
        existing: dict[str, Any] | None = None,
        seed_items: list[dict[str, Any]] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Edit Routine Template" if existing else "New Routine Template")
        self.setMinimumSize(520, 460)
        self.items: list[dict[str, Any]] = list(
            existing["items"] if existing else (seed_items or [])
        )

        root = QVBoxLayout(self)
        form = QFormLayout()
        self.name_edit = QLineEdit(existing["name"] if existing else "", self)
        self.name_edit.setPlaceholderText("e.g. Workday, Holiday, Focus Morning")
        form.addRow("Template name *", self.name_edit)

        self.cat_combo = QComboBox(self)
        for cat in TEMPLATE_CATEGORIES:
            self.cat_combo.addItem(cat, cat)
        if existing:
            idx = self.cat_combo.findData(existing.get("category", "Custom"))
            if idx >= 0:
                self.cat_combo.setCurrentIndex(idx)
        form.addRow("Category", self.cat_combo)
        root.addLayout(form)

        lbl = QLabel("Tasks in this template:", self)
        lbl.setObjectName("SectionTitle")
        root.addWidget(lbl)

        self.list_widget = QListWidget(self)
        root.addWidget(self.list_widget, 1)

        btn_row = QHBoxLayout()
        add_btn = QPushButton("+ Add task to template", self)
        add_btn.clicked.connect(self._add_item)
        edit_btn = QPushButton("Edit selected", self)
        edit_btn.clicked.connect(self._edit_item)
        rem_btn = QPushButton("Remove", self)
        rem_btn.clicked.connect(self._remove_item)
        btn_row.addWidget(add_btn)
        btn_row.addWidget(edit_btn)
        btn_row.addWidget(rem_btn)
        btn_row.addStretch(1)
        root.addLayout(btn_row)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel,
            self,
        )
        buttons.accepted.connect(self._validate_and_accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self._refresh_list()

    def _refresh_list(self) -> None:
        self.list_widget.clear()
        for item in self.items:
            t = item.get("start_time") or "Anytime"
            rep = REPEAT_LABELS.get(item.get("repeat_mode", REPEAT_ONCE), "Once")
            rem = REMINDER_LABELS.get(item.get("reminder_mode", REMINDER_NONE), "None")
            txt = f"{item['title']}  —  {t} · {item.get('task_type', TYPE_TASK)} · {rep} · Reminder: {rem}"
            self.list_widget.addItem(QListWidgetItem(txt))

    def _add_item(self) -> None:
        dlg = TaskEditorDialog(parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            vals = dlg.values()
            vals.pop("due_date", None)
            self.items.append(vals)
            self._refresh_list()

    def _edit_item(self) -> None:
        row = self.list_widget.currentRow()
        if row < 0 or row >= len(self.items):
            return
        dlg = TaskEditorDialog(initial_data=self.items[row], parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            vals = dlg.values()
            vals.pop("due_date", None)
            self.items[row] = vals
            self._refresh_list()

    def _remove_item(self) -> None:
        row = self.list_widget.currentRow()
        if 0 <= row < len(self.items):
            self.items.pop(row)
            self._refresh_list()

    def _validate_and_accept(self) -> None:
        if not self.name_edit.text().strip():
            QMessageBox.warning(self, "Missing Name", "Please enter a template name.")
            return
        if not self.items:
            QMessageBox.warning(self, "Empty Template", "Add at least one task to the template.")
            return
        self.accept()


class ApplyTemplateDialog(QDialog):
    """Apply a saved routine template to a chosen date or weekdays."""

    def __init__(
        self,
        db: Database,
        *,
        default_date: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("Apply Routine Template")
        self.setMinimumWidth(420)
        self.templates = db.list_templates()

        root = QVBoxLayout(self)
        if not self.templates:
            root.addWidget(QLabel("No templates saved yet. Create one in the 'Daily Tasks' tab first.", self))
            close_btn = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
            close_btn.rejected.connect(self.reject)
            root.addWidget(close_btn)
            return

        form = QFormLayout()
        self.tmpl_combo = QComboBox(self)
        for tmpl in self.templates:
            self.tmpl_combo.addItem(f"{tmpl['name']} ({tmpl['category']}, {len(tmpl['items'])} tasks)", tmpl["id"])
        form.addRow("Template", self.tmpl_combo)

        self.date_edit = QDateEdit(self)
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        d = parse_date(default_date or today_local().isoformat())
        self.date_edit.setDate(QDate(d.year, d.month, d.day))
        form.addRow("Start / target date", self.date_edit)

        self.weekdays_cb = QCheckBox("Apply as Weekdays routine (Mon-Fri)", self)
        form.addRow("Schedule mode", self.weekdays_cb)
        root.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def selected_options(self) -> tuple[int, str, bool]:
        qd = self.date_edit.date()
        return (
            int(self.tmpl_combo.currentData()),
            f"{qd.year():04d}-{qd.month():02d}-{qd.day():02d}",
            self.weekdays_cb.isChecked(),
        )


class SettingsDialog(QDialog):
    """Settings, Notification ON/OFF switch, Test Popup, Notification History, Backup, Sample Day."""

    settingsChanged = Signal()
    dataChanged = Signal()

    def __init__(
        self,
        db: Database,
        settings_store: SettingsStore,
        *,
        theme_name: str = "light",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.db = db
        self.settings_store = settings_store
        self.theme_name = theme_name
        self.setWindowTitle("My Day — Settings & Notification History")
        self.setMinimumSize(700, 580)

        root = QVBoxLayout(self)
        tabs = QTabWidget(self)
        root.addWidget(tabs, 1)

        settings_tab = QWidget(tabs)
        sl = QVBoxLayout(settings_tab)
        sl.setSpacing(12)

        notif_card = QFrame(settings_tab)
        notif_card.setObjectName("Card")
        nl = QVBoxLayout(notif_card)
        nl.setContentsMargins(14, 12, 14, 12)
        nl.setSpacing(8)

        nrow = QHBoxLayout()
        title_col = QVBoxLayout()
        ntitle = QLabel("Fedora screen notifications", notif_card)
        ntitle.setObjectName("SectionTitle")
        self.notif_state_lbl = QLabel("", notif_card)
        title_col.addWidget(ntitle)
        title_col.addWidget(self.notif_state_lbl)
        nrow.addLayout(title_col, 1)

        self.notif_switch = QPushButton("", notif_card)
        self.notif_switch.setCheckable(True)
        self.notif_switch.setMinimumWidth(130)
        self.notif_switch.setMinimumHeight(40)
        self.notif_switch.clicked.connect(self._toggle_notifications)
        nrow.addWidget(self.notif_switch)

        test_btn = QPushButton("Test notification", notif_card)
        test_btn.setMinimumHeight(40)
        test_btn.clicked.connect(self._send_test_notification)
        nrow.addWidget(test_btn)

        nl.addLayout(nrow)
        note_lbl = QLabel(
            "Note: A test popup verifies your Fedora notification channel only. "
            "Task and standalone reminders run every minute via systemd --user timer.",
            notif_card,
        )
        note_lbl.setObjectName("MutedLabel")
        note_lbl.setWordWrap(True)
        nl.addWidget(note_lbl)
        sl.addWidget(notif_card)

        prefs_card = QFrame(settings_tab)
        prefs_card.setObjectName("Card")
        pform = QFormLayout(prefs_card)
        pform.setContentsMargins(14, 12, 14, 12)
        pform.setSpacing(10)

        self.mb_cb = QCheckBox("Enable Morning brief", prefs_card)
        self.mb_time = QTimeEdit(prefs_card)
        self.mb_time.setDisplayFormat("HH:mm (hh:mm AP)")
        mb_row = QHBoxLayout()
        mb_row.addWidget(self.mb_cb)
        mb_row.addWidget(self.mb_time)
        pform.addRow("Morning brief", mb_row)

        self.eb_cb = QCheckBox("Enable Evening review", prefs_card)
        self.eb_time = QTimeEdit(prefs_card)
        self.eb_time.setDisplayFormat("HH:mm (hh:mm AP)")
        eb_row = QHBoxLayout()
        eb_row.addWidget(self.eb_cb)
        eb_row.addWidget(self.eb_time)
        pform.addRow("Evening review", eb_row)

        self.theme_combo = QComboBox(prefs_card)
        self.theme_combo.addItem("Follow system (Light / Dark)", "system")
        self.theme_combo.addItem("Light", "light")
        self.theme_combo.addItem("Dark", "dark")
        pform.addRow("Appearance", self.theme_combo)

        save_prefs_btn = QPushButton("Save schedule & appearance", prefs_card)
        save_prefs_btn.setObjectName("PrimaryBtn")
        save_prefs_btn.clicked.connect(self._save_briefs_and_theme)
        pform.addRow("", save_prefs_btn)
        sl.addWidget(prefs_card)

        state_lbl = QLabel("Current settings summary:", settings_tab)
        state_lbl.setObjectName("SectionTitle")
        sl.addWidget(state_lbl)
        self.settings_list = QListWidget(settings_tab)
        self.settings_list.setMaximumHeight(120)
        sl.addWidget(self.settings_list)

        tools_row = QHBoxLayout()
        backup_btn = QPushButton("Backup DB & Export JSON...", settings_tab)
        backup_btn.clicked.connect(self._backup_clicked)
        sample_btn = QPushButton("Load sample day", settings_tab)
        sample_btn.setToolTip("Optional: inserts a few clearly labeled sample tasks for today/tomorrow")
        sample_btn.clicked.connect(self._load_sample_clicked)
        tools_row.addWidget(backup_btn)
        tools_row.addWidget(sample_btn)
        tools_row.addStretch(1)
        sl.addLayout(tools_row)

        restore_note = QLabel(
            f"DB: {self.db.db_path}   |   Config: {self.settings_store.path}   |   Restore is out of scope for v1.",
            settings_tab,
        )
        restore_note.setObjectName("MutedLabel")
        restore_note.setWordWrap(True)
        sl.addWidget(restore_note)

        tabs.addTab(settings_tab, "Settings")

        hist_tab = QWidget(tabs)
        hl = QVBoxLayout(hist_tab)
        top_hist = QHBoxLayout()
        self.hist_notif_pill = QLabel("", hist_tab)
        refresh_hist = QPushButton("Refresh", hist_tab)
        refresh_hist.clicked.connect(self._load_history)
        top_hist.addWidget(self.hist_notif_pill, 1)
        top_hist.addWidget(refresh_hist)
        hl.addLayout(top_hist)

        self.hist_table = QTableWidget(0, 4, hist_tab)
        self.hist_table.setHorizontalHeaderLabels(["Time", "Reminder / Brief", "Event / Status", "Reason / Details"])
        self.hist_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.hist_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.hist_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.hist_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.hist_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        hl.addWidget(self.hist_table, 1)

        tabs.addTab(hist_tab, "Notification History")

        close_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        close_box.rejected.connect(self.accept)
        root.addWidget(close_box)

        self._load_settings_into_ui()
        self._load_history()

    def _load_settings_into_ui(self) -> None:
        s = self.settings_store.load()
        on = bool(s.get("notifications_on", True))
        c = DARK_THEME if self.theme_name == "dark" else LIGHT_THEME

        self.notif_switch.setChecked(on)
        self.notif_switch.setText("ON" if on else "OFF")
        if on:
            self.notif_switch.setStyleSheet(
                f"background:{c['success_soft']}; color:{c['success']}; "
                f"border:2px solid {c['success']}; font-weight:700; font-size:15px; border-radius:10px;"
            )
            self.notif_state_lbl.setText("State: ON — Fedora popups will appear when reminders are due.")
        else:
            self.notif_switch.setStyleSheet(
                f"background:{c['danger_soft']}; color:{c['danger']}; "
                f"border:2px solid {c['danger']}; font-weight:700; font-size:15px; border-radius:10px;"
            )
            self.notif_state_lbl.setText("State: OFF — Due reminders are logged as Skipped until turned ON.")

        mb = s.get("morning_brief", {})
        self.mb_cb.setChecked(bool(mb.get("on", True)))
        mbt = parse_time_hhmm(str(mb.get("time", "08:00"))) or parse_time_hhmm("08:00")
        if mbt:
            self.mb_time.setTime(QTime(mbt.hour, mbt.minute))

        eb = s.get("evening_brief", {})
        self.eb_cb.setChecked(bool(eb.get("on", True)))
        ebt = parse_time_hhmm(str(eb.get("time", "20:30"))) or parse_time_hhmm("20:30")
        if ebt:
            self.eb_time.setTime(QTime(ebt.hour, ebt.minute))

        t_idx = self.theme_combo.findData(s.get("theme", "system"))
        if t_idx >= 0:
            self.theme_combo.setCurrentIndex(t_idx)

        self.settings_list.clear()
        self.settings_list.addItem(f"Fedora screen notifications: {'ON' if on else 'OFF'}")
        self.settings_list.addItem(
            f"Morning brief: {'ON' if mb.get('on', True) else 'OFF'} at {mb.get('time', '08:00')}"
        )
        self.settings_list.addItem(
            f"Evening review: {'ON' if eb.get('on', True) else 'OFF'} at {eb.get('time', '20:30')}"
        )
        self.settings_list.addItem(f"Theme: {s.get('theme', 'system')}")

        self.hist_notif_pill.setText(f"Fedora screen notifications: {'ON' if on else 'OFF'}")

    def _toggle_notifications(self) -> None:
        new_on = self.notif_switch.isChecked()
        self.settings_store.save_partial({"notifications_on": new_on})
        self._load_settings_into_ui()
        self.settingsChanged.emit()

    def _save_briefs_and_theme(self) -> None:
        mqt = self.mb_time.time()
        eqt = self.eb_time.time()
        self.settings_store.save_partial(
            {
                "morning_brief": {
                    "on": self.mb_cb.isChecked(),
                    "time": f"{mqt.hour():02d}:{mqt.minute():02d}",
                },
                "evening_brief": {
                    "on": self.eb_cb.isChecked(),
                    "time": f"{eqt.hour():02d}:{eqt.minute():02d}",
                },
                "theme": self.theme_combo.currentData(),
            }
        )
        self._load_settings_into_ui()
        self.settingsChanged.emit()
        QMessageBox.information(self, "Saved", "Schedule and appearance settings saved.")

    def _send_test_notification(self) -> None:
        res = send_desktop_notification(
            "My Day — Test notification",
            "OS notification channel works. Live reminders run via systemd timer.",
            urgency="normal",
        )
        if res.success:
            self.db.record_history(
                task_id=None,
                occurrence_date=today_local().isoformat(),
                title="Test notification",
                status="Sent",
                reason="Manual test button",
            )
            self._load_history()
            QMessageBox.information(self, "Sent", "Test notification sent via notify-send.")
        else:
            self.db.record_history(
                task_id=None,
                occurrence_date=today_local().isoformat(),
                title="Test notification",
                status="Failed",
                reason=res.error,
            )
            self._load_history()
            QMessageBox.warning(self, "Notification Failed", f"notify-send failed: {res.error}")

    def _load_history(self) -> None:
        rows = self.db.get_reminder_history(200)
        self.hist_table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            dt = parse_iso_local(r.get("fired_at"))
            time_str = dt.strftime("%Y-%m-%d %H:%M:%S") if dt else str(r.get("fired_at", ""))
            self.hist_table.setItem(i, 0, QTableWidgetItem(time_str))
            self.hist_table.setItem(i, 1, QTableWidgetItem(r.get("resolved_title") or "(system)"))
            self.hist_table.setItem(i, 2, QTableWidgetItem(r.get("status", "")))
            self.hist_table.setItem(i, 3, QTableWidgetItem(r.get("reason", "")))

    def _backup_clicked(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Choose folder for My Day backup")
        if not folder:
            return
        db_p, json_p = self.db.backup_to_folder(
            folder,
            settings_snapshot=self.settings_store.load(),
        )
        QMessageBox.information(
            self,
            "Backup Created",
            f"Saved SQLite backup:\n{db_p}\n\nSaved JSON export:\n{json_p}\n\n(Note: Restore is out of scope for v1.)",
        )

    def _load_sample_clicked(self) -> None:
        added = self.db.load_sample_day(now=now_local())
        self.dataChanged.emit()
        QMessageBox.information(
            self,
            "Sample Day Loaded",
            f"Added {added} sample task(s) for today/tomorrow."
            if added > 0
            else "Sample tasks are already present.",
        )
