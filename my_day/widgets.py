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
    REMINDER_CUSTOM,
    REMINDER_NONE,
    REMINDER_STATUS_WAITING_CHOICE,
    REPEAT_LABELS,
    REPEAT_ONCE,
    TYPE_CALL,
)
from .db import ReminderRecord, TaskOccurrence, TaskRecord
from .timeutil import format_date_header, format_time_12h, now_local, parse_iso_local, today_local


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
    QFrame#ReminderCard {{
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
            "Quick add: e.g. 'Call someone tomorrow 11 AM remind 10 min before' or 'Gym daily 7 AM'"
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
    """Task card with big checkbox, badges, call actions (copy/tel), and edit/skip/delete."""

    toggleDone = Signal(int, str, bool)
    editRequested = Signal(int)
    deleteRequested = Signal(int, str)
    skipRequested = Signal(int, str)

    def __init__(
        self,
        occ: TaskOccurrence,
        *,
        theme_name: str = "light",
        show_date: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.occ = occ
        self.task = occ.task
        self.theme_name = theme_name
        c = DARK_THEME if theme_name == "dark" else LIGHT_THEME

        self.setObjectName("TaskCard")
        outer = QHBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 10)
        outer.setSpacing(10)

        self.checkbox = QCheckBox(self)
        self.checkbox.setChecked(occ.is_done)
        self.checkbox.setStyleSheet(
            f"""
            QCheckBox::indicator {{
                width: 24px;
                height: 24px;
                border-radius: 6px;
                border: 2px solid {c['accent']};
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
        rem_txt = _reminder_badge_text(self.task)
        if rem_txt:
            meta_parts.append(rem_txt)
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


class WaitingReminderCard(QFrame):
    """Inline 'Next reminder when?' prompt card for waiting-choice reminders."""

    scheduleChoice = Signal(int, str)  # reminder_id, '10m' | '1h' | 'tomorrow_same_time' | 'custom'
    doneClicked = Signal(int)

    def __init__(self, rem: ReminderRecord, theme_name: str = "light", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("WaitingChoiceCard")
        c = DARK_THEME if theme_name == "dark" else LIGHT_THEME

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 10, 14, 10)
        root.setSpacing(6)

        hdr = QLabel(f"🔔 Next reminder when? — {rem.title}", self)
        hdr.setStyleSheet(f"font-weight: 700; color: {c['text']}; font-size: 14px;")
        hdr.setWordWrap(True)
        root.addWidget(hdr)

        details: list[str] = ["Waiting for next-reminder choice"]
        if rem.call_person:
            details.append(f"Call {rem.call_person}" + (f" ({rem.call_phone})" if rem.call_phone else ""))
        fired_dt = parse_iso_local(rem.last_fired_at or rem.fire_at)
        if fired_dt is not None:
            details.append(f"Fired {fired_dt.strftime('%Y-%m-%d %I:%M %p').lstrip('0')}")
        sub = QLabel(" · ".join(details), self)
        sub.setObjectName("MutedLabel")
        sub.setWordWrap(True)
        root.addWidget(sub)

        row = QHBoxLayout()
        row.setSpacing(6)
        b10 = QPushButton("10 min", self)
        b1h = QPushButton("1 hour", self)
        btom = QPushButton("Tomorrow same time", self)
        bcust = QPushButton("Custom...", self)
        bdone = QPushButton("Done (remove)", self)
        bdone.setObjectName("PrimaryBtn")

        b10.clicked.connect(lambda: self.scheduleChoice.emit(rem.id, "10m"))
        b1h.clicked.connect(lambda: self.scheduleChoice.emit(rem.id, "1h"))
        btom.clicked.connect(lambda: self.scheduleChoice.emit(rem.id, "tomorrow_same_time"))
        bcust.clicked.connect(lambda: self.scheduleChoice.emit(rem.id, "custom"))
        bdone.clicked.connect(lambda: self.doneClicked.emit(rem.id))

        for b in (b10, b1h, btom, bcust, bdone):
            row.addWidget(b)
        row.addStretch(1)
        root.addLayout(row)


class ReminderRowCard(QFrame):
    """Card for an active reminder inside the dedicated Reminders tab."""

    scheduleChoice = Signal(int, str)
    doneClicked = Signal(int)
    editClicked = Signal(int)
    deleteClicked = Signal(int)

    def __init__(
        self,
        rem: ReminderRecord,
        *,
        theme_name: str = "light",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        c = DARK_THEME if theme_name == "dark" else LIGHT_THEME
        is_waiting_choice = rem.status == REMINDER_STATUS_WAITING_CHOICE
        self.setObjectName("WaitingChoiceCard" if is_waiting_choice else "TaskCard")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 10, 14, 10)
        outer.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(8)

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

        # Status badge (Waiting, Due, Waiting for next-reminder choice, Done)
        fire_dt = parse_iso_local(rem.fire_at)
        now_dt = now_local()
        if is_waiting_choice:
            st_text = "Waiting for next-reminder choice"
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

        # Date & time + task link + call info
        dt_str = fire_dt.strftime("%Y-%m-%d %I:%M %p").lstrip("0") if fire_dt else rem.fire_at
        meta_parts = [f"Next: {dt_str}"]
        if rem.task_id is not None:
            meta_parts.append("Linked to task")
        meta_lbl = QLabel(" · ".join(meta_parts), self)
        meta_lbl.setObjectName("MutedLabel")
        outer.addWidget(meta_lbl)

        if rem.call_person or rem.call_phone:
            crow = QHBoxLayout()
            crow.setSpacing(8)
            if rem.call_person:
                plbl = QLabel(f"👤 Call {rem.call_person}", self)
                plbl.setStyleSheet(f"color:{c['accent']}; font-weight:600;")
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

        # Inline action buttons
        act_row = QHBoxLayout()
        act_row.setSpacing(6)
        if is_waiting_choice:
            q_lbl = QLabel("Next reminder when?", self)
            q_lbl.setStyleSheet("font-weight: 600;")
            act_row.addWidget(q_lbl)
            for label, code in (
                ("10 min", "10m"),
                ("1 hour", "1h"),
                ("Tomorrow same time", "tomorrow_same_time"),
                ("Custom...", "custom"),
            ):
                b = QPushButton(label, self)
                b.clicked.connect(lambda _=False, c_code=code: self.scheduleChoice.emit(rem.id, c_code))
                act_row.addWidget(b)
            done_b = QPushButton("Done (remove)", self)
            done_b.setObjectName("PrimaryBtn")
            done_b.clicked.connect(lambda: self.doneClicked.emit(rem.id))
            act_row.addWidget(done_b)
        elif rem.status == "waiting":
            done_b = QPushButton("Done", self)
            done_b.clicked.connect(lambda: self.doneClicked.emit(rem.id))
            act_row.addWidget(done_b)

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

    moveUnfinishedClicked = Signal()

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

            if int(content.get("unfinished_once_count", 0)) > 0:
                row = QHBoxLayout()
                btn = QPushButton("Move unfinished to tomorrow", self)
                btn.setObjectName("PrimaryBtn")
                btn.clicked.connect(self.moveUnfinishedClicked.emit)
                row.addWidget(btn)
                row.addStretch(1)
                layout.addLayout(row)


class MonthCalendarWidget(QFrame):
    """Month calendar grid with open-task dots/counts and fully-completed marks."""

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

        legend = QLabel("● Open tasks   ✓ All completed", self)
        legend.setObjectName("MutedLabel")
        legend.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(legend)

        self._render()

    def set_theme(self, theme_name: str) -> None:
        self.theme_name = theme_name
        self._render()

    def set_month_data(self, year: int, month: int, summary: dict[str, dict[str, int]], selected_date: str) -> None:
        self.year = year
        self.month = month
        self.summary = summary
        self.selected_date = selected_date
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

            marker = ""
            if open_cnt > 0:
                marker = f"\n● {open_cnt}"
            elif done_cnt > 0:
                marker = f"\n✓ {done_cnt}"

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
    """Displays a selected date's normal tasks and daily tasks in separate sections."""

    addTaskOnDate = Signal(str)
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

        self.add_btn = QPushButton("+ Add task on this date", self)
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
        theme_name: str,
        on_toggle: Callable[[int, str, bool], None],
        on_edit: Callable[[int], None],
        on_delete: Callable[[int, str], None],
        on_skip: Callable[[int, str], None],
    ) -> None:
        self.selected_date = day_str
        self.date_lbl.setText(format_date_header(day_str))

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
            f"{total_done} of {len(visible)} done ({normal_done} normal, {daily_done} daily)"
        )

        if not visible:
            empty = QLabel("No tasks scheduled on this date.", self.container)
            empty.setObjectName("MutedLabel")
            self.list_layout.insertWidget(0, empty)
            return

        insert_idx = 0
        if normal_occs:
            n_hdr = QLabel(f"Tasks ({len(normal_occs)})", self.container)
            n_hdr.setObjectName("SectionTitle")
            self.list_layout.insertWidget(insert_idx, n_hdr)
            insert_idx += 1
            for occ in normal_occs:
                card = TaskRowCard(occ, theme_name=theme_name, parent=self.container)
                card.toggleDone.connect(on_toggle)
                card.editRequested.connect(on_edit)
                card.deleteRequested.connect(on_delete)
                card.skipRequested.connect(on_skip)
                self.list_layout.insertWidget(insert_idx, card)
                insert_idx += 1

        if daily_occs:
            d_hdr = QLabel(f"Daily tasks ({len(daily_occs)})", self.container)
            d_hdr.setObjectName("SectionTitle")
            self.list_layout.insertWidget(insert_idx, d_hdr)
            insert_idx += 1
            for occ in daily_occs:
                card = TaskRowCard(occ, theme_name=theme_name, parent=self.container)
                card.toggleDone.connect(on_toggle)
                card.editRequested.connect(on_edit)
                card.deleteRequested.connect(on_delete)
                card.skipRequested.connect(on_skip)
                self.list_layout.insertWidget(insert_idx, card)
                insert_idx += 1
