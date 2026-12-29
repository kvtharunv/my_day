"""Reusable PySide6 Qt Widgets and light/dark theme styling for My Day."""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta
from typing import Callable

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .constants import (
    DARK_THEME,
    LIGHT_THEME,
    PRIORITY_HIGH,
    PRIORITY_LOW,
    REMINDER_10M,
    REMINDER_1D,
    REMINDER_1H,
    REMINDER_AT_START,
    REMINDER_BEHAVIOR_ASK_NEXT,
    REMINDER_BEHAVIOR_LABELS,
    REMINDER_CATEGORY_CALL,
    REMINDER_CUSTOM,
    REMINDER_NONE,
    REMINDER_STATUS_WAITING_CHOICE,
    REPEAT_LABELS,
    REPEAT_ONCE,
    TYPE_CALL,
)
from .db import ReminderRecord, TaskOccurrence, TaskRecord
from .timeutil import combine_local, format_date_header, format_time_12h, now_local, parse_iso_local, today_local


def resolve_theme_name(preference: str) -> str:
    """Resolve 'system'/'light'/'dark' to concrete 'light' or 'dark'."""
    if preference in ("light", "dark"):
        return preference
    app = QApplication.instance()
    if app is not None and hasattr(app, "styleHints"):
        try:
            scheme = app.styleHints().colorScheme()
            if scheme == Qt.ColorScheme.Dark:
                return "dark"
            if scheme == Qt.ColorScheme.Light:
                return "light"
        except Exception:
            pass
    return "light"


def build_app_stylesheet(theme_name: str) -> str:
    """Generate clean, high-contrast QSS for Light or Dark mode with blue/violet accent."""
    c = DARK_THEME if theme_name == "dark" else LIGHT_THEME
    return f"""
    QMainWindow, QDialog {{
        background-color: {c['bg']};
        color: {c['text']};
    }}
    QWidget {{
        color: {c['text']};
        font-family: "Cantarell", "Noto Sans", "Inter", sans-serif;
        font-size: 13px;
    }}
    QScrollArea {{
        border: none;
        background: transparent;
    }}
    QScrollArea > QWidget > QWidget {{
        background: transparent;
    }}
    QFrame#Card, QFrame#TaskCard, QFrame#CalendarBox, QFrame#SidePanel {{
        background-color: {c['surface']};
        border: 1px solid {c['card_border']};
        border-radius: 12px;
    }}
    QFrame#OverdueTaskCard {{
        background-color: {c['surface']};
        border: 2px solid {c['danger']};
        border-radius: 12px;
    }}
    QFrame#ReminderItemCard {{
        background-color: {c['surface']};
        border: 1px solid {c['card_border']};
        border-left: 4px solid {c['reminder']};
        border-radius: 12px;
    }}
    QFrame#ReminderCard, QFrame#ReminderBanner {{
        background-color: {c['reminder_soft']};
        border: 2px solid {c['reminder_border']};
        border-radius: 12px;
    }}
    QFrame#TaskBanner {{
        background-color: {c['accent_soft']};
        border: 2px solid {c['accent']};
        border-radius: 12px;
    }}
    QFrame#WaitingChoiceCard {{
        background-color: {c['warning_soft']};
        border: 2px solid {c['warning']};
        border-radius: 12px;
    }}
    QFrame#BriefCard {{
        background-color: {c['violet_soft']};
        border: 1px solid {c['violet']};
        border-radius: 12px;
    }}
    QFrame#PendingCard {{
        background-color: {c['warning_soft']};
        border: 1px solid {c['warning']};
        border-radius: 10px;
    }}
    QFrame#OverduePendingCard {{
        background-color: {c['danger_soft']};
        border: 1px solid {c['danger']};
        border-radius: 10px;
    }}
    QFrame#HeaderBar, QFrame#BottomTabBar {{
        background-color: {c['surface']};
        border-bottom: 1px solid {c['card_border']};
    }}
    QFrame#BottomTabBar {{
        border-bottom: none;
        border-top: 1px solid {c['card_border']};
    }}
    QLabel#MutedLabel {{
        color: {c['text_muted']};
    }}
    QLabel#SectionTitle {{
        font-size: 14px;
        font-weight: 700;
        color: {c['text']};
    }}
    QLabel#HeaderTitle {{
        font-size: 20px;
        font-weight: 700;
        color: {c['text']};
    }}
    QPushButton {{
        background-color: {c['surface_alt']};
        color: {c['text']};
        border: 1px solid {c['card_border']};
        border-radius: 8px;
        padding: 6px 12px;
        font-weight: 500;
    }}
    QPushButton:hover {{
        border-color: {c['accent']};
    }}
    QPushButton#PrimaryBtn {{
        background-color: {c['accent']};
        color: {c['accent_text']};
        border: 1px solid {c['accent']};
        font-weight: 600;
    }}
    QPushButton#PrimaryBtn:hover {{
        background-color: {c['accent_hover']};
    }}
    QPushButton#ReminderBtn {{
        background-color: {c['reminder']};
        color: {c['accent_text']};
        border: 1px solid {c['reminder']};
        font-weight: 600;
    }}
    QPushButton#ReminderBtn:hover {{
        background-color: {c['reminder_hover']};
    }}
    QPushButton#DangerBtn {{
        background-color: {c['danger_soft']};
        color: {c['danger']};
        border: 1px solid {c['danger']};
    }}
    QPushButton#TabBtn {{
        background-color: transparent;
        border: none;
        border-radius: 8px;
        padding: 8px 14px;
        font-weight: 600;
        color: {c['text_muted']};
    }}
    QPushButton#TabBtn:checked {{
        background-color: {c['accent_soft']};
        color: {c['accent']};
    }}
    QPushButton#TabBtn:hover {{
        background-color: {c['surface_alt']};
    }}
    QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QDateEdit, QTimeEdit, QSpinBox {{
        background-color: {c['surface']};
        color: {c['text']};
        border: 1px solid {c['card_border']};
        border-radius: 8px;
        padding: 6px 10px;
        selection-background-color: {c['accent']};
        selection-color: {c['accent_text']};
    }}
    QLineEdit:focus, QTextEdit:focus, QComboBox:focus, QDateEdit:focus, QTimeEdit:focus {{
        border-color: {c['accent']};
    }}
    QProgressBar {{
        background-color: {c['surface_alt']};
        border: 1px solid {c['card_border']};
        border-radius: 7px;
        height: 12px;
        text-align: center;
    }}
    QProgressBar::chunk {{
        background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {c['accent']}, stop:1 {c['violet']});
        border-radius: 6px;
    }}
    QTableWidget, QListWidget {{
        background-color: {c['surface']};
        color: {c['text']};
        border: 1px solid {c['card_border']};
        border-radius: 8px;
        gridline-color: {c['card_border']};
    }}
    QHeaderView::section {{
        background-color: {c['surface_alt']};
        color: {c['text']};
        border: none;
        border-bottom: 1px solid {c['card_border']};
        padding: 6px;
        font-weight: 600;
    }}
    """


def _sanitize_tel(phone: str) -> str:
    return re.sub(r"[^0-9+\-()]", "", phone or "")


def _reminder_badge_text(task: TaskRecord) -> str:
    mode = task.reminder_mode
    if not mode or mode == REMINDER_NONE:
        return ""
    mapping = {
        REMINDER_AT_START: "🔔 At start",
        REMINDER_10M: "🔔 10m before",
        REMINDER_1H: "🔔 1h before",
        REMINDER_1D: "🔔 1d before",
        REMINDER_CUSTOM: f"🔔 {task.custom_minutes}m before" if task.custom_minutes else "🔔 Custom",
    }
    base = mapping.get(mode, "🔔 Reminder")
    beh = REMINDER_BEHAVIOR_LABELS.get(task.reminder_behavior, "One time")
    return f"{base} ({beh})"


class QuickAddBar(QFrame):
    """Single-line natural-language quick-add input that always opens Preview before saving."""

    previewRequested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        self.input = QLineEdit(self)
        self.input.setPlaceholderText(
            "Quick add: 'Remind me to send report today 4 PM' (Reminder) or 'Pay bill today 6 PM important' (Task)"
        )
        self.input.returnPressed.connect(self._emit_preview)

        self.btn = QPushButton("Preview & Add", self)
        self.btn.setObjectName("PrimaryBtn")
        self.btn.clicked.connect(self._emit_preview)

        layout.addWidget(self.input, 1)
        layout.addWidget(self.btn)

    def _emit_preview(self) -> None:
        self.previewRequested.emit(self.input.text())

    def clear_text(self) -> None:
        self.input.clear()


class TaskRowCard(QFrame):
    """Compulsory task card with big checkbox, badges, due/overdue state, snooze, and edit/skip/delete."""

    toggleDone = Signal(int, str, bool)
    editRequested = Signal(int)
    deleteRequested = Signal(int, str)
    skipRequested = Signal(int, str)
    snoozeRequested = Signal(int, str)

    def __init__(
        self,
        occ: TaskOccurrence,
        *,
        theme_name: str = "light",
        show_date: bool = False,
        snoozed_until: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.occ = occ
        self.task = occ.task
        self.theme_name = theme_name
        c = DARK_THEME if theme_name == "dark" else LIGHT_THEME

        now_dt = now_local()
        today_str = now_dt.date().isoformat()
        sched_dt = (
            combine_local(occ.occurrence_date, self.task.start_time)
            if self.task.start_time
            else None
        )
        is_overdue = occ.is_open and (
            occ.occurrence_date < today_str
            or (sched_dt is not None and now_dt >= sched_dt + timedelta(minutes=1))
        )
        is_due_now = (
            occ.is_open
            and not is_overdue
            and sched_dt is not None
            and now_dt >= sched_dt
        )
        snooze_dt = parse_iso_local(snoozed_until) if snoozed_until else None
        is_snoozed = occ.is_open and snooze_dt is not None and snooze_dt > now_dt

        self.setObjectName("OverdueTaskCard" if is_overdue else "TaskCard")
        outer = QHBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 10)
        outer.setSpacing(10)

        self.checkbox = QCheckBox(self)
        self.checkbox.setChecked(occ.is_done)
        box_border = c["danger"] if is_overdue else c["accent"]
        self.checkbox.setStyleSheet(
            f"""
            QCheckBox::indicator {{
                width: 24px;
                height: 24px;
                border-radius: 6px;
                border: 2px solid {box_border};
                background: {c['surface']};
            }}
            QCheckBox::indicator:checked {{
                background: {c['accent']};
                border-color: {c['accent']};
            }}
            """
        )
        self.checkbox.setToolTip("Mark completed / undo completion")
        self.checkbox.toggled.connect(
            lambda checked: self.toggleDone.emit(self.task.id, self.occ.occurrence_date, checked)
        )
        outer.addWidget(self.checkbox, 0, Qt.AlignmentFlag.AlignTop)

        mid = QVBoxLayout()
        mid.setSpacing(4)

        top_line = QHBoxLayout()
        top_line.setSpacing(6)

        kind_badge = QLabel("TASK · COMPULSORY", self)
        if is_overdue:
            kind_badge.setStyleSheet(
                f"background:{c['danger_soft']}; color:{c['danger']}; "
                f"padding:2px 7px; border-radius:6px; font-weight:700; font-size:10px;"
            )
        else:
            kind_badge.setStyleSheet(
                f"background:{c['accent_soft']}; color:{c['accent']}; "
                f"padding:2px 7px; border-radius:6px; font-weight:700; font-size:10px;"
            )
        top_line.addWidget(kind_badge)

        title_lbl = QLabel(self.task.title, self)
        title_font = QFont(title_lbl.font())
        title_font.setPointSize(11)
        title_font.setBold(not occ.is_done)
        title_font.setStrikeOut(occ.is_done)
        title_lbl.setFont(title_font)
        title_lbl.setWordWrap(True)
        if occ.is_done:
            title_lbl.setStyleSheet(f"color: {c['text_muted']}; text-decoration: line-through;")
        top_line.addWidget(title_lbl, 1)

        if is_overdue:
            ov_badge = QLabel("Overdue", self)
            ov_badge.setStyleSheet(
                f"background:{c['danger']}; color:{c['accent_text']}; "
                f"padding:2px 7px; border-radius:6px; font-weight:700; font-size:11px;"
            )
            top_line.addWidget(ov_badge)
        elif is_due_now:
            due_badge = QLabel("Due now", self)
            due_badge.setStyleSheet(
                f"background:{c['warning_soft']}; color:{c['warning']}; "
                f"padding:2px 7px; border-radius:6px; font-weight:700; font-size:11px;"
            )
            top_line.addWidget(due_badge)

        if self.task.important:
            imp_badge = QLabel("★ Important", self)
            imp_badge.setStyleSheet(
                f"background:{c['danger_soft']}; color:{c['danger']}; "
                f"padding:2px 7px; border-radius:6px; font-weight:700; font-size:11px;"
            )
            top_line.addWidget(imp_badge)

        if self.task.priority == PRIORITY_HIGH:
            pr_badge = QLabel("High", self)
            pr_badge.setStyleSheet(
                f"background:{c['warning_soft']}; color:{c['warning']}; "
                f"padding:2px 7px; border-radius:6px; font-weight:600; font-size:11px;"
            )
            top_line.addWidget(pr_badge)
        elif self.task.priority == PRIORITY_LOW:
            pr_badge = QLabel("Low", self)
            pr_badge.setStyleSheet(
                f"background:{c['surface_alt']}; color:{c['text_muted']}; "
                f"padding:2px 7px; border-radius:6px; font-size:11px;"
            )
            top_line.addWidget(pr_badge)

        mid.addLayout(top_line)

        meta_parts: list[str] = []
        if show_date:
            meta_parts.append(occ.occurrence_date)
        meta_parts.append(format_time_12h(self.task.start_time) if self.task.start_time else "Anytime")
        meta_parts.append(self.task.task_type)
        if self.task.repeat_mode != REPEAT_ONCE:
            meta_parts.append(f"↻ {REPEAT_LABELS.get(self.task.repeat_mode, self.task.repeat_mode)}")
        if self.task.notify_at_time and self.task.start_time and occ.is_open:
            notif_txt = "🔔 At scheduled time"
            if self.task.warn_10m_before:
                notif_txt += " + 10m warn"
            meta_parts.append(notif_txt)
        else:
            rem_txt = _reminder_badge_text(self.task)
            if rem_txt:
                meta_parts.append(rem_txt)
        if is_snoozed and snooze_dt is not None:
            meta_parts.append(f"Snoozed until {snooze_dt.strftime('%I:%M %p').lstrip('0')}")
        if occ.is_done and occ.completed_at:
            dt = parse_iso_local(occ.completed_at)
            if dt is not None:
                meta_parts.append(f"Done {dt.strftime('%I:%M %p').lstrip('0')}")

        meta_lbl = QLabel(" · ".join(meta_parts), self)
        meta_lbl.setObjectName("MutedLabel")
        meta_lbl.setWordWrap(True)
        mid.addWidget(meta_lbl)

        if self.task.task_type == TYPE_CALL and (self.task.call_person or self.task.call_phone):
            call_row = QHBoxLayout()
            call_row.setSpacing(8)
            if self.task.call_person:
                person_lbl = QLabel(f"👤 {self.task.call_person}", self)
                person_lbl.setStyleSheet(f"color:{c['accent']}; font-weight:600;")
                call_row.addWidget(person_lbl)

            if self.task.call_phone:
                sanitized = _sanitize_tel(self.task.call_phone)
                tel_lbl = QLabel(f'<a href="tel:{sanitized}">{self.task.call_phone}</a>', self)
                tel_lbl.setOpenExternalLinks(False)
                tel_lbl.linkActivated.connect(lambda href: QDesktopServices.openUrl(QUrl(href)))
                tel_lbl.setToolTip("Click to open dialer (never auto-calls)")
                call_row.addWidget(tel_lbl)

                copy_btn = QPushButton("Copy number", self)
                copy_btn.setStyleSheet("padding: 2px 8px; font-size: 11px;")
                copy_btn.clicked.connect(lambda: self._copy_phone(copy_btn, self.task.call_phone))
                call_row.addWidget(copy_btn)

            call_row.addStretch(1)
            mid.addLayout(call_row)

        if self.task.notes:
            notes_lbl = QLabel(self.task.notes, self)
            notes_lbl.setObjectName("MutedLabel")
            notes_lbl.setWordWrap(True)
            mid.addWidget(notes_lbl)

        if occ.is_open and (is_due_now or is_overdue):
            due_actions = QHBoxLayout()
            due_actions.setSpacing(6)
            done_btn = QPushButton("Mark completed", self)
            done_btn.setObjectName("PrimaryBtn")
            done_btn.setStyleSheet("padding: 4px 10px; font-size: 12px;")
            done_btn.clicked.connect(
                lambda: self.toggleDone.emit(self.task.id, self.occ.occurrence_date, True)
            )
            due_actions.addWidget(done_btn)

            snooze_btn = QPushButton("Snooze notification 10 minutes", self)
            snooze_btn.setStyleSheet("padding: 4px 10px; font-size: 12px;")
            snooze_btn.clicked.connect(
                lambda: self.snoozeRequested.emit(self.task.id, self.occ.occurrence_date)
            )
            due_actions.addWidget(snooze_btn)
            due_actions.addStretch(1)
            mid.addLayout(due_actions)

        outer.addLayout(mid, 1)

        actions = QHBoxLayout()
        actions.setSpacing(4)

        edit_btn = QPushButton("Edit", self)
        edit_btn.setStyleSheet("padding: 4px 8px; font-size: 12px;")
        edit_btn.clicked.connect(lambda: self.editRequested.emit(self.task.id))
        actions.addWidget(edit_btn)

        if self.task.repeat_mode != REPEAT_ONCE and not occ.is_done:
            skip_btn = QPushButton("Skip", self)
            skip_btn.setStyleSheet("padding: 4px 8px; font-size: 12px;")
            skip_btn.clicked.connect(lambda: self.skipRequested.emit(self.task.id, occ.occurrence_date))
            actions.addWidget(skip_btn)

        del_btn = QPushButton("Delete", self)
        del_btn.setStyleSheet("padding: 4px 8px; font-size: 12px;")
        del_btn.clicked.connect(lambda: self.deleteRequested.emit(self.task.id, occ.occurrence_date))
        actions.addWidget(del_btn)

        outer.addLayout(actions)

    @staticmethod
    def _copy_phone(btn: QPushButton, phone: str) -> None:
        QApplication.clipboard().setText(phone)
        btn.setText("Copied!")


def _attach_next_reminder_menu(btn: QPushButton, reminder_id: int, callback: Callable[[int, str], None]) -> None:
    """Attach the 10 minutes / 1 hour / Custom time menu to a 'Next reminder...' button."""
    menu = QMenu(btn)
    act_10m = menu.addAction("In 10 minutes")
    act_1h = menu.addAction("In 1 hour")
    act_custom = menu.addAction("Custom time...")
    act_10m.triggered.connect(lambda: callback(reminder_id, "10m"))
    act_1h.triggered.connect(lambda: callback(reminder_id, "1h"))
    act_custom.triggered.connect(lambda: callback(reminder_id, "custom"))
    btn.setMenu(menu)


class WaitingReminderCard(QFrame):
    """Inline prompt card for due/waiting-choice reminders or next-morning pending reminders."""

    scheduleChoice = Signal(int, str)  # reminder_id, '10m' | '1h' | 'custom'
    moveNextDayClicked = Signal(int)
    doTodayClicked = Signal(int)
    doneClicked = Signal(int)
    removeClicked = Signal(int)

    def __init__(
        self,
        rem: ReminderRecord,
        theme_name: str = "light",
        *,
        is_past_pending: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("WaitingChoiceCard")
        c = DARK_THEME if theme_name == "dark" else LIGHT_THEME

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 10, 14, 10)
        root.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(6)
        r_badge = QLabel("REMINDER · FLEXIBLE", self)
        r_badge.setStyleSheet(
            f"background:{c['reminder_soft']}; color:{c['reminder']}; "
            f"padding:2px 7px; border-radius:6px; font-weight:700; font-size:10px;"
        )
        cat_badge = QLabel(rem.category, self)
        cat_badge.setStyleSheet(
            f"background:{c['surface_alt']}; color:{c['text']}; "
            f"padding:2px 7px; border-radius:6px; font-weight:600; font-size:10px;"
        )
        prefix = "Pending from before" if is_past_pending else "Next reminder when?"
        hdr = QLabel(f"🔔 {prefix} — {rem.title}", self)
        hdr.setStyleSheet(f"font-weight: 700; color: {c['text']}; font-size: 14px;")
        hdr.setWordWrap(True)
        top.addWidget(r_badge)
        top.addWidget(cat_badge)
        top.addWidget(hdr, 1)
        root.addLayout(top)

        details: list[str] = []
        if is_past_pending:
            details.append(f"Scheduled {rem.fire_at[:10]}")
        else:
            details.append("Waiting for choice")
        if rem.category == REMINDER_CATEGORY_CALL and rem.call_person:
            details.append(f"Call {rem.call_person}" + (f" ({rem.call_phone})" if rem.call_phone else ""))
        fired_dt = parse_iso_local(rem.last_fired_at or rem.fire_at)
        if fired_dt is not None:
            details.append(fired_dt.strftime("%Y-%m-%d %I:%M %p").lstrip("0"))
        if rem.notes:
            details.append(rem.notes)
        sub = QLabel(" · ".join(details), self)
        sub.setObjectName("MutedLabel")
        sub.setWordWrap(True)
        root.addWidget(sub)

        row = QHBoxLayout()
        row.setSpacing(6)
        bdone = QPushButton("Done", self)
        bdone.setObjectName("ReminderBtn")
        bdone.clicked.connect(lambda: self.doneClicked.emit(rem.id))
        row.addWidget(bdone)

        if is_past_pending:
            btoday = QPushButton("Do today", self)
            btoday.clicked.connect(lambda: self.doTodayClicked.emit(rem.id))
            row.addWidget(btoday)

        bnext_day = QPushButton("I will do it next day", self)
        bnext_day.clicked.connect(lambda: self.moveNextDayClicked.emit(rem.id))
        row.addWidget(bnext_day)

        if not is_past_pending:
            bnext = QPushButton("Next reminder...", self)
            _attach_next_reminder_menu(bnext, rem.id, self.scheduleChoice.emit)
            row.addWidget(bnext)

        brem = QPushButton("Remove", self)
        brem.clicked.connect(lambda: self.removeClicked.emit(rem.id))
        row.addWidget(brem)
        row.addStretch(1)
        root.addLayout(row)


class ReminderRowCard(QFrame):
    """Card for a flexible reminder inside Today, Calendar day view, or the Reminders tab."""

    scheduleChoice = Signal(int, str)
    moveNextDayClicked = Signal(int)
    doTodayClicked = Signal(int)
    doneClicked = Signal(int)
    removeClicked = Signal(int)
    editClicked = Signal(int)
    deleteClicked = Signal(int)

    def __init__(
        self,
        rem: ReminderRecord,
        *,
        theme_name: str = "light",
        is_past_pending: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        c = DARK_THEME if theme_name == "dark" else LIGHT_THEME
        is_waiting_choice = rem.status == REMINDER_STATUS_WAITING_CHOICE
        is_active = rem.status in ("waiting", REMINDER_STATUS_WAITING_CHOICE)
        self.setObjectName("WaitingChoiceCard" if (is_waiting_choice or is_past_pending) else "ReminderItemCard")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 10, 14, 10)
        outer.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(6)

        kind_badge = QLabel("REMINDER · FLEXIBLE", self)
        kind_badge.setStyleSheet(
            f"background:{c['reminder_soft']}; color:{c['reminder']}; "
            f"padding:2px 7px; border-radius:6px; font-weight:700; font-size:10px;"
        )
        top.addWidget(kind_badge)

        cat_badge = QLabel(rem.category, self)
        cat_badge.setStyleSheet(
            f"background:{c['surface_alt']}; color:{c['text']}; "
            f"padding:2px 7px; border-radius:6px; font-weight:700; font-size:11px;"
        )
        top.addWidget(cat_badge)

        title_lbl = QLabel(rem.title, self)
        title_font = QFont(title_lbl.font())
        title_font.setPointSize(11)
        title_font.setBold(True)
        title_lbl.setFont(title_font)
        title_lbl.setWordWrap(True)
        top.addWidget(title_lbl, 1)

        # Behavior badge ("One time" vs "Ask next reminder")
        type_text = REMINDER_BEHAVIOR_LABELS.get(rem.behavior, rem.behavior)
        type_badge = QLabel(type_text, self)
        type_bg = c["violet_soft"] if rem.behavior == REMINDER_BEHAVIOR_ASK_NEXT else c["accent_soft"]
        type_fg = c["violet"] if rem.behavior == REMINDER_BEHAVIOR_ASK_NEXT else c["accent"]
        type_badge.setStyleSheet(
            f"background:{type_bg}; color:{type_fg}; padding:2px 8px; border-radius:6px; font-weight:600; font-size:11px;"
        )
        top.addWidget(type_badge)

        # Status badge (Waiting, Due, Waiting for choice, Done, Removed)
        fire_dt = parse_iso_local(rem.fire_at)
        now_dt = now_local()
        if is_past_pending:
            st_text = "Pending from before"
            st_bg, st_fg = c["warning_soft"], c["warning"]
        elif is_waiting_choice:
            st_text = "Due · Waiting choice"
            st_bg, st_fg = c["warning_soft"], c["warning"]
        elif rem.status == "waiting" and fire_dt is not None and now_dt >= fire_dt:
            st_text = "Due"
            st_bg, st_fg = c["danger_soft"], c["danger"]
        elif rem.status == "waiting":
            st_text = "Waiting"
            st_bg, st_fg = c["surface_alt"], c["text"]
        elif rem.status == "done":
            st_text = "Done"
            st_bg, st_fg = c["success_soft"], c["success"]
        elif rem.status == "removed":
            st_text = "Removed / Fired once"
            st_bg, st_fg = c["surface_alt"], c["text_muted"]
        else:
            st_text = rem.status
            st_bg, st_fg = c["surface_alt"], c["text_muted"]

        st_badge = QLabel(st_text, self)
        st_badge.setStyleSheet(
            f"background:{st_bg}; color:{st_fg}; padding:2px 8px; border-radius:6px; font-weight:700; font-size:11px;"
        )
        top.addWidget(st_badge)

        if rem.important:
            imp = QLabel("★ Important", self)
            imp.setStyleSheet(
                f"background:{c['danger_soft']}; color:{c['danger']}; padding:2px 7px; border-radius:6px; font-weight:700; font-size:11px;"
            )
            top.addWidget(imp)

        outer.addLayout(top)

        dt_str = fire_dt.strftime("%Y-%m-%d %I:%M %p").lstrip("0") if fire_dt else rem.fire_at
        meta_parts = [f"Scheduled: {dt_str}"]
        if rem.notes:
            meta_parts.append(rem.notes)
        meta_lbl = QLabel(" · ".join(meta_parts), self)
        meta_lbl.setObjectName("MutedLabel")
        meta_lbl.setWordWrap(True)
        outer.addWidget(meta_lbl)

        if rem.category == REMINDER_CATEGORY_CALL and (rem.call_person or rem.call_phone):
            crow = QHBoxLayout()
            crow.setSpacing(8)
            if rem.call_person:
                plbl = QLabel(f"👤 Call {rem.call_person}", self)
                plbl.setStyleSheet(f"color:{c['reminder']}; font-weight:600;")
                crow.addWidget(plbl)
            if rem.call_phone:
                san = _sanitize_tel(rem.call_phone)
                tlbl = QLabel(f'<a href="tel:{san}">{rem.call_phone}</a>', self)
                tlbl.setOpenExternalLinks(False)
                tlbl.linkActivated.connect(lambda href: QDesktopServices.openUrl(QUrl(href)))
                crow.addWidget(tlbl)
                cbtn = QPushButton("Copy number", self)
                cbtn.setStyleSheet("padding: 2px 8px; font-size: 11px;")
                cbtn.clicked.connect(lambda: TaskRowCard._copy_phone(cbtn, rem.call_phone))
                crow.addWidget(cbtn)
            crow.addStretch(1)
            outer.addLayout(crow)

        act_row = QHBoxLayout()
        act_row.setSpacing(6)
        if is_active:
            done_b = QPushButton("Done", self)
            done_b.setObjectName("ReminderBtn")
            done_b.clicked.connect(lambda: self.doneClicked.emit(rem.id))
            act_row.addWidget(done_b)

            if is_past_pending:
                today_b = QPushButton("Do today", self)
                today_b.clicked.connect(lambda: self.doTodayClicked.emit(rem.id))
                act_row.addWidget(today_b)

            next_day_b = QPushButton("I will do it next day", self)
            next_day_b.clicked.connect(lambda: self.moveNextDayClicked.emit(rem.id))
            act_row.addWidget(next_day_b)

            next_b = QPushButton("Next reminder...", self)
            _attach_next_reminder_menu(next_b, rem.id, self.scheduleChoice.emit)
            act_row.addWidget(next_b)

            rem_b = QPushButton("Remove", self)
            rem_b.clicked.connect(lambda: self.removeClicked.emit(rem.id))
            act_row.addWidget(rem_b)
        elif rem.status == "removed":
            next_day_b = QPushButton("I will do it next day", self)
            next_day_b.clicked.connect(lambda: self.moveNextDayClicked.emit(rem.id))
            act_row.addWidget(next_day_b)

        act_row.addStretch(1)
        edit_b = QPushButton("Edit", self)
        edit_b.clicked.connect(lambda: self.editClicked.emit(rem.id))
        del_b = QPushButton("Delete", self)
        del_b.clicked.connect(lambda: self.deleteClicked.emit(rem.id))
        act_row.addWidget(edit_b)
        act_row.addWidget(del_b)
        outer.addLayout(act_row)


class BriefCard(QFrame):
    """In-app Morning Brief or Evening Review card."""

    def __init__(self, kind: str, content: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("BriefCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(6)

        title = QLabel(content.get("title", "My Day Brief"), self)
        title.setObjectName("SectionTitle")
        layout.addWidget(title)

        body = QLabel(content.get("body", ""), self)
        body.setWordWrap(True)
        layout.addWidget(body)

        if kind == "evening":
            completed_titles = content.get("completed_titles") or []
            if completed_titles:
                comp_lbl = QLabel("Completed: " + ", ".join(completed_titles[:6]), self)
                comp_lbl.setObjectName("MutedLabel")
                comp_lbl.setWordWrap(True)
                layout.addWidget(comp_lbl)
            unfinished_titles = content.get("unfinished_titles") or []
            if unfinished_titles:
                unfin_lbl = QLabel(
                    "Still due today (compulsory): " + ", ".join(unfinished_titles[:6]),
                    self,
                )
                unfin_lbl.setWordWrap(True)
                layout.addWidget(unfin_lbl)


class MonthCalendarWidget(QFrame):
    """Month calendar grid with compulsory task counts and reminder markers."""

    dateSelected = Signal(str)
    monthChanged = Signal(int, int)

    def __init__(self, *, theme_name: str = "light", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("CalendarBox")
        self.theme_name = theme_name
        today = today_local()
        self.year = today.year
        self.month = today.month
        self.selected_date = today.isoformat()
        self.summary: dict[str, dict[str, int]] = {}
        self.reminder_counts: dict[str, int] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)

        nav = QHBoxLayout()
        self.prev_btn = QPushButton("<", self)
        self.prev_btn.setFixedWidth(34)
        self.prev_btn.clicked.connect(self.prev_month)

        self.month_lbl = QLabel("", self)
        self.month_lbl.setObjectName("SectionTitle")
        self.month_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.today_btn = QPushButton("Today", self)
        self.today_btn.clicked.connect(self.go_today)

        self.next_btn = QPushButton(">", self)
        self.next_btn.setFixedWidth(34)
        self.next_btn.clicked.connect(self.next_month)

        nav.addWidget(self.prev_btn)
        nav.addWidget(self.month_lbl, 1)
        nav.addWidget(self.today_btn)
        nav.addWidget(self.next_btn)
        root.addLayout(nav)

        self.grid = QGridLayout()
        self.grid.setSpacing(4)
        headers = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        for col, name in enumerate(headers):
            lbl = QLabel(name, self)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setObjectName("MutedLabel")
            self.grid.addWidget(lbl, 0, col)

        self.day_buttons: list[QPushButton] = []
        self.cell_dates: list[str] = [""] * 42
        for idx in range(42):
            btn = QPushButton("", self)
            btn.setMinimumHeight(44)
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            btn.clicked.connect(lambda _=False, i=idx: self._on_cell_clicked(i))
            r = 1 + idx // 7
            col = idx % 7
            self.grid.addWidget(btn, r, col)
            self.day_buttons.append(btn)

        root.addLayout(self.grid)

        legend = QLabel("● Compulsory tasks   ✓ All completed   🔔 Reminders", self)
        legend.setObjectName("MutedLabel")
        legend.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(legend)

        self._render()

    def set_theme(self, theme_name: str) -> None:
        self.theme_name = theme_name
        self._render()

    def set_month_data(
        self,
        year: int,
        month: int,
        summary: dict[str, dict[str, int]],
        selected_date: str,
        reminder_counts: dict[str, int] | None = None,
    ) -> None:
        self.year = year
        self.month = month
        self.summary = summary
        self.selected_date = selected_date
        self.reminder_counts = reminder_counts or {}
        self._render()

    def prev_month(self) -> None:
        if self.month == 1:
            self.year -= 1
            self.month = 12
        else:
            self.month -= 1
        self.monthChanged.emit(self.year, self.month)

    def next_month(self) -> None:
        if self.month == 12:
            self.year += 1
            self.month = 1
        else:
            self.month += 1
        self.monthChanged.emit(self.year, self.month)

    def go_today(self) -> None:
        t = today_local()
        self.year = t.year
        self.month = t.month
        self.selected_date = t.isoformat()
        self.monthChanged.emit(self.year, self.month)
        self.dateSelected.emit(self.selected_date)

    def _on_cell_clicked(self, index: int) -> None:
        if 0 <= index < len(self.cell_dates) and self.cell_dates[index]:
            self.dateSelected.emit(self.cell_dates[index])

    def _render(self) -> None:
        c = DARK_THEME if self.theme_name == "dark" else LIGHT_THEME
        self.month_lbl.setText(f"{calendar.month_name[self.month]} {self.year}")

        cal = calendar.Calendar(firstweekday=0)
        weeks = cal.monthdatescalendar(self.year, self.month)
        flat_days: list[date] = [d for w in weeks for d in w]
        while len(flat_days) < 42:
            flat_days.append(flat_days[-1] + timedelta(days=1))

        today_str = today_local().isoformat()

        for idx, (btn, day) in enumerate(zip(self.day_buttons, flat_days)):
            day_str = day.isoformat()
            in_month = day.month == self.month
            self.cell_dates[idx] = day_str

            info = self.summary.get(day_str, {"open": 0, "done": 0})
            open_cnt = info.get("open", 0)
            done_cnt = info.get("done", 0)
            rem_cnt = self.reminder_counts.get(day_str, 0)

            markers: list[str] = []
            if open_cnt > 0:
                markers.append(f"● {open_cnt}")
            elif done_cnt > 0:
                markers.append(f"✓ {done_cnt}")
            if rem_cnt > 0:
                markers.append(f"🔔 {rem_cnt}")

            marker = ("\n" + " ".join(markers)) if markers else ""
            btn.setText(f"{day.day}{marker}")

            is_selected = day_str == self.selected_date
            is_today = day_str == today_str

            if is_selected:
                bg = c["selected_bg"]
                fg = c["selected_text"]
                border = c["selected_bg"]
            elif open_cnt == 0 and done_cnt > 0 and in_month:
                bg = c["success_soft"]
                fg = c["success"]
                border = c["today_border"] if is_today else c["card_border"]
            elif open_cnt > 0 and in_month:
                bg = c["accent_soft"]
                fg = c["text"]
                border = c["today_border"] if is_today else c["card_border"]
            else:
                bg = c["surface"] if in_month else c["bg"]
                fg = c["text"] if in_month else c["text_muted"]
                border = c["today_border"] if is_today else c["card_border"]

            border_w = "2px" if is_today or is_selected else "1px"
            btn.setStyleSheet(
                f"""
                QPushButton {{
                    background-color: {bg};
                    color: {fg};
                    border: {border_w} solid {border};
                    border-radius: 8px;
                    padding: 2px;
                    font-size: 12px;
                    font-weight: {'700' if is_today or is_selected else '500'};
                }}
                QPushButton:hover {{
                    border-color: {c['accent']};
                }}
                """
            )


class DayWorkPanel(QFrame):
    """Displays a selected date's Compulsory tasks, Daily tasks, and Reminders in separate sections."""

    addTaskOnDate = Signal(str)
    addReminderOnDate = Signal(str)
    applyTemplateOnDate = Signal(str)

    def __init__(self, *, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("SidePanel")
        self.selected_date = today_local().isoformat()

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)

        hdr = QHBoxLayout()
        self.date_lbl = QLabel("", self)
        self.date_lbl.setObjectName("SectionTitle")
        hdr.addWidget(self.date_lbl, 1)

        self.add_rem_btn = QPushButton("🔔 + Reminder", self)
        self.add_rem_btn.setObjectName("ReminderBtn")
        self.add_rem_btn.clicked.connect(lambda: self.addReminderOnDate.emit(self.selected_date))
        hdr.addWidget(self.add_rem_btn)

        self.add_btn = QPushButton("🎯 + Task", self)
        self.add_btn.setObjectName("PrimaryBtn")
        self.add_btn.clicked.connect(lambda: self.addTaskOnDate.emit(self.selected_date))
        hdr.addWidget(self.add_btn)
        root.addLayout(hdr)

        sub_hdr = QHBoxLayout()
        self.summary_lbl = QLabel("", self)
        self.summary_lbl.setObjectName("MutedLabel")
        sub_hdr.addWidget(self.summary_lbl, 1)

        self.tmpl_btn = QPushButton("Apply template", self)
        self.tmpl_btn.setStyleSheet("padding: 3px 8px; font-size: 12px;")
        self.tmpl_btn.clicked.connect(lambda: self.applyTemplateOnDate.emit(self.selected_date))
        sub_hdr.addWidget(self.tmpl_btn)
        root.addLayout(sub_hdr)

        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.container = QWidget(self.scroll)
        self.list_layout = QVBoxLayout(self.container)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(6)
        self.list_layout.addStretch(1)
        self.scroll.setWidget(self.container)
        root.addWidget(self.scroll, 1)

    def render_day(
        self,
        day_str: str,
        occurrences: list[TaskOccurrence],
        *,
        reminders: list[ReminderRecord] | None = None,
        snooze_map: dict[int, str] | None = None,
        theme_name: str,
        on_toggle: Callable[[int, str, bool], None],
        on_edit: Callable[[int], None],
        on_delete: Callable[[int, str], None],
        on_skip: Callable[[int, str], None],
        on_snooze_task: Callable[[int, str], None] | None = None,
        on_rem_done: Callable[[int], None] | None = None,
        on_rem_next_day: Callable[[int], None] | None = None,
        on_rem_choice: Callable[[int, str], None] | None = None,
        on_rem_remove: Callable[[int], None] | None = None,
        on_rem_edit: Callable[[int], None] | None = None,
        on_rem_delete: Callable[[int], None] | None = None,
    ) -> None:
        self.selected_date = day_str
        self.date_lbl.setText(format_date_header(day_str))
        day_reminders = reminders or []
        snoozes = snooze_map or {}

        while self.list_layout.count() > 1:
            item = self.list_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        visible = [o for o in occurrences if not o.is_skipped]
        normal_occs = [o for o in visible if o.task.repeat_mode == REPEAT_ONCE]
        daily_occs = [o for o in visible if o.task.repeat_mode != REPEAT_ONCE]

        normal_done = sum(1 for o in normal_occs if o.is_done)
        daily_done = sum(1 for o in daily_occs if o.is_done)
        total_done = normal_done + daily_done
        self.summary_lbl.setText(
            f"Tasks: {total_done} of {len(visible)} done · Reminders: {len(day_reminders)}"
        )

        if not visible and not day_reminders:
            empty = QLabel("No compulsory tasks or reminders scheduled on this date.", self.container)
            empty.setObjectName("MutedLabel")
            self.list_layout.insertWidget(0, empty)
            return

        insert_idx = 0
        if normal_occs:
            n_hdr = QLabel(f"Compulsory tasks ({len(normal_occs)})", self.container)
            n_hdr.setObjectName("SectionTitle")
            self.list_layout.insertWidget(insert_idx, n_hdr)
            insert_idx += 1
            for occ in normal_occs:
                card = TaskRowCard(
                    occ,
                    theme_name=theme_name,
                    snoozed_until=snoozes.get(occ.task.id),
                    parent=self.container,
                )
                card.toggleDone.connect(on_toggle)
                card.editRequested.connect(on_edit)
                card.deleteRequested.connect(on_delete)
                card.skipRequested.connect(on_skip)
                if on_snooze_task is not None:
                    card.snoozeRequested.connect(on_snooze_task)
                self.list_layout.insertWidget(insert_idx, card)
                insert_idx += 1

        if daily_occs:
            d_hdr = QLabel(f"Daily tasks ({len(daily_occs)})", self.container)
            d_hdr.setObjectName("SectionTitle")
            self.list_layout.insertWidget(insert_idx, d_hdr)
            insert_idx += 1
            for occ in daily_occs:
                card = TaskRowCard(
                    occ,
                    theme_name=theme_name,
                    snoozed_until=snoozes.get(occ.task.id),
                    parent=self.container,
                )
                card.toggleDone.connect(on_toggle)
                card.editRequested.connect(on_edit)
                card.deleteRequested.connect(on_delete)
                card.skipRequested.connect(on_skip)
                if on_snooze_task is not None:
                    card.snoozeRequested.connect(on_snooze_task)
                self.list_layout.insertWidget(insert_idx, card)
                insert_idx += 1

        if day_reminders:
            r_hdr = QLabel(f"Reminders ({len(day_reminders)})", self.container)
            r_hdr.setObjectName("SectionTitle")
            self.list_layout.insertWidget(insert_idx, r_hdr)
            insert_idx += 1
            for rem in day_reminders:
                rcard = ReminderRowCard(rem, theme_name=theme_name, parent=self.container)
                if on_rem_done is not None:
                    rcard.doneClicked.connect(on_rem_done)
                if on_rem_next_day is not None:
                    rcard.moveNextDayClicked.connect(on_rem_next_day)
                if on_rem_choice is not None:
                    rcard.scheduleChoice.connect(on_rem_choice)
                if on_rem_remove is not None:
                    rcard.removeClicked.connect(on_rem_remove)
                if on_rem_edit is not None:
                    rcard.editClicked.connect(on_rem_edit)
                if on_rem_delete is not None:
                    rcard.deleteClicked.connect(on_rem_delete)
                self.list_layout.insertWidget(insert_idx, rcard)
                insert_idx += 1
