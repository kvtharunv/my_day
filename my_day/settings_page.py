"""Settings page: notifications, briefs, history, backup, templates."""
from __future__ import annotations

import json
import shutil
from datetime import date, datetime, timedelta

from PySide6.QtCore import QTime
from PySide6.QtWidgets import (QComboBox, QDateEdit, QDialog,
                               QDialogButtonBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QLabel, QMessageBox, QPushButton,
                               QTimeEdit, QVBoxLayout, QWidget)

from . import notify
from .constants import (ACCENT, EVENING_BRIEF_DEFAULT, MORNING_BRIEF_DEFAULT)
from .db import Database, local_now, today_str
from .reminders import run_checker
from .templates import (apply_template, apply_to_weekdays, delete_template,
                        template_tasks_json)
from .widgets import AccentButton, PlainButton, section_label


class SettingsPage(QWidget):
    def __init__(self, db: Database, parent=None):
        super().__init__(parent)
        self.db = db
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(12)

        # ---- Notifications
        lay.addWidget(section_label("Fedora screen notifications"))
        notif_lay = QHBoxLayout()
        self.notify_switch = QPushButton()
        self.notify_switch.setCheckable(True)
        self.notify_switch.setFixedSize(70, 34)
        self.notify_switch.setObjectName("NotifySwitch")
        self.notify_switch.clicked.connect(self._toggle_notifications)
        self.notify_state = QLabel("ON")
        ns = self.notify_state.font(); ns.setBold(True); ns.setPointSize(12)
        self.notify_state.setFont(ns)
        notif_lay.addWidget(self.notify_switch)
        notif_lay.addWidget(self.notify_state)
        notif_lay.addStretch()
        lay.addLayout(notif_lay)

        self.test_btn = QPushButton("Test notification")
        self.test_btn.setObjectName("AccentButton")
        self.test_btn.clicked.connect(self._test_notification)
        lay.addWidget(self.test_btn)

        lay.addWidget(QLabel(
            "Popups come from notify-send and work with the app window closed. "
            "The reminder checker runs headless once a minute via a systemd "
            "--user timer (see install-systemd.sh)."))

        # ---- Briefs
        lay.addWidget(section_label("Morning / evening briefs"))
        brief_lay = QHBoxLayout()
        settings = self.db.load_settings()
        for kind, label, default in (("morning", "Morning brief", MORNING_BRIEF_DEFAULT),
                                     ("evening", "Evening brief", EVENING_BRIEF_DEFAULT)):
            col = QVBoxLayout()
            cfg = settings.get(f"{kind}_brief", {}) or {}
            cb = QPushButton(f"{label} ON" if cfg.get("on") else f"{label} OFF")
            cb.setCheckable(True)
            cb.setChecked(bool(cfg.get("on", kind == "morning")))
            cb.setObjectName("BriefToggle")
            time_edit = QTimeEdit()
            time_edit.setDisplayFormat("HH:mm")
            hh, mm = str(cfg.get("time", default)).split(":")
            time_edit.setTime(QTime(int(hh), int(mm)))
            cb.toggled.connect(lambda checked, k=kind: self._toggle_brief(k, checked))
            time_edit.timeChanged.connect(lambda t, k=kind: self._brief_time(k, t.toString("HH:mm")))
            col.addWidget(cb)
            col.addWidget(time_edit)
            setattr(self, f"{kind}_brief_btn", cb)
            setattr(self, f"{kind}_brief_time", time_edit)
            brief_lay.addLayout(col)
        brief_lay.addStretch()
        lay.addLayout(brief_lay)
        lay.addWidget(QLabel("Shown once per day as a popup + in-app card. "
                             "If the laptop was off, it shows once on first login that day."))

        # ---- History
        lay.addWidget(section_label("Notification history"))
        self.history_container = QVBoxLayout()
        self.history_container.setSpacing(2)
        lay.addLayout(self.history_container)
        self.refresh_history()

        # ---- Backup
        lay.addWidget(section_label("Backup"))
        back_lay = QHBoxLayout()
        self.backup_db_btn = QPushButton("Copy database to folder…")
        self.backup_json_btn = QPushButton("Export JSON to folder…")
        for b in (self.backup_db_btn, self.backup_json_btn):
            b.setObjectName("PlainButton")
        self.backup_db_btn.clicked.connect(self._backup_db)
        self.backup_json_btn.clicked.connect(self._backup_json)
        back_lay.addWidget(self.backup_db_btn)
        back_lay.addWidget(self.backup_json_btn)
        back_lay.addStretch()
        lay.addLayout(back_lay)
        lay.addWidget(QLabel("Restore is out of scope for v1: copy the DB file back "
                             "manually to ~/.local/share/my-day/my-day.db if needed."))

        # ---- Templates
        lay.addWidget(section_label("Routine templates"))
        tmpl_lay = QHBoxLayout()
        self.save_tmpl_btn = QPushButton("Save today's tasks as template")
        self.apply_tmpl_btn = QPushButton("Apply template…")
        for b in (self.save_tmpl_btn, self.apply_tmpl_btn):
            b.setObjectName("PlainButton")
        self.save_tmpl_btn.clicked.connect(self._save_template)
        self.apply_tmpl_btn.clicked.connect(self._apply_template)
        tmpl_lay.addWidget(self.save_tmpl_btn)
        tmpl_lay.addWidget(self.apply_tmpl_btn)
        tmpl_lay.addStretch()
        lay.addLayout(tmpl_lay)
        self.tmpl_container = QVBoxLayout()
        self.tmpl_container.setSpacing(2)
        lay.addLayout(self.tmpl_container)
        self.refresh_templates()

        lay.addStretch()
        self._refresh_ui_state()

    # ---------------------------------------------------------------- notifications
    def _toggle_notifications(self):
        checked = self.notify_switch.isChecked()
        self.db.update_settings({"notifications_on": checked})
        self._refresh_ui_state()

    def _refresh_ui_state(self):
        settings = self.db.load_settings()
        on = bool(settings.get("notifications_on", True))
        self.notify_switch.setChecked(on)
        self.notify_switch.setText("ON" if on else "OFF")
        self.notify_state.setText("ON" if on else "OFF")
        self.notify_state.setStyleSheet(
            f"color: {'#16a34a' if on else '#ef4444'};" +
            " font-weight: bold;")

    def _test_notification(self):
        ok, error = notify.send("My Day", "Test notification",
                                app_name="My Day")
        if ok:
            QMessageBox.information(self, "My Day", "Test popup sent.")
        else:
            QMessageBox.critical(self, "My Day",
                                 f"Test notification failed:\n{error}")
        self.refresh_history()

    # ---------------------------------------------------------------- briefs
    def _toggle_brief(self, kind: str, checked: bool):
        te = getattr(self, f"{kind}_brief_time")
        self.db.update_settings({f"{kind}_brief": {"on": checked,
                                                   "time": te.time().toString("HH:mm")}})

    def _brief_time(self, kind: str, text: str):
        cb = getattr(self, f"{kind}_brief_btn")
        self.db.update_settings({f"{kind}_brief": {"on": cb.isChecked(),
                                                   "time": text}})

    # ---------------------------------------------------------------- history
    def refresh_history(self):
        self._clear_layout(self.history_container)
        for rec in self.db.history(30):
            when = rec["fired_at"][11:16] if rec["fired_at"] else ""
            label = f"{when}  {rec['status']}"
            if rec["reason"]:
                label += f" — {rec['reason']}"
            lab = QLabel(label)
            color = {"Sent": "#16a34a", "Skipped": "#ca8a04", "Failed": "#ef4444"}.get(rec["status"], "#6b7280")
            lab.setStyleSheet(f"color: {color};")
            self.history_container.addWidget(lab)

    # ---------------------------------------------------------------- backup
    def _backup_db(self):
        folder = QFileDialog.getExistingDirectory(self, "Choose backup folder")
        if not folder:
            return
        dest = f"{folder}/my-day.db"
        shutil.copy2(self.db.path, dest)
        QMessageBox.information(self, "My Day", f"Database copied to {dest}")

    def _backup_json(self):
        folder = QFileDialog.getExistingDirectory(self, "Choose export folder")
        if not folder:
            return
        import sqlite3
        conn = sqlite3.connect(self.db.path)
        conn.row_factory = sqlite3.Row
        data = {}
        for table in ("tasks", "task_instances", "reminder_schedule",
                      "reminder_keys", "reminder_history", "templates",
                      "brief_state", "briefs"):
            rows = conn.execute(f"SELECT * FROM {table}").fetchall()
            data[table] = [dict(r) for r in rows]
        conn.close()
        dest = f"{folder}/my-day-export-{today_str()}.json"
        with open(dest, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        QMessageBox.information(self, "My Day", f"Exported JSON to {dest}")

    # ---------------------------------------------------------------- templates
    def refresh_templates(self):
        self._clear_layout(self.tmpl_container)
        for tmpl in self.db.list_templates():
            import json as _json
            specs = _json.loads(tmpl["tasks_json"] or "[]")
            row = QHBoxLayout()
            lab = QLabel(f"<b>{tmpl['name']}</b> ({len(specs)} task(s))")
            row.addWidget(lab)
            row.addStretch()
            b_apply = QPushButton("Apply…")
            b_apply.setObjectName("PlainButton")
            b_apply.setFixedSize(60, 24)
            b_apply.clicked.connect(lambda _, t=tmpl: self._apply_template(t))
            b_del = QPushButton("Delete")
            b_del.setObjectName("PlainButton")
            b_del.setFixedSize(52, 24)
            b_del.clicked.connect(lambda _, tid=tmpl["id"]: self._delete_template(tid))
            row.addWidget(b_apply); row.addWidget(b_del)
            self.tmpl_container.addLayout(row)

    def _save_template(self):
        name, ok = self._prompt_text("Template name", "Name this template:")
        if not ok or not name:
            return
        today = local_now().date()
        tasks = self.db.tasks_for_date(today, include_done=True)
        specs = []
        for t in tasks:
            specs.append({
                "title": t["title"],
                "notes": t["notes"],
                "start_time": t["start_time"],
                "priority": t["priority"],
                "important": bool(t["important"]),
                "task_type": t["task_type"],
                "call_person": t["call_person"],
                "call_phone": t["call_phone"],
                "repeat_mode": t["repeat_mode"],
                "reminder_mode": t["reminder_mode"],
                "custom_minutes": t["custom_minutes"],
                "offset_days": 0,
            })
        from .templates import add_template
        add_template(self.db, name, template_tasks_json(specs))
        self.refresh_templates()

    def _apply_template(self, template=None):
        templates = self.db.list_templates()
        if not templates:
            QMessageBox.information(self, "My Day", "No templates yet.")
            return
        if template is None:
            names = [t["name"] for t in templates]
            name, ok = self._prompt_choice("Apply template", "Choose template:", names)
            if not ok:
                return
            template = next(t for t in templates if t["name"] == name)  # noqa
        mode, ok = self._prompt_choice(
            "Apply to", "Apply to:", ["A chosen date", "Weekdays (next 4 weeks)"])
        if not ok:
            return
        if mode == "A chosen date":
            dlg = QDialog(self)
            dlg.setWindowTitle("Choose date")
            fl = QFormLayout(dlg)
            de = QDateEdit()
            de.setCalendarPopup(True)
            de.setDate(date.today())
            fl.addRow("Date:", de)
            btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
            fl.addRow(btns)
            btns.accepted.connect(dlg.accept); btns.rejected.connect(dlg.reject)
            if dlg.exec():
                on_date = de.date().toPython()
                result = apply_template(self.db, template, on_date)
            else:
                return
        else:
            result = apply_to_weekdays(self.db, template, date.today())
        msg = f"Applied: {result['applied']} task(s) added."
        if result["skipped"]:
            msg += f"\nSkipped duplicates: {', '.join(result['skipped'])}"
        QMessageBox.information(self, "My Day", msg)
        self.refresh()

    def _delete_template(self, tid: int):
        if QMessageBox.question(self, "Delete template",
                                "Delete this template?",
                                QMessageBox.Yes | QMessageBox.No,
                                QMessageBox.No) != QMessageBox.Yes:
            return
        delete_template(self.db, tid)
        self.refresh_templates()

    @staticmethod
    def _prompt_text(title: str, label: str):
        dlg = QDialog()
        dlg.setWindowTitle(title)
        fl = QFormLayout(dlg)
        edit = QLineEdit()
        fl.addRow(label, edit)
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        fl.addRow(btns)
        btns.accepted.connect(dlg.accept); btns.rejected.connect(dlg.reject)
        ok = dlg.exec()
        return edit.text().strip(), bool(ok)

    @staticmethod
    def _prompt_choice(title: str, label: str, items: list[str]):
        dlg = QDialog()
        dlg.setWindowTitle(title)
        fl = QFormLayout(dlg)
        cb = QComboBox(); cb.addItems(items)
        fl.addRow(label, cb)
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        fl.addRow(btns)
        btns.accepted.connect(dlg.accept); btns.rejected.connect(dlg.reject)
        ok = dlg.exec()
        return cb.currentText(), bool(ok)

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
                    SettingsPage._clear_layout(sub)
