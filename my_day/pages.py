"""Five approved pages: Today | Calendar | Daily Tasks | Reminders | Completed."""

from __future__ import annotations

from datetime import timedelta

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from .constants import (
    DARK_THEME,
    LIGHT_THEME,
    REMINDER_10M,
    REMINDER_1D,
    REMINDER_1H,
    REMINDER_AT_START,
    REMINDER_BEHAVIOR_LABELS,
    REMINDER_CUSTOM,
    REMINDER_NONE,
    REPEAT_LABELS,
    REPEAT_ONCE,
    TYPE_TASK,
)
from .db import Database, TaskOccurrence, TaskRecord
from .dialogs import ApplyTemplateDialog, TemplateEditorDialog
from .reminders import ensure_in_app_briefs
from .settings import SettingsStore
from .timeutil import format_date_header, format_time_12h, now_local, parse_iso_local, today_local
from .widgets import (
    BriefCard,
    DayWorkPanel,
    MonthCalendarWidget,
    QuickAddBar,
    ReminderRowCard,
    TaskRowCard,
    WaitingReminderCard,
)


def _clear_layout_widgets(layout: QVBoxLayout, *, keep_tail: int = 0) -> None:
    while layout.count() > keep_tail:
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.deleteLater()


def _format_task_reminder_summary(task: TaskRecord) -> str:
    if not task.reminder_mode or task.reminder_mode == REMINDER_NONE:
        return "No reminder"
    labels = {
        REMINDER_AT_START: "At start",
        REMINDER_10M: "10m before",
        REMINDER_1H: "1h before",
        REMINDER_1D: "1d before",
        REMINDER_CUSTOM: f"{task.custom_minutes}m before" if task.custom_minutes else "Custom",
    }
    base = labels.get(task.reminder_mode, task.reminder_mode)
    beh = REMINDER_BEHAVIOR_LABELS.get(task.reminder_behavior, "One time")
    return f"{base} ({beh})"


class TodayPage(QWidget):
    """Split view: Left = Waiting prompts / Progress / QuickAdd / Pending / Normal Schedule / Daily Tasks / Completed; Right = Calendar."""

    quickAddRequested = Signal(str)
    addTaskOnDate = Signal(str)
    editTask = Signal(int)
    deleteTask = Signal(int, str)
    skipTask = Signal(int, str)
    toggleTaskDone = Signal(int, str, bool)
    movePendingTo = Signal(int, str)
    moveUnfinishedTomorrow = Signal()
    applyTemplateOnDate = Signal(str)
    loadSampleDay = Signal()
    reminderScheduleChoice = Signal(int, str)
    reminderDone = Signal(int)

    def __init__(self, db: Database, settings_store: SettingsStore, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self.settings_store = settings_store
        self.theme_name = "light"
        today_d = today_local()
        self.cal_year = today_d.year
        self.cal_month = today_d.month
        self.selected_date = today_d.isoformat()

        root = QHBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(12)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        root.addWidget(splitter)

        # LEFT column
        left_scroll = QScrollArea(splitter)
        left_scroll.setWidgetResizable(True)
        left_inner = QWidget(left_scroll)
        self.left_layout = QVBoxLayout(left_inner)
        self.left_layout.setContentsMargins(0, 0, 8, 0)
        self.left_layout.setSpacing(10)

        # Waiting-for-choice reminder prompt cards
        self.waiting_box = QVBoxLayout()
        self.waiting_box.setSpacing(6)
        self.left_layout.addLayout(self.waiting_box)

        # Morning / Evening brief cards
        self.brief_box = QVBoxLayout()
        self.brief_box.setSpacing(6)
        self.left_layout.addLayout(self.brief_box)

        # Progress card with normal/daily split
        progress_card = QFrame(left_inner)
        progress_card.setObjectName("Card")
        pl = QVBoxLayout(progress_card)
        pl.setContentsMargins(14, 10, 14, 10)
        pl.setSpacing(6)
        prow = QHBoxLayout()
        prog_title = QLabel("Today's progress", progress_card)
        prog_title.setObjectName("SectionTitle")
        self.progress_lbl = QLabel("0 of 0 done (0 normal, 0 daily)", progress_card)
        self.progress_lbl.setObjectName("MutedLabel")
        prow.addWidget(prog_title)
        prow.addStretch(1)
        prow.addWidget(self.progress_lbl)
        pl.addLayout(prow)
        self.progress_bar = QProgressBar(progress_card)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setTextVisible(False)
        pl.addWidget(self.progress_bar)
        self.left_layout.addWidget(progress_card)

        # Quick add bar
        self.quick_add = QuickAddBar(left_inner)
        self.quick_add.previewRequested.connect(self.quickAddRequested.emit)
        self.left_layout.addWidget(self.quick_add)

        # Pending from before section
        self.pending_section = QWidget(left_inner)
        self.pending_layout = QVBoxLayout(self.pending_section)
        self.pending_layout.setContentsMargins(0, 0, 0, 0)
        self.pending_layout.setSpacing(6)
        self.left_layout.addWidget(self.pending_section)

        # Normal one-time schedule section
        sched_hdr = QLabel("Today's schedule", left_inner)
        sched_hdr.setObjectName("SectionTitle")
        self.left_layout.addWidget(sched_hdr)
        self.schedule_layout = QVBoxLayout()
        self.schedule_layout.setSpacing(6)
        self.left_layout.addLayout(self.schedule_layout)

        # Completed normal tasks today section
        self.comp_hdr = QLabel("Completed today", left_inner)
        self.comp_hdr.setObjectName("SectionTitle")
        self.left_layout.addWidget(self.comp_hdr)
        self.completed_layout = QVBoxLayout()
        self.completed_layout.setSpacing(6)
        self.left_layout.addLayout(self.completed_layout)

        # Separate Daily tasks section BELOW normal schedule (not mixed!)
        self.daily_hdr = QLabel("Daily tasks", left_inner)
        self.daily_hdr.setObjectName("SectionTitle")
        self.left_layout.addWidget(self.daily_hdr)
        self.daily_layout = QVBoxLayout()
        self.daily_layout.setSpacing(6)
        self.left_layout.addLayout(self.daily_layout)

        self.left_layout.addStretch(1)
        left_scroll.setWidget(left_inner)

        # RIGHT column: Calendar + clicked date work
        right_panel = QWidget(splitter)
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(4, 0, 0, 0)
        right_layout.setSpacing(10)

        self.calendar = MonthCalendarWidget(parent=right_panel)
        self.calendar.dateSelected.connect(self._on_date_selected)
        self.calendar.monthChanged.connect(self._on_month_changed)
        right_layout.addWidget(self.calendar)

        self.day_panel = DayWorkPanel(parent=right_panel)
        self.day_panel.addTaskOnDate.connect(self.addTaskOnDate.emit)
        self.day_panel.applyTemplateOnDate.connect(self.applyTemplateOnDate.emit)
        right_layout.addWidget(self.day_panel, 1)

        splitter.addWidget(left_scroll)
        splitter.addWidget(right_panel)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)

    def _on_date_selected(self, day_str: str) -> None:
        self.selected_date = day_str
        parts = [int(x) for x in day_str.split("-")]
        self.cal_year, self.cal_month = parts[0], parts[1]
        self.refresh(self.theme_name)

    def _on_month_changed(self, year: int, month: int) -> None:
        self.cal_year = year
        self.cal_month = month
        self.refresh(self.theme_name)

    def refresh(self, theme_name: str) -> None:
        self.theme_name = theme_name
        now_dt = now_local()
        today_d = now_dt.date()
        today_str = today_d.isoformat()
        tomorrow_str = (today_d + timedelta(days=1)).isoformat()

        ensure_in_app_briefs(self.db, self.settings_store.load(), now=now_dt)

        # 1. Waiting-choice reminders ("Next reminder when?" inline prompt)
        _clear_layout_widgets(self.waiting_box)
        for rem in self.db.list_waiting_choice_reminders():
            w = WaitingReminderCard(rem, theme_name=theme_name, parent=self)
            w.scheduleChoice.connect(self.reminderScheduleChoice.emit)
            w.doneClicked.connect(self.reminderDone.emit)
            self.waiting_box.addWidget(w)

        # 2. Morning & Evening briefs
        _clear_layout_widgets(self.brief_box)
        settings = self.settings_store.load()
        for kind, cfg_key in (("evening", "evening_brief"), ("morning", "morning_brief")):
            if settings.get(cfg_key, {}).get("on", True):
                brief = self.db.get_brief_for_date(kind, today_str)
                if brief:
                    bw = BriefCard(kind, brief["content"], parent=self)
                    bw.moveUnfinishedClicked.connect(self.moveUnfinishedTomorrow.emit)
                    self.brief_box.addWidget(bw)

        # 3. Pending from before
        _clear_layout_widgets(self.pending_layout)
        pending = self.db.get_pending_past_tasks(today_d)
        self.pending_section.setVisible(len(pending) > 0)
        if pending:
            phdr = QLabel(f"Pending from before ({len(pending)})", self.pending_section)
            phdr.setObjectName("SectionTitle")
            self.pending_layout.addWidget(phdr)
            for occ in pending:
                pcard = QFrame(self.pending_section)
                pcard.setObjectName("PendingCard")
                pl = QHBoxLayout(pcard)
                pl.setContentsMargins(12, 8, 12, 8)
                pl.setSpacing(8)
                time_info = format_time_12h(occ.task.start_time) if occ.task.start_time else "Anytime"
                info = QLabel(f"<b>{occ.task.title}</b> — from {occ.occurrence_date} ({time_info})", pcard)
                info.setWordWrap(True)
                pl.addWidget(info, 1)

                btn_today = QPushButton("Move to today", pcard)
                btn_today.clicked.connect(
                    lambda _=False, tid=occ.task.id: self.movePendingTo.emit(tid, today_str)
                )
                btn_tmrw = QPushButton("Move to tomorrow", pcard)
                btn_tmrw.clicked.connect(
                    lambda _=False, tid=occ.task.id: self.movePendingTo.emit(tid, tomorrow_str)
                )
                btn_del = QPushButton("Delete", pcard)
                btn_del.clicked.connect(
                    lambda _=False, tid=occ.task.id, d=occ.occurrence_date: self.deleteTask.emit(tid, d)
                )
                pl.addWidget(btn_today)
                pl.addWidget(btn_tmrw)
                pl.addWidget(btn_del)
                self.pending_layout.addWidget(pcard)

        # 4. Split Today's normal schedule vs Daily tasks
        _clear_layout_widgets(self.schedule_layout)
        _clear_layout_widgets(self.completed_layout)
        _clear_layout_widgets(self.daily_layout)

        all_today = [o for o in self.db.get_tasks_for_date(today_d) if not o.is_skipped]
        normal_all = [o for o in all_today if o.task.repeat_mode == REPEAT_ONCE]
        daily_all = [o for o in all_today if o.task.repeat_mode != REPEAT_ONCE]

        open_normal = [o for o in normal_all if o.is_open]
        done_normal = [o for o in normal_all if o.is_done]
        done_daily = [o for o in daily_all if o.is_done]

        normal_done_n = len(done_normal)
        daily_done_n = len(done_daily)
        total_done = normal_done_n + daily_done_n
        total_all = len(normal_all) + len(daily_all)

        self.progress_lbl.setText(
            f"{total_done} of {total_all} done ({normal_done_n} normal, {daily_done_n} daily)"
        )
        self.progress_bar.setValue(int(round((total_done / total_all) * 100)) if total_all else 0)

        if not normal_all and not daily_all:
            empty_card = QFrame(self)
            empty_card.setObjectName("Card")
            el = QHBoxLayout(empty_card)
            el.setContentsMargins(14, 12, 14, 12)
            msg = QLabel("Nothing scheduled for today yet. Use Quick add or '+ Add task' to plan your day.", empty_card)
            msg.setObjectName("MutedLabel")
            msg.setWordWrap(True)
            sample_btn = QPushButton("Load sample day", empty_card)
            sample_btn.clicked.connect(self.loadSampleDay.emit)
            el.addWidget(msg, 1)
            el.addWidget(sample_btn)
            self.schedule_layout.addWidget(empty_card)
        elif not open_normal:
            msg_txt = (
                "All normal tasks for today are completed!"
                if done_normal
                else "No normal one-time tasks for today."
            )
            lbl = QLabel(msg_txt, self)
            lbl.setObjectName("MutedLabel")
            self.schedule_layout.addWidget(lbl)
        else:
            for occ in open_normal:
                self.schedule_layout.addWidget(self._make_task_card(occ))

        self.comp_hdr.setVisible(len(done_normal) > 0)
        for occ in done_normal:
            self.completed_layout.addWidget(self._make_task_card(occ))

        # Separate Daily tasks section below normal schedule
        self.daily_hdr.setText(f"Daily tasks ({daily_done_n} of {len(daily_all)} done)")
        if not daily_all:
            empty_d = QLabel("No active daily/repeating tasks scheduled for today.", self)
            empty_d.setObjectName("MutedLabel")
            self.daily_layout.addWidget(empty_d)
        else:
            for occ in daily_all:
                self.daily_layout.addWidget(self._make_task_card(occ))

        # 5. Right calendar + selected date panel
        self.calendar.set_theme(theme_name)
        month_summary = self.db.get_month_summary(self.cal_year, self.cal_month)
        self.calendar.set_month_data(self.cal_year, self.cal_month, month_summary, self.selected_date)
        sel_occs = self.db.get_tasks_for_date(self.selected_date)
        self.day_panel.render_day(
            self.selected_date,
            sel_occs,
            theme_name=theme_name,
            on_toggle=self.toggleTaskDone.emit,
            on_edit=self.editTask.emit,
            on_delete=self.deleteTask.emit,
            on_skip=self.skipTask.emit,
        )

    def _make_task_card(self, occ: TaskOccurrence) -> TaskRowCard:
        card = TaskRowCard(occ, theme_name=self.theme_name, parent=self)
        card.toggleDone.connect(self.toggleTaskDone.emit)
        card.editRequested.connect(self.editTask.emit)
        card.deleteRequested.connect(self.deleteTask.emit)
        card.skipRequested.connect(self.skipTask.emit)
        return card


class CalendarPage(QWidget):
    """Dedicated Month Calendar + selected date work panel (normal & daily separated)."""

    addTaskOnDate = Signal(str)
    editTask = Signal(int)
    deleteTask = Signal(int, str)
    skipTask = Signal(int, str)
    toggleTaskDone = Signal(int, str, bool)
    applyTemplateOnDate = Signal(str)

    def __init__(self, db: Database, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self.theme_name = "light"
        t = today_local()
        self.cal_year = t.year
        self.cal_month = t.month
        self.selected_date = t.isoformat()

        root = QHBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(12)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        root.addWidget(splitter)

        self.calendar = MonthCalendarWidget(parent=splitter)
        self.calendar.dateSelected.connect(self._on_date_selected)
        self.calendar.monthChanged.connect(self._on_month_changed)

        self.day_panel = DayWorkPanel(parent=splitter)
        self.day_panel.addTaskOnDate.connect(self.addTaskOnDate.emit)
        self.day_panel.applyTemplateOnDate.connect(self.applyTemplateOnDate.emit)

        splitter.addWidget(self.calendar)
        splitter.addWidget(self.day_panel)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)

    def _on_date_selected(self, day_str: str) -> None:
        self.selected_date = day_str
        parts = [int(x) for x in day_str.split("-")]
        self.cal_year, self.cal_month = parts[0], parts[1]
        self.refresh(self.theme_name)

    def _on_month_changed(self, year: int, month: int) -> None:
        self.cal_year = year
        self.cal_month = month
        self.refresh(self.theme_name)

    def refresh(self, theme_name: str) -> None:
        self.theme_name = theme_name
        self.calendar.set_theme(theme_name)
        summary = self.db.get_month_summary(self.cal_year, self.cal_month)
        self.calendar.set_month_data(self.cal_year, self.cal_month, summary, self.selected_date)
        occs = self.db.get_tasks_for_date(self.selected_date)
        self.day_panel.render_day(
            self.selected_date,
            occs,
            theme_name=theme_name,
            on_toggle=self.toggleTaskDone.emit,
            on_edit=self.editTask.emit,
            on_delete=self.deleteTask.emit,
            on_skip=self.skipTask.emit,
        )


class DailyTasksPage(QWidget):
    """Dedicated Daily Tasks tab: repeating tasks ONLY (daily/weekdays/weekly), pause/resume, status & templates."""

    addDailyTask = Signal()
    editTask = Signal(int)
    deleteSeries = Signal(int)
    togglePaused = Signal(int, bool)
    toggleDoneToday = Signal(int, str, bool)
    dataChanged = Signal()

    def __init__(self, db: Database, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self.theme_name = "light"

        root = QHBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(12)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        root.addWidget(splitter)

        # Left: Repeating tasks ONLY
        left_frame = QFrame(splitter)
        left_frame.setObjectName("Card")
        ll = QVBoxLayout(left_frame)
        ll.setContentsMargins(12, 12, 12, 12)
        ll.setSpacing(8)

        lhdr = QHBoxLayout()
        ltitle = QLabel("Daily Tasks (Repeating)", left_frame)
        ltitle.setObjectName("SectionTitle")
        add_btn = QPushButton("+ Add daily task", left_frame)
        add_btn.setObjectName("PrimaryBtn")
        add_btn.clicked.connect(self.addDailyTask.emit)
        lhdr.addWidget(ltitle, 1)
        lhdr.addWidget(add_btn)
        ll.addLayout(lhdr)

        lscroll = QScrollArea(left_frame)
        lscroll.setWidgetResizable(True)
        self.routines_container = QWidget(lscroll)
        self.routines_layout = QVBoxLayout(self.routines_container)
        self.routines_layout.setContentsMargins(0, 0, 0, 0)
        self.routines_layout.setSpacing(8)
        self.routines_layout.addStretch(1)
        lscroll.setWidget(self.routines_container)
        ll.addWidget(lscroll, 1)

        # Right: Routine Templates
        right_frame = QFrame(splitter)
        right_frame.setObjectName("Card")
        rl = QVBoxLayout(right_frame)
        rl.setContentsMargins(12, 12, 12, 12)
        rl.setSpacing(8)

        rhdr = QHBoxLayout()
        rtitle = QLabel("Routine Templates", right_frame)
        rtitle.setObjectName("SectionTitle")
        save_today_btn = QPushButton("Save today as template", right_frame)
        save_today_btn.clicked.connect(self._save_today_as_template)
        new_tmpl_btn = QPushButton("+ New template", right_frame)
        new_tmpl_btn.setObjectName("PrimaryBtn")
        new_tmpl_btn.clicked.connect(self._new_template)
        rhdr.addWidget(rtitle, 1)
        rhdr.addWidget(save_today_btn)
        rhdr.addWidget(new_tmpl_btn)
        rl.addLayout(rhdr)

        rscroll = QScrollArea(right_frame)
        rscroll.setWidgetResizable(True)
        self.tmpls_container = QWidget(rscroll)
        self.tmpls_layout = QVBoxLayout(self.tmpls_container)
        self.tmpls_layout.setContentsMargins(0, 0, 0, 0)
        self.tmpls_layout.setSpacing(8)
        self.tmpls_layout.addStretch(1)
        rscroll.setWidget(self.tmpls_container)
        rl.addWidget(rscroll, 1)

        splitter.addWidget(left_frame)
        splitter.addWidget(right_frame)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)

    def refresh(self, theme_name: str) -> None:
        self.theme_name = theme_name
        c = DARK_THEME if theme_name == "dark" else LIGHT_THEME
        today_d = today_local()
        today_str = today_d.isoformat()

        _clear_layout_widgets(self.routines_layout, keep_tail=1)
        overview = self.db.get_daily_tasks_overview(today_d)
        if not overview:
            lbl = QLabel(
                "No repeating tasks yet. Normal one-time tasks stay on Today and never appear here.",
                self.routines_container,
            )
            lbl.setObjectName("MutedLabel")
            lbl.setWordWrap(True)
            self.routines_layout.insertWidget(0, lbl)
        else:
            for idx, item in enumerate(overview):
                task: TaskRecord = item["task"]
                scheduled_today: bool = item["scheduled_today"]
                today_status: str = item["today_status"]
                is_done_today: bool = item["is_done_today"]
                next_occ: str | None = item["next_occurrence"]

                card = QFrame(self.routines_container)
                card.setObjectName("TaskCard")
                cl = QHBoxLayout(card)
                cl.setContentsMargins(12, 10, 12, 10)
                cl.setSpacing(10)

                cb = QCheckBox(card)
                cb.setChecked(is_done_today)
                cb.setEnabled(scheduled_today and not task.is_paused)
                cb.setToolTip(
                    "Mark today's occurrence Done / Pending"
                    if scheduled_today and not task.is_paused
                    else f"Status: {today_status}"
                )
                cb.setStyleSheet(
                    f"""
                    QCheckBox::indicator {{
                        width: 22px;
                        height: 22px;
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
                cb.toggled.connect(
                    lambda checked, tid=task.id, d=today_str: self.toggleDoneToday.emit(tid, d, checked)
                )
                cl.addWidget(cb, 0, Qt.AlignmentFlag.AlignTop)

                info = QVBoxLayout()
                info.setSpacing(3)
                top_row = QHBoxLayout()
                t_lbl = QLabel(f"<b>{task.title}</b>", card)
                if is_done_today:
                    t_lbl.setStyleSheet(f"color:{c['text_muted']}; text-decoration: line-through;")
                top_row.addWidget(t_lbl, 1)

                # Today's status badge
                if today_status == "Done":
                    st_bg, st_fg = c["success_soft"], c["success"]
                elif today_status == "Paused":
                    st_bg, st_fg = c["warning_soft"], c["warning"]
                elif today_status == "Pending":
                    st_bg, st_fg = c["accent_soft"], c["accent"]
                else:
                    st_bg, st_fg = c["surface_alt"], c["text_muted"]
                st_badge = QLabel(f"Today: {today_status}", card)
                st_badge.setStyleSheet(
                    f"background:{st_bg}; color:{st_fg}; padding:2px 8px; border-radius:6px; font-weight:700; font-size:11px;"
                )
                top_row.addWidget(st_badge)
                info.addLayout(top_row)

                time_s = format_time_12h(task.start_time) if task.start_time else "Anytime"
                rep_s = REPEAT_LABELS.get(task.repeat_mode, task.repeat_mode)
                rem_s = _format_task_reminder_summary(task)
                next_s = next_occ if next_occ else "Paused"
                sub = QLabel(
                    f"{time_s} · {rep_s} · {rem_s} · Next: {next_s}",
                    card,
                )
                sub.setObjectName("MutedLabel")
                sub.setWordWrap(True)
                info.addWidget(sub)
                cl.addLayout(info, 1)

                edit_b = QPushButton("Edit", card)
                edit_b.clicked.connect(lambda _=False, tid=task.id: self.editTask.emit(tid))

                pause_b = QPushButton("Resume" if task.is_paused else "Pause", card)
                pause_b.clicked.connect(
                    lambda _=False, tid=task.id, p=(not task.is_paused): self.togglePaused.emit(tid, p)
                )

                del_b = QPushButton("Delete", card)
                del_b.clicked.connect(lambda _=False, tid=task.id: self.deleteSeries.emit(tid))

                cl.addWidget(edit_b)
                cl.addWidget(pause_b)
                cl.addWidget(del_b)
                self.routines_layout.insertWidget(idx, card)

        # Templates list
        _clear_layout_widgets(self.tmpls_layout, keep_tail=1)
        templates = self.db.list_templates()
        if not templates:
            lbl = QLabel(
                "No routine templates yet. Save a Workday, Holiday, or Custom set of tasks to apply in one tap.",
                self.tmpls_container,
            )
            lbl.setObjectName("MutedLabel")
            lbl.setWordWrap(True)
            self.tmpls_layout.insertWidget(0, lbl)
        else:
            for idx, tmpl in enumerate(templates):
                card = QFrame(self.tmpls_container)
                card.setObjectName("TaskCard")
                cl = QVBoxLayout(card)
                cl.setContentsMargins(10, 8, 10, 8)
                top = QHBoxLayout()
                title = QLabel(f"<b>{tmpl['name']}</b> ({tmpl['category']})", card)
                top.addWidget(title, 1)

                apply_btn = QPushButton("Apply...", card)
                apply_btn.setObjectName("PrimaryBtn")
                apply_btn.clicked.connect(lambda _=False, t=tmpl: self._apply_template(t["id"]))
                edit_btn = QPushButton("Edit", card)
                edit_btn.clicked.connect(lambda _=False, t=tmpl: self._edit_template(t))
                del_btn = QPushButton("Delete", card)
                del_btn.clicked.connect(lambda _=False, t=tmpl: self._delete_template(t))
                top.addWidget(apply_btn)
                top.addWidget(edit_btn)
                top.addWidget(del_btn)
                cl.addLayout(top)

                preview_items = [
                    f"{i.get('title')} ({i.get('start_time') or 'Anytime'})"
                    for i in tmpl["items"][:5]
                ]
                extra = f" (+{len(tmpl['items']) - 5} more)" if len(tmpl["items"]) > 5 else ""
                sub = QLabel(f"{len(tmpl['items'])} task(s): " + ", ".join(preview_items) + extra, card)
                sub.setObjectName("MutedLabel")
                sub.setWordWrap(True)
                cl.addWidget(sub)
                self.tmpls_layout.insertWidget(idx, card)

    def _new_template(self) -> None:
        dlg = TemplateEditorDialog(parent=self)
        if dlg.exec() == TemplateEditorDialog.DialogCode.Accepted:
            self.db.save_template(
                name=dlg.name_edit.text().strip(),
                category=dlg.cat_combo.currentData(),
                items=dlg.items,
            )
            self.refresh(self.theme_name)

    def _save_today_as_template(self) -> None:
        today_occs = [o for o in self.db.get_tasks_for_date(today_local()) if not o.is_skipped]
        if not today_occs:
            QMessageBox.information(self, "No Tasks Today", "Today has no tasks to save as a template.")
            return
        seed = [
            {
                "title": o.task.title,
                "notes": o.task.notes,
                "start_time": o.task.start_time,
                "priority": o.task.priority,
                "important": o.task.important,
                "task_type": o.task.task_type,
                "call_person": o.task.call_person,
                "call_phone": o.task.call_phone,
                "repeat_mode": o.task.repeat_mode,
                "reminder_mode": o.task.reminder_mode,
                "custom_minutes": o.task.custom_minutes,
                "reminder_behavior": o.task.reminder_behavior,
            }
            for o in today_occs
        ]
        dlg = TemplateEditorDialog(seed_items=seed, parent=self)
        if dlg.exec() == TemplateEditorDialog.DialogCode.Accepted:
            self.db.save_template(
                name=dlg.name_edit.text().strip(),
                category=dlg.cat_combo.currentData(),
                items=dlg.items,
            )
            self.refresh(self.theme_name)

    def _edit_template(self, tmpl: dict) -> None:
        dlg = TemplateEditorDialog(existing=tmpl, parent=self)
        if dlg.exec() == TemplateEditorDialog.DialogCode.Accepted:
            self.db.save_template(
                name=dlg.name_edit.text().strip(),
                category=dlg.cat_combo.currentData(),
                items=dlg.items,
                template_id=tmpl["id"],
            )
            self.refresh(self.theme_name)

    def _delete_template(self, tmpl: dict) -> None:
        ans = QMessageBox.question(
            self,
            "Delete Template",
            f"Delete routine template '{tmpl['name']}'? Existing tasks already created from it will remain.",
        )
        if ans == QMessageBox.StandardButton.Yes:
            self.db.delete_template(tmpl["id"])
            self.refresh(self.theme_name)

    def _apply_template(self, template_id: int) -> None:
        dlg = ApplyTemplateDialog(self.db, default_date=today_local().isoformat(), parent=self)
        idx = dlg.tmpl_combo.findData(template_id)
        if idx >= 0:
            dlg.tmpl_combo.setCurrentIndex(idx)
        if dlg.exec() == ApplyTemplateDialog.DialogCode.Accepted:
            tid, target_date, weekdays_mode = dlg.selected_options()
            res = self.db.apply_template(tid, target_date=target_date, weekdays_mode=weekdays_mode)
            self.dataChanged.emit()
            msg = f"Applied '{res.template_name}' ({target_date}): added {len(res.created_titles)} task(s)."
            if res.skipped_titles:
                msg += (
                    f"\n\nSkipped {len(res.skipped_titles)} duplicate(s):\n• "
                    + "\n• ".join(res.skipped_titles)
                )
            QMessageBox.information(self, "Template Applied", msg)


class RemindersPage(QWidget):
    """Dedicated Reminders tab sorted by next reminder time, with + Add reminder and A/B controls."""

    addReminderClicked = Signal()
    editReminderClicked = Signal(int)
    deleteReminderClicked = Signal(int)
    scheduleChoiceClicked = Signal(int, str)
    doneClicked = Signal(int)

    def __init__(self, db: Database, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self.theme_name = "light"

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        hdr = QHBoxLayout()
        title = QLabel("Reminders", self)
        title.setObjectName("SectionTitle")
        self.summary_lbl = QLabel("", self)
        self.summary_lbl.setObjectName("MutedLabel")

        self.show_done_cb = QCheckBox("Show finished", self)
        self.show_done_cb.toggled.connect(lambda: self.refresh(self.theme_name))

        add_btn = QPushButton("+ Add reminder", self)
        add_btn.setObjectName("PrimaryBtn")
        add_btn.clicked.connect(self.addReminderClicked.emit)

        hdr.addWidget(title)
        hdr.addWidget(self.summary_lbl, 1)
        hdr.addWidget(self.show_done_cb)
        hdr.addWidget(add_btn)
        root.addLayout(hdr)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        self.container = QWidget(scroll)
        self.list_layout = QVBoxLayout(self.container)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(8)
        self.list_layout.addStretch(1)
        scroll.setWidget(self.container)
        root.addWidget(scroll, 1)

    def refresh(self, theme_name: str) -> None:
        self.theme_name = theme_name
        self.db.ensure_upcoming_task_reminders(now=now_local())
        active = self.db.list_active_reminders()
        waiting_cnt = sum(1 for r in active if r.status == "waiting_choice")
        self.summary_lbl.setText(
            f"{len(active)} active"
            + (f" · {waiting_cnt} waiting for next-reminder choice" if waiting_cnt else "")
        )

        _clear_layout_widgets(self.list_layout, keep_tail=1)
        insert_idx = 0

        if not active:
            empty = QLabel(
                "No active reminders. Click '+ Add reminder' to create a one-time or ask-next reminder.",
                self.container,
            )
            empty.setObjectName("MutedLabel")
            empty.setWordWrap(True)
            self.list_layout.insertWidget(insert_idx, empty)
            insert_idx += 1
        else:
            for rem in active:
                card = ReminderRowCard(rem, theme_name=theme_name, parent=self.container)
                card.scheduleChoice.connect(self.scheduleChoiceClicked.emit)
                card.doneClicked.connect(self.doneClicked.emit)
                card.editClicked.connect(self.editReminderClicked.emit)
                card.deleteClicked.connect(self.deleteReminderClicked.emit)
                self.list_layout.insertWidget(insert_idx, card)
                insert_idx += 1

        if self.show_done_cb.isChecked():
            finished = self.db.list_completed_reminders()
            if finished:
                fhdr = QLabel(f"Done / Fired one-time ({len(finished)})", self.container)
                fhdr.setObjectName("SectionTitle")
                self.list_layout.insertWidget(insert_idx, fhdr)
                insert_idx += 1
                for rem in finished[:50]:
                    card = ReminderRowCard(rem, theme_name=theme_name, parent=self.container)
                    card.editClicked.connect(self.editReminderClicked.emit)
                    card.deleteClicked.connect(self.deleteReminderClicked.emit)
                    self.list_layout.insertWidget(insert_idx, card)
                    insert_idx += 1


class CompletedPage(QWidget):
    """Searchable completed tasks + finished one-time/done reminders + Backup."""

    undoComplete = Signal(int, str)

    def __init__(self, db: Database, settings_store: SettingsStore, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self.settings_store = settings_store
        self.theme_name = "light"

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        top = QHBoxLayout()
        self.search_edit = QLineEdit(self)
        self.search_edit.setPlaceholderText("Search completed tasks & reminders by title, person, or YYYY-MM-DD...")
        self.search_edit.textChanged.connect(lambda: self.refresh(self.theme_name))

        self.range_combo = QComboBox(self)
        self.range_combo.addItem("All dates", "all")
        self.range_combo.addItem("Today", "today")
        self.range_combo.addItem("Last 7 days", "7d")
        self.range_combo.addItem("Last 30 days", "30d")
        self.range_combo.currentIndexChanged.connect(lambda: self.refresh(self.theme_name))

        backup_btn = QPushButton("Backup...", self)
        backup_btn.setObjectName("PrimaryBtn")
        backup_btn.setToolTip("Copy SQLite DB & export JSON to a chosen folder (restore is out of scope for v1)")
        backup_btn.clicked.connect(self._backup)

        top.addWidget(self.search_edit, 1)
        top.addWidget(self.range_combo)
        top.addWidget(backup_btn)
        root.addLayout(top)

        self.count_lbl = QLabel("", self)
        self.count_lbl.setObjectName("MutedLabel")
        root.addWidget(self.count_lbl)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        self.container = QWidget(scroll)
        self.list_layout = QVBoxLayout(self.container)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(8)
        self.list_layout.addStretch(1)
        scroll.setWidget(self.container)
        root.addWidget(scroll, 1)

    def refresh(self, theme_name: str) -> None:
        self.theme_name = theme_name
        mode = self.range_combo.currentData()
        today_d = today_local()
        from_date = None
        if mode == "today":
            from_date = today_d
        elif mode == "7d":
            from_date = today_d - timedelta(days=6)
        elif mode == "30d":
            from_date = today_d - timedelta(days=29)

        search = self.search_edit.text()
        items = self.db.get_completed_history(search=search, from_date=from_date)
        comp_rems = self.db.list_completed_reminders(search=search, from_date=from_date)

        self.count_lbl.setText(
            f"{len(items)} completed task(s) · {len(comp_rems)} finished/one-time reminder(s)"
        )

        _clear_layout_widgets(self.list_layout, keep_tail=1)
        if not items and not comp_rems:
            empty = QLabel("No completed items match the current filter.", self.container)
            empty.setObjectName("MutedLabel")
            self.list_layout.insertWidget(0, empty)
            return

        insert_idx = 0
        if items:
            current_date = None
            for occ in items:
                if occ.occurrence_date != current_date:
                    current_date = occ.occurrence_date
                    dhdr = QLabel(format_date_header(current_date), self.container)
                    dhdr.setObjectName("SectionTitle")
                    self.list_layout.insertWidget(insert_idx, dhdr)
                    insert_idx += 1

                card = QFrame(self.container)
                card.setObjectName("TaskCard")
                cl = QHBoxLayout(card)
                cl.setContentsMargins(12, 8, 12, 8)
                info = QVBoxLayout()
                title = QLabel(f"✓ {occ.task.title}", card)
                title.setStyleSheet("text-decoration: line-through;")
                comp_dt = parse_iso_local(occ.completed_at)
                comp_txt = comp_dt.strftime("%I:%M %p").lstrip("0") if comp_dt else ""
                rep_tag = f" · {REPEAT_LABELS.get(occ.task.repeat_mode, occ.task.repeat_mode)}" if occ.task.repeat_mode != REPEAT_ONCE else ""
                meta = QLabel(
                    f"{occ.task.task_type}{rep_tag}"
                    + (f" · Completed {comp_txt}" if comp_txt else "")
                    + (f" · {occ.task.notes}" if occ.task.notes else ""),
                    card,
                )
                meta.setObjectName("MutedLabel")
                meta.setWordWrap(True)
                info.addWidget(title)
                info.addWidget(meta)
                cl.addLayout(info, 1)

                undo_btn = QPushButton("Reopen", card)
                undo_btn.clicked.connect(
                    lambda _=False, tid=occ.task.id, d=occ.occurrence_date: self.undoComplete.emit(tid, d)
                )
                cl.addWidget(undo_btn)
                self.list_layout.insertWidget(insert_idx, card)
                insert_idx += 1

        if comp_rems:
            rhdr = QLabel("Completed & One-Time Fired Reminders", self.container)
            rhdr.setObjectName("SectionTitle")
            self.list_layout.insertWidget(insert_idx, rhdr)
            insert_idx += 1
            for rem in comp_rems:
                card = QFrame(self.container)
                card.setObjectName("TaskCard")
                cl = QHBoxLayout(card)
                cl.setContentsMargins(12, 8, 12, 8)
                info = QVBoxLayout()
                t_lbl = QLabel(f"🔔 {rem.title}", card)
                fired_dt = parse_iso_local(rem.last_fired_at or rem.completed_at or rem.fire_at)
                fired_txt = fired_dt.strftime("%Y-%m-%d %I:%M %p").lstrip("0") if fired_dt else rem.fire_at
                beh_lbl = REMINDER_BEHAVIOR_LABELS.get(rem.behavior, rem.behavior)
                st_lbl = "Removed after one-time popup" if rem.status == "removed" else "Done"
                call_txt = f" · Call {rem.call_person}" if rem.call_person else ""
                meta = QLabel(f"{beh_lbl} · {st_lbl} · {fired_txt}{call_txt}", card)
                meta.setObjectName("MutedLabel")
                info.addWidget(t_lbl)
                info.addWidget(meta)
                cl.addLayout(info, 1)
                self.list_layout.insertWidget(insert_idx, card)
                insert_idx += 1

    def _backup(self) -> None:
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
