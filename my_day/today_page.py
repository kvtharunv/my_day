"""Today page: progress, schedule, pending carry-over, completed today."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from PySide6.QtWidgets import (QHBoxLayout, QLabel, QMessageBox, QProgressBar,
                               QPushButton, QVBoxLayout, QWidget)

from .db import Database, local_now, now_str, parse_date, today_str
from .quick_add_dialog import QuickAddDialog
from .reminders import run_checker
from .task_dialog import TaskDialog
from .widgets import AccentButton, PlainButton, ReminderCard, section_label, TaskRow


class TodayPage(QWidget):
    def __init__(self, db: Database, parent=None):
        super().__init__(parent)
        self.db = db
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(10)

        head = QHBoxLayout()
        self.page_title = QLabel("Today")
        f = self.page_title.font(); f.setPointSize(17); f.setBold(True)
        self.page_title.setFont(f)
        head.addWidget(self.page_title)
        head.addStretch()
        self.sample_btn = QPushButton("Load sample day")
        self.sample_btn.setFixedSize(110, 30)
        self.sample_btn.clicked.connect(self._load_sample)
        head.addWidget(self.sample_btn)
        self.add_btn = QPushButton("+ Add task")
        self.add_btn.setObjectName("AccentButton")
        self.add_btn.setFixedSize(110, 34)
        head.addWidget(self.add_btn)
        self.refresh_btn = QPushButton("Check reminders now")
        self.refresh_btn.setFixedSize(150, 30)
        self.refresh_btn.clicked.connect(self._check_reminders)
        head.addWidget(self.refresh_btn)
        lay.addLayout(head)

        self.date_label = QLabel()
        df = self.date_label.font(); df.setPointSize(13); df.setBold(True)
        self.date_label.setFont(df)
        lay.addWidget(self.date_label)

        self.progress_label = QLabel()
        lay.addWidget(self.progress_label)
        self.progress = QProgressBar()
        self.progress.setMinimumHeight(20)
        lay.addWidget(self.progress)

        # Reminders due now
        self.due_label = section_label("Reminders due now")
        self.due_label.hide()
        lay.addWidget(self.due_label)
        self.due_container = QVBoxLayout()
        self.due_container.setSpacing(6)
        lay.addLayout(self.due_container)

        # Today's schedule
        self.sched_label = section_label("Today's schedule")
        lay.addWidget(self.sched_label)
        self.schedule_container = QVBoxLayout()
        self.schedule_container.setSpacing(4)
        lay.addLayout(self.schedule_container)

        # Pending from before
        self.pend_label = section_label("Pending from before")
        self.pend_label.hide()
        lay.addWidget(self.pend_label)
        self.pend_container = QVBoxLayout()
        self.pend_container.setSpacing(4)
        lay.addLayout(self.pend_container)

        # Completed today
        self.comp_label = section_label("Completed today")
        lay.addWidget(self.comp_label)
        self.comp_container = QVBoxLayout()
        self.comp_container.setSpacing(4)
        lay.addLayout(self.comp_container)

        lay.addStretch()
        self.refresh()

    # ---------------------------------------------------------------- refresh
    def refresh(self):
        for container in (self.schedule_container, self.pend_container,
                          self.comp_container, self.due_container):
            self._clear_layout(container)

        today = local_now().date()
        self.date_label.setText(f"{today_str()} · {today.strftime('%A')}")

        # Progress
        tasks_today = self.db.tasks_for_date(today, include_done=True)
        done = [t for t in tasks_today if t["instance_status"] == "done"]
        total = len(tasks_today)
        self.progress_label.setText(
            f"Today's progress: {len(done)} of {total} completed")
        self.progress.setMaximum(max(total, 1))
        self.progress.setValue(len(done))

        # Reminders due now (unfired reminder rows for today not yet done)
        due_rows = []
        for task in self.db.all_tasks():
            if self.db.instance_status(task["id"], today) in (None, "done", "skipped"):
                continue
            rows = self.db.conn.execute(
                "SELECT * FROM reminder_schedule WHERE task_id=? AND occurrence_date=? "
                "AND fired = 0 AND fire_at <= ? ORDER BY fire_at",
                (task["id"], today.isoformat(), now_str())).fetchall()
            for row in rows:
                due_rows.append((task, dict(row)))
        if due_rows:
            self.due_label.show()
            for task, sched in due_rows:
                card = ReminderCard(task, today)
                card.done_requested.connect(self._mark_done)
                card.snooze_requested.connect(self._snooze)
                self.due_container.addWidget(card)
        else:
            self.due_label.hide()

        # Today's schedule, sorted by time
        for task in self.db.tasks_for_date(today):
            row = TaskRow(task, task["instance_status"], today)
            row.toggled.connect(self._on_toggle)
            row.edit_requested.connect(self._edit)
            row.delete_requested.connect(self._delete_task)
            self.schedule_container.addWidget(row)

        # Pending from before (with explicit move/delete choice)
        pending = self.db.overdue_pending()
        if pending:
            self.pend_label.show()
            for task in pending:
                od = task.get("occurrence_date") or today
                row = TaskRow(task, task["instance_status"], od)
                row.toggled.connect(self._on_toggle)
                row.edit_requested.connect(self._edit)
                row.delete_requested.connect(self._delete_task)
                self.pend_container.addWidget(row)
                act = QHBoxLayout()
                act.addSpacing(44)
                b_today = QPushButton("Move to today")
                b_tomorrow = QPushButton("Move to tomorrow")
                b_delete = QPushButton("Delete")
                for b in (b_today, b_tomorrow, b_delete):
                    b.setObjectName("PlainButton")
                    b.setFixedSize(105, 26)
                b_today.clicked.connect(
                    lambda _, t=task, od=od: self._move_occurrence(t, od, today))
                b_tomorrow.clicked.connect(
                    lambda _, t=task, od=od:
                    self._move_occurrence(t, od, today + timedelta(days=1)))
                b_delete.clicked.connect(lambda _, t=task: self._delete_task(t["id"]))
                act.addWidget(b_today); act.addWidget(b_tomorrow); act.addWidget(b_delete)
                act.addStretch()
                self.pend_container.addLayout(act)
        else:
            self.pend_label.hide()

        # Completed today (struck through, read-only)
        for comp in self.db.completed_today():
            row = TaskRow(dict(comp), "done", today)
            row.checkbox.setEnabled(False)
            row.edit_btn.setEnabled(False)
            row.del_btn.setEnabled(False)
            self.comp_container.addWidget(row)

    # ---------------------------------------------------------------- actions
    def _on_toggle(self, task_id: int, d: date, new_status: str):
        completed_at = (datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                        if new_status == "done" else None)
        self.db.set_instance(task_id, d, new_status, completed_at)
        self.refresh()

    def _move_occurrence(self, task: dict, from_date: date, to_date: date):
        """User's explicit choice: carry an unfinished occurrence forward."""
        self.db.set_instance(task["id"], from_date, "skipped")
        existing = self.db.instance_status(task["id"], to_date)
        if existing in (None, "pending"):
            self.db.set_instance(task["id"], to_date, "pending")
        self.refresh()

    def _mark_done(self, task_id: int, d: date):
        self.db.set_instance(task_id, d, "done",
                             datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        self.db.delete_schedules_for_instance(task_id, d)
        self.refresh()

    def _snooze(self, task_id: int, d: date, minutes: int):
        from .reminders import local_now
        from .db import reminder_fire_at
        now = local_now()
        task = self.db.get_task(task_id)
        if minutes == -1:  # tomorrow: same clock time as the original reminder
            fire_dt = reminder_fire_at(d + timedelta(days=1),
                                       task["start_time"] if task else None,
                                       task["reminder_mode"] if task else "none",
                                       task["custom_minutes"] if task else 0)
        else:
            fire_dt = now + timedelta(minutes=minutes)
        fire = fire_dt.strftime("%Y-%m-%d %H:%M:%S")
        self.db.set_instance(task_id, d, "pending")
        self.db.delete_schedules_for_instance(task_id, d, keep_kind="snooze")
        self.db.insert_schedule(task_id, d, fire, kind="snooze")
        self.refresh()

    def _edit(self, task: dict):
        dlg = TaskDialog(self.db, task, self)
        if dlg.exec():
            self.refresh()

    def _delete_task(self, task_id: int):
        task = self.db.get_task(task_id)
        if not task:
            return
        if QMessageBox.question(
                self, "Delete task",
                f'Delete "{task["title"]}"? This cannot be undone.',
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self.db.delete_task(task_id)
        self.refresh()

    def _load_sample(self):
        from PySide6.QtWidgets import QMessageBox
        if QMessageBox.question(
                self, "Load sample day",
                "Add sample tasks (meeting, call, gym, errand) to "
                "today/tomorrow? You can edit or delete them anytime.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        today = local_now().date()
        tom = today + timedelta(days=1)
        samples = [
            ("Team meeting", today, "10:00", "Meeting", "normal", 0, "", "",
             "once", "none", 0),
            ("Call Sam", today, "15:00", "Call", "high", 1, "Sam",
             "+1 555-0100", "once", "10min", 0),
            ("Gym", today, "07:00", "Task", "normal", 0, "", "",
             "daily", "none", 0),
            ("Buy milk", tom, "18:30", "Task", "low", 0, "", "",
             "once", "none", 0),
        ]
        for title, d, st, typ, prio, imp, cp, cph, rep, rem, cm in samples:
            self.db.add_task({
                "title": title, "notes": "Sample task - edit or delete me",
                "due_date": d.isoformat(), "start_time": st,
                "priority": prio, "important": imp, "task_type": typ,
                "call_person": cp, "call_phone": cph, "repeat_mode": rep,
                "reminder_mode": rem, "custom_minutes": cm})
        self.refresh()

    def _check_reminders(self):
        run_checker()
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
                    TodayPage._clear_layout(sub)
