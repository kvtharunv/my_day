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
    REMINDER_CATEGORIES,
    REMINDER_CATEGORY_CALL,
    REMINDER_CATEGORY_WORK,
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
    """Create or edit a standalone flexible reminder with Category (Work default) and A/B choice."""

    def __init__(
        self,
        *,
        reminder: ReminderRecord | None = None,
        initial_data: dict[str, Any] | None = None,
        default_date: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(
            "Edit Reminder (Flexible)" if reminder else "Add Reminder (Flexible)"
        )
        self.setMinimumWidth(500)

        data = initial_data or {}
        root = QVBoxLayout(self)
        root.setSpacing(10)

        banner = QFrame(self)
        banner.setObjectName("ReminderBanner")
        bl = QVBoxLayout(banner)
        bl.setContentsMargins(12, 10, 12, 10)
        bl.setSpacing(3)
        hdr = QLabel(
            "🔔 Edit Reminder (Flexible)" if reminder else "🔔 Add Reminder (Flexible)",
            banner,
        )
        hdr.setObjectName("SectionTitle")
        exp = QLabel(
            "Flexible — for this day's work. You can move it to next day. Notification at the scheduled time.",
            banner,
        )
        exp.setObjectName("MutedLabel")
        exp.setWordWrap(True)
        bl.addWidget(hdr)
        bl.addWidget(exp)
        root.addWidget(banner)

        self.form = QFormLayout()
        self.form.setSpacing(10)

        init_title = reminder.title if reminder else str(data.get("title", ""))
        self.title_edit = QLineEdit(init_title, self)
        self.title_edit.setPlaceholderText("e.g. Send report, Buy materials, Pay electricity bill")
        self.form.addRow("Title *", self.title_edit)

        self.category_combo = QComboBox(self)
        for cat in REMINDER_CATEGORIES:
            self.category_combo.addItem(cat, cat)
        init_cat = (
            reminder.category
            if reminder is not None
            else str(data.get("category") or REMINDER_CATEGORY_WORK)
        )
        cat_idx = self.category_combo.findData(init_cat)
        if cat_idx >= 0:
            self.category_combo.setCurrentIndex(cat_idx)
        self.form.addRow("Category *", self.category_combo)

        init_person = reminder.call_person if reminder else str(data.get("call_person", ""))
        init_phone = reminder.call_phone if reminder else str(data.get("call_phone", ""))
        self.person_edit = QLineEdit(init_person, self)
        self.person_edit.setPlaceholderText("Person name (optional)")
        self.form.addRow("Person name", self.person_edit)

        self.phone_edit = QLineEdit(init_phone, self)
        self.phone_edit.setPlaceholderText("Phone number (optional; never auto-calls)")
        self.form.addRow("Phone", self.phone_edit)

        self.notes_edit = QTextEdit(self)
        self.notes_edit.setMaximumHeight(64)
        self.notes_edit.setPlaceholderText("Optional notes...")
        self.notes_edit.setPlainText(
            reminder.notes if reminder is not None else str(data.get("notes", ""))
        )
        self.form.addRow("Notes", self.notes_edit)

        now_dt = now_local()
        if reminder is not None:
            parsed_dt = parse_iso_local(reminder.fire_at) or (now_dt + timedelta(minutes=10))
            init_qdate = QDate(parsed_dt.year, parsed_dt.month, parsed_dt.day)
            init_qtime = QTime(parsed_dt.hour, parsed_dt.minute)
        elif data.get("fire_at") is not None:
            raw_fa = data["fire_at"]
            parsed_dt = parse_iso_local(raw_fa) if isinstance(raw_fa, str) else now_local(raw_fa)
            assert parsed_dt is not None
            init_qdate = QDate(parsed_dt.year, parsed_dt.month, parsed_dt.day)
            init_qtime = QTime(parsed_dt.hour, parsed_dt.minute)
        else:
            base_d = parse_date(default_date) if default_date else now_dt.date()
            init_qdate = QDate(base_d.year, base_d.month, base_d.day)
            plus_10 = now_dt + timedelta(minutes=10)
            init_qtime = QTime(plus_10.hour, plus_10.minute)

        self.date_edit = QDateEdit(self)
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setDate(init_qdate)
        self.form.addRow("Date *", self.date_edit)

        self.time_edit = QTimeEdit(self)
        self.time_edit.setDisplayFormat("HH:mm (hh:mm AP)")
        self.time_edit.setTime(init_qtime)
        self.form.addRow("Scheduled time *", self.time_edit)

        self.important_cb = QCheckBox("★ Important (urgent popup style)", self)
        self.important_cb.setChecked(
            reminder.important if reminder is not None else bool(data.get("important", False))
        )
        self.form.addRow("", self.important_cb)

        root.addLayout(self.form)

        self.category_combo.currentIndexChanged.connect(self._sync_call_visibility)
        self._sync_call_visibility()

        # Explicitly ask A vs B with NO hidden default on brand-new reminders
        init_beh = reminder.behavior if reminder is not None else data.get("behavior")
        self.behavior_group = ReminderBehaviorGroup(initial_behavior=init_beh, parent=self)
        root.addWidget(self.behavior_group)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel,
            self,
        )
        buttons.accepted.connect(self._validate_and_accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def _sync_call_visibility(self) -> None:
        is_call = self.category_combo.currentData() == REMINDER_CATEGORY_CALL
        self.form.setRowVisible(self.person_edit, is_call)
        self.form.setRowVisible(self.phone_edit, is_call)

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
        cat = str(self.category_combo.currentData() or REMINDER_CATEGORY_WORK)
        is_call = cat == REMINDER_CATEGORY_CALL
        return {
            "title": self.title_edit.text().strip(),
            "category": cat,
            "notes": self.notes_edit.toPlainText().strip(),
            "call_person": self.person_edit.text().strip() if is_call else "",
            "call_phone": self.phone_edit.text().strip() if is_call else "",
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
    """Create or edit a compulsory task with required scheduled time, priority, repeat, and 10m warning."""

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
        self._editing_task = task
        self._original_due_date = task.due_date if task else None
        self.setWindowTitle(
            ("Edit Daily Task (Compulsory)" if daily_only else "Edit Task (Compulsory)")
            if task
            else ("Add Daily Task (Compulsory)" if daily_only else "Add Task (Compulsory)")
        )
        self.setMinimumWidth(500)

        data = initial_data or {}
        root = QVBoxLayout(self)
        root.setSpacing(10)

        banner = QFrame(self)
        banner.setObjectName("TaskBanner")
        bl = QVBoxLayout(banner)
        bl.setContentsMargins(12, 10, 12, 10)
        bl.setSpacing(3)
        hdr_title = (
            ("🎯 Edit Daily Task (Compulsory)" if daily_only else "🎯 Edit Task (Compulsory)")
            if task
            else ("🎯 Add Daily Task (Compulsory)" if daily_only else "🎯 Add Task (Compulsory)")
        )
        hdr = QLabel(hdr_title, banner)
        hdr.setObjectName("SectionTitle")
        exp = QLabel(
            "Compulsory — must complete on this day. Notification at the scheduled time.",
            banner,
        )
        exp.setObjectName("MutedLabel")
        exp.setWordWrap(True)
        bl.addWidget(hdr)
        bl.addWidget(exp)
        root.addWidget(banner)

        self.form = QFormLayout()
        self.form.setSpacing(10)

        self.title_edit = QLineEdit(task.title if task else str(data.get("title", "")), self)
        self.title_edit.setPlaceholderText("Compulsory work that must be completed on this day")
        self.form.addRow("Title *", self.title_edit)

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
        self.form.addRow("Start date *" if daily_only else "Date *", self.date_edit)

        now_dt = now_local()
        init_time = task.start_time if task else data.get("start_time")
        self.time_edit = QTimeEdit(self)
        self.time_edit.setDisplayFormat("HH:mm (hh:mm AP)")
        if init_time:
            t = parse_time_hhmm(init_time)
            if t:
                self.time_edit.setTime(QTime(t.hour, t.minute))
        elif d == now_dt.date():
            plus_10 = now_dt + timedelta(minutes=10)
            self.time_edit.setTime(QTime(plus_10.hour, plus_10.minute))
        else:
            self.time_edit.setTime(QTime(9, 0))
        self.form.addRow("Scheduled time *", self.time_edit)

        prio_row = QHBoxLayout()
        self.priority_combo = QComboBox(self)
        for p in PRIORITIES:
            self.priority_combo.addItem(PRIORITY_LABELS[p], p)
        init_prio = task.priority if task else str(data.get("priority") or PRIORITY_NORMAL)
        p_idx = self.priority_combo.findData(init_prio)
        if p_idx >= 0:
            self.priority_combo.setCurrentIndex(p_idx)
        self.important_cb = QCheckBox("★ Important (urgent popup)", self)
        self.important_cb.setChecked(task.important if task else bool(data.get("important", False)))
        prio_row.addWidget(self.priority_combo)
        prio_row.addWidget(self.important_cb, 1)
        self.form.addRow("Priority", prio_row)

        self.type_combo = QComboBox(self)
        for tt in TASK_TYPES:
            self.type_combo.addItem(tt, tt)
        init_type = task.task_type if task else str(data.get("task_type") or TYPE_TASK)
        idx = self.type_combo.findData(init_type)
        if idx >= 0:
            self.type_combo.setCurrentIndex(idx)
        self.form.addRow("Type", self.type_combo)

        self.person_edit = QLineEdit(
            task.call_person if task else str(data.get("call_person", "")),
            self,
        )
        self.person_edit.setPlaceholderText("Person name")
        self.form.addRow("Person", self.person_edit)

        self.phone_edit = QLineEdit(
            task.call_phone if task else str(data.get("call_phone", "")),
            self,
        )
        self.phone_edit.setPlaceholderText("Phone number (optional; never auto-calls)")
        self.form.addRow("Phone", self.phone_edit)

        self.type_combo.currentIndexChanged.connect(self._sync_call_visibility)
        self._sync_call_visibility()

        self.notes_edit = QTextEdit(self)
        self.notes_edit.setMaximumHeight(68)
        self.notes_edit.setPlaceholderText("Optional notes...")
        self.notes_edit.setPlainText(task.notes if task else str(data.get("notes", "")))
        self.form.addRow("Notes", self.notes_edit)

        self.repeat_combo = QComboBox(self)
        modes = REPEATING_MODES if daily_only else REPEAT_MODES
        for rm in modes:
            self.repeat_combo.addItem(REPEAT_LABELS[rm], rm)
        default_rep = REPEAT_DAILY if daily_only else REPEAT_ONCE
        init_rep = task.repeat_mode if task else str(data.get("repeat_mode") or default_rep)
        r_idx = self.repeat_combo.findData(init_rep)
        if r_idx >= 0:
            self.repeat_combo.setCurrentIndex(r_idx)
        self.form.addRow("Repeat", self.repeat_combo)

        notif_box = QWidget(self)
        nl = QVBoxLayout(notif_box)
        nl.setContentsMargins(0, 0, 0, 0)
        nl.setSpacing(4)
        main_notif_lbl = QLabel("🔔 Main popup fires automatically at the scheduled time.", notif_box)
        main_notif_lbl.setObjectName("MutedLabel")
        self.warn_10m_cb = QCheckBox("Warn me 10 minutes before", notif_box)
        init_warn = (
            task.warn_10m_before or task.reminder_mode == REMINDER_10M
            if task is not None
            else bool(data.get("warn_10m_before", False) or data.get("reminder_mode") == REMINDER_10M)
        )
        self.warn_10m_cb.setChecked(init_warn)
        nl.addWidget(main_notif_lbl)
        nl.addWidget(self.warn_10m_cb)
        self.form.addRow("Notification", notif_box)

        root.addLayout(self.form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel,
            self,
        )
        buttons.accepted.connect(self._validate_and_accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def _sync_call_visibility(self) -> None:
        is_call = self.type_combo.currentData() == TYPE_CALL
        self.form.setRowVisible(self.person_edit, is_call)
        self.form.setRowVisible(self.phone_edit, is_call)

    def _validate_and_accept(self) -> None:
        if not self.title_edit.text().strip():
            QMessageBox.warning(self, "Missing Title", "Please enter a task title.")
            return
        qd = self.date_edit.date()
        new_due_str = f"{qd.year():04d}-{qd.month():02d}-{qd.day():02d}"
        if (
            self._editing_task is not None
            and self._original_due_date is not None
            and new_due_str != self._original_due_date
        ):
            ans = QMessageBox.warning(
                self,
                "Move Compulsory Task?",
                f"'{self.title_edit.text().strip()}' is a compulsory task meant for {self._original_due_date}.\n\n"
                "Compulsory tasks must normally be completed on their scheduled day. "
                f"Are you sure you want to move its date to {new_due_str}?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return
        self.accept()

    def values(self) -> dict[str, Any]:
        qd = self.date_edit.date()
        due_str = f"{qd.year():04d}-{qd.month():02d}-{qd.day():02d}"
        qt = self.time_edit.time()
        start_time = f"{qt.hour():02d}:{qt.minute():02d}"
        warn_10m = self.warn_10m_cb.isChecked()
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
            "reminder_mode": REMINDER_AT_START,
            "custom_minutes": 0,
            "reminder_custom_at": None,
            "reminder_behavior": REMINDER_BEHAVIOR_ONE_TIME,
            "is_compulsory": True,
            "warn_10m_before": warn_10m,
            "notify_at_time": True,
        }


class QuickAddPreviewDialog(QDialog):
    """Shows parsed fields from Quick Add, lets user switch Task vs Reminder, and confirms before save."""

    def __init__(self, parsed: QuickAddParseResult, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.parsed = parsed
        self.result_kind: str | None = None  # "task" | "reminder"
        self.edited_values: dict[str, Any] | None = None
        self.setWindowTitle("Quick Add Preview")
        self.setMinimumWidth(520)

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
            hdr = QLabel("Please clarify before saving (did not guess silently):", box)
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

        # Explicit Task vs Reminder switcher
        switch_card = QFrame(self)
        switch_card.setObjectName("Card")
        sl = QVBoxLayout(switch_card)
        sl.setContentsMargins(12, 10, 12, 10)
        sl.setSpacing(6)

        kind_row = QHBoxLayout()
        kind_lbl = QLabel("Will create:", switch_card)
        kind_lbl.setStyleSheet("font-weight: 700;")
        kind_row.addWidget(kind_lbl)

        self.kind_group = QButtonGroup(self)
        self.kind_group.setExclusive(True)
        self.rb_task = QRadioButton("🎯 Task · COMPULSORY", switch_card)
        self.rb_task.setStyleSheet("font-weight: 700;")
        self.rb_reminder = QRadioButton("🔔 Reminder · FLEXIBLE", switch_card)
        self.rb_reminder.setStyleSheet("font-weight: 700;")
        self.kind_group.addButton(self.rb_task)
        self.kind_group.addButton(self.rb_reminder)
        kind_row.addWidget(self.rb_task)
        kind_row.addWidget(self.rb_reminder)
        kind_row.addStretch(1)
        sl.addLayout(kind_row)

        self.kind_explain_lbl = QLabel("", switch_card)
        self.kind_explain_lbl.setObjectName("MutedLabel")
        self.kind_explain_lbl.setWordWrap(True)
        sl.addWidget(self.kind_explain_lbl)
        root.addWidget(switch_card)

        # Editable summary fields
        card = QFrame(self)
        card.setObjectName("Card")
        self.form = QFormLayout(card)
        self.form.setContentsMargins(12, 12, 12, 12)
        self.form.setSpacing(8)

        self.title_edit = QLineEdit(parsed.title, card)
        self.form.addRow("Title *", self.title_edit)

        d = parse_date(parsed.due_date)
        self.date_edit = QDateEdit(card)
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setDate(QDate(d.year, d.month, d.day))
        self.form.addRow("Date *", self.date_edit)

        self.time_edit = QTimeEdit(card)
        self.time_edit.setDisplayFormat("HH:mm (hh:mm AP)")
        if parsed.start_time:
            t = parse_time_hhmm(parsed.start_time)
            if t:
                self.time_edit.setTime(QTime(t.hour, t.minute))
        else:
            plus_10 = now_local() + timedelta(minutes=10)
            self.time_edit.setTime(QTime(plus_10.hour, plus_10.minute))
        self.form.addRow("Scheduled time *", self.time_edit)

        # Reminder-only fields
        self.rem_category_combo = QComboBox(card)
        for cat in REMINDER_CATEGORIES:
            self.rem_category_combo.addItem(cat, cat)
        c_idx = self.rem_category_combo.findData(parsed.reminder_category)
        if c_idx >= 0:
            self.rem_category_combo.setCurrentIndex(c_idx)
        self.form.addRow("Category *", self.rem_category_combo)

        self.rem_person_edit = QLineEdit(parsed.call_person, card)
        self.rem_person_edit.setPlaceholderText("Person name (optional)")
        self.form.addRow("Person name", self.rem_person_edit)

        self.rem_phone_edit = QLineEdit("", card)
        self.rem_phone_edit.setPlaceholderText("Phone number (optional)")
        self.form.addRow("Phone", self.rem_phone_edit)

        # Task-only fields
        self.task_type_combo = QComboBox(card)
        for tt in TASK_TYPES:
            self.task_type_combo.addItem(tt, tt)
        tt_idx = self.task_type_combo.findData(parsed.task_type)
        if tt_idx >= 0:
            self.task_type_combo.setCurrentIndex(tt_idx)
        self.form.addRow("Task type", self.task_type_combo)

        self.repeat_combo = QComboBox(card)
        for rm in REPEAT_MODES:
            self.repeat_combo.addItem(REPEAT_LABELS[rm], rm)
        r_idx = self.repeat_combo.findData(parsed.repeat_mode)
        if r_idx >= 0:
            self.repeat_combo.setCurrentIndex(r_idx)
        self.form.addRow("Repeat", self.repeat_combo)

        self.priority_combo = QComboBox(card)
        for p in PRIORITIES:
            self.priority_combo.addItem(PRIORITY_LABELS[p], p)
        p_idx = self.priority_combo.findData(parsed.priority)
        if p_idx >= 0:
            self.priority_combo.setCurrentIndex(p_idx)
        self.form.addRow("Priority", self.priority_combo)

        self.important_cb = QCheckBox("★ Important", card)
        self.important_cb.setChecked(parsed.important)
        self.form.addRow("", self.important_cb)

        self.warn_10m_cb = QCheckBox("Warn me 10 minutes before", card)
        self.warn_10m_cb.setChecked(parsed.warn_10m_before or parsed.reminder_mode == REMINDER_10M)
        self.form.addRow("Notification", self.warn_10m_cb)

        self.notes_edit = QLineEdit("", card)
        self.notes_edit.setPlaceholderText("Optional notes...")
        self.form.addRow("Notes", self.notes_edit)

        root.addWidget(card)

        self.behavior_group = ReminderBehaviorGroup(initial_behavior=None, parent=self)
        root.addWidget(self.behavior_group)

        btn_row = QHBoxLayout()
        cancel_btn = QPushButton("Cancel", self)
        cancel_btn.clicked.connect(self.reject)

        edit_btn = QPushButton("Open Full Editor...", self)
        edit_btn.clicked.connect(self._open_editor)

        self.save_btn = QPushButton("Save", self)
        self.save_btn.setObjectName("PrimaryBtn")
        self.save_btn.clicked.connect(self._save_as_parsed)

        btn_row.addWidget(cancel_btn)
        btn_row.addStretch(1)
        btn_row.addWidget(edit_btn)
        btn_row.addWidget(self.save_btn)
        root.addLayout(btn_row)

        self._non_kind_clarifications = (
            parsed.needs_clarification and not (parsed.kind_uncertain and len(parsed.questions) == 1)
        )
        self._clarification_edited = False

        if not parsed.kind_uncertain:
            if parsed.item_kind == "reminder":
                self.rb_reminder.setChecked(True)
            else:
                self.rb_task.setChecked(True)

        self.title_edit.textChanged.connect(self._mark_clarified)
        self.date_edit.dateChanged.connect(self._mark_clarified)
        self.time_edit.timeChanged.connect(self._mark_clarified)
        self.rb_task.toggled.connect(self._sync_kind_ui)
        self.rb_reminder.toggled.connect(self._sync_kind_ui)
        self.rem_category_combo.currentIndexChanged.connect(self._sync_kind_ui)
        self._sync_kind_ui()

    def _mark_clarified(self) -> None:
        self._clarification_edited = True
        self._sync_kind_ui()

    def selected_kind(self) -> str | None:
        if self.rb_reminder.isChecked():
            return "reminder"
        if self.rb_task.isChecked():
            return "task"
        return None

    def _sync_kind_ui(self) -> None:
        kind = self.selected_kind()
        is_rem = kind == "reminder"
        is_task = kind == "task"

        if is_rem:
            self.kind_explain_lbl.setText(
                "Flexible — for this day's work. You can move it to next day. Notification at the scheduled time."
            )
            self.save_btn.setText("Save Reminder (Flexible)")
        elif is_task:
            self.kind_explain_lbl.setText(
                "Compulsory — must complete on this day. Notification at the scheduled time."
            )
            self.save_btn.setText("Save Task (Compulsory)")
        else:
            self.kind_explain_lbl.setText(
                "Unsure whether this is a Task or a Reminder — please pick one above before saving."
            )
            self.save_btn.setText("Choose Task or Reminder")

        is_call_rem = is_rem and self.rem_category_combo.currentData() == REMINDER_CATEGORY_CALL
        self.form.setRowVisible(self.rem_category_combo, is_rem)
        self.form.setRowVisible(self.rem_person_edit, is_call_rem)
        self.form.setRowVisible(self.rem_phone_edit, is_call_rem)
        self.behavior_group.setVisible(is_rem)

        self.form.setRowVisible(self.task_type_combo, is_task)
        self.form.setRowVisible(self.repeat_combo, is_task)
        self.form.setRowVisible(self.priority_combo, is_task)
        self.form.setRowVisible(self.warn_10m_cb, is_task)

        clarified = (not self._non_kind_clarifications) or self._clarification_edited
        can_save = kind is not None and bool(self.title_edit.text().strip()) and clarified
        self.save_btn.setEnabled(can_save)

    def _save_as_parsed(self) -> None:
        kind = self.selected_kind()
        if kind is None:
            QMessageBox.warning(
                self,
                "Choose Task or Reminder",
                "Please select whether to create a Compulsory Task or a Flexible Reminder.",
            )
            return
        title = self.title_edit.text().strip()
        if not title:
            QMessageBox.warning(self, "Missing Title", "Please enter a title.")
            return

        qd = self.date_edit.date()
        qt = self.time_edit.time()
        due_str = f"{qd.year():04d}-{qd.month():02d}-{qd.day():02d}"
        time_str = f"{qt.hour():02d}:{qt.minute():02d}"

        if kind == "reminder":
            chosen_beh = self.behavior_group.selected_behavior()
            if chosen_beh is None:
                QMessageBox.warning(
                    self,
                    "Choose Reminder Behavior",
                    "Please choose Option A (Remind only one time) or Option B (Ask me for the next reminder).",
                )
                return
            cat = str(self.rem_category_combo.currentData() or REMINDER_CATEGORY_WORK)
            is_call = cat == REMINDER_CATEGORY_CALL
            fire_dt = datetime(qd.year(), qd.month(), qd.day(), qt.hour(), qt.minute(), 0, tzinfo=LOCAL_TZ)
            self.result_kind = "reminder"
            self.edited_values = {
                "title": title,
                "category": cat,
                "notes": self.notes_edit.text().strip(),
                "call_person": self.rem_person_edit.text().strip() if is_call else "",
                "call_phone": self.rem_phone_edit.text().strip() if is_call else "",
                "fire_at": fire_dt,
                "important": self.important_cb.isChecked(),
                "behavior": chosen_beh,
            }
            self.accept()
            return

        self.result_kind = "task"
        tt = str(self.task_type_combo.currentData() or TYPE_TASK)
        self.edited_values = {
            "title": title,
            "notes": self.notes_edit.text().strip(),
            "due_date": due_str,
            "start_time": time_str,
            "priority": self.priority_combo.currentData(),
            "important": self.important_cb.isChecked(),
            "task_type": tt,
            "call_person": self.parsed.call_person if tt == TYPE_CALL else "",
            "call_phone": "",
            "repeat_mode": self.repeat_combo.currentData(),
            "reminder_mode": REMINDER_AT_START,
            "custom_minutes": 0,
            "reminder_custom_at": None,
            "reminder_behavior": REMINDER_BEHAVIOR_ONE_TIME,
            "is_compulsory": True,
            "warn_10m_before": self.warn_10m_cb.isChecked(),
            "notify_at_time": True,
        }
        self.accept()

    def _open_editor(self) -> None:
        kind = self.selected_kind() or "task"
        qd = self.date_edit.date()
        qt = self.time_edit.time()
        due_str = f"{qd.year():04d}-{qd.month():02d}-{qd.day():02d}"
        time_str = f"{qt.hour():02d}:{qt.minute():02d}"

        if kind == "reminder":
            fire_dt = datetime(qd.year(), qd.month(), qd.day(), qt.hour(), qt.minute(), 0, tzinfo=LOCAL_TZ)
            dlg = ReminderEditorDialog(
                initial_data={
                    "title": self.title_edit.text().strip(),
                    "category": self.rem_category_combo.currentData(),
                    "call_person": self.rem_person_edit.text().strip(),
                    "call_phone": self.rem_phone_edit.text().strip(),
                    "notes": self.notes_edit.text().strip(),
                    "fire_at": fire_dt,
                    "important": self.important_cb.isChecked(),
                    "behavior": self.behavior_group.selected_behavior(),
                },
                parent=self,
            )
            if dlg.exec() == QDialog.DialogCode.Accepted:
                self.result_kind = "reminder"
                self.edited_values = dlg.values()
                self.accept()
            return

        init = {
            "title": self.title_edit.text().strip(),
            "notes": self.notes_edit.text().strip(),
            "due_date": due_str,
            "start_time": time_str,
            "priority": self.priority_combo.currentData(),
            "important": self.important_cb.isChecked(),
            "task_type": self.task_type_combo.currentData(),
            "call_person": self.parsed.call_person,
            "repeat_mode": self.repeat_combo.currentData(),
            "warn_10m_before": self.warn_10m_cb.isChecked(),
        }
        dlg = TaskEditorDialog(initial_data=init, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.result_kind = "task"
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
