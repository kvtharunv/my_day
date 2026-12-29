# My Day

Local-only to-do app with Fedora screen reminders. Python 3 + PySide6
(Qt Widgets, no QtWebEngine) + SQLite (Python standard library). No
account, no cloud, no internet, no telemetry, no ads. Nothing ever
leaves your laptop.

## Paths

- Database: `~/.local/share/my-day/my-day.db`
- Config: `~/.config/my-day/settings.json`
- Launcher: `~/.local/bin/my-day`  (run command: `my-day`)
- App launcher: `~/.local/share/applications/my-day.desktop`
- systemd --user units: `~/.config/systemd/user/my-day-reminders.{service,timer}`

All dates/times are local Asia/Kolkata — never UTC, so no day-shift.

## Install

```
cd /home/tom/Projects/my-day
cp .local-bin-my-day ~/.local/bin/my-day
chmod +x ~/.local/bin/my-day
cp my-day.desktop ~/.local/share/applications/
./install-systemd.sh          # copies unit files + reloads systemd (does NOT enable)
```

Then, when you're ready, enable the reminder timer yourself:

```
systemctl --user enable --now my-day-reminders.timer
systemctl --user status my-day-reminders.timer
systemctl --user list-timers my-day-reminders.timer
journalctl --user -u my-day-reminders.service -n 20
```

To fully disable:

```
systemctl --user disable --now my-day-reminders.timer
rm -f ~/.config/systemd/user/my-day-reminders.service \
      ~/.config/systemd/user/my-day-reminders.timer
systemctl --user daemon-reload
```

`my-day --check-reminders` runs the checker headless (no window, no
display) and is what the timer runs once a minute.

## Sizes / memory

- Project install: ~450 KB of source (PySide6 is provided by your system
  Python, already present).
- Reminder checker peak RSS: ~15 MB per one-minute run.

## Stack

- Python 3.14, PySide6 6.11 (Qt Widgets)
- SQLite via `sqlite3` (stdlib), WAL mode
- `notify-send` for Fedora popups (app name "My Day")
- systemd --user timer for the headless reminder checker

## Features

1. Today page — date, progress "X of Y completed", today's schedule
   sorted by time with big tick boxes, overdue/pending first, Completed
   today struck through. Ticking marks done with completion time;
   unticking undoes.
2. Add/edit task — title, notes, date, optional start time, priority
   (low/normal/high), Important flag, type (Task/Call/Meeting/Daily
   routine). Call tasks: person + optional phone, copy-number button,
   `tel:` link, never auto-calls. Delete asks confirmation.
3. Repeat — once / daily / weekdays (Mon-Fri) / weekly. Completing
   today's occurrence does not complete tomorrow's. Skip/delete one day
   offers "only this day" vs "whole series". One rule row plus per-day
   completion/skip records — no infinite rows.
4. Calendar — month grid, prev/next/Today, dot(s) per open task,
   different mark when fully completed. Click a date → that day's work
   list + "Add task on this date". Local Asia/Kolkata dates.
5. Quick add — one text box understanding plain words, e.g.
   "Call someone tomorrow 11 AM remind 10 min before", "Pay bill today
   6 PM important", "Gym daily 7 AM",
   "Team meeting Friday 10:30 AM remind 1 hour before". Always shows a
   preview you must confirm before anything is saved.
6. Screen reminders — reminder stored separately from task time
   (none / at start / 10 min / 1 hour / 1 day / custom). Headless
   checker sends one `notify-send` per due reminder even with the app
   closed (laptop on, logged in); due reminders surface on next login
   if it was off. Important tasks repeat every 10 minutes until Done /
   Snooze / Dismiss. Snooze: 10 min / 1 hour / tomorrow. Per-occurrence
   dedupe key — checker running twice in one minute cannot double-popup;
   turning notifications on when a reminder is due fires it once.
   Notification history in-app (Sent / Skipped with reason / Failed,
   failures never swallowed). Big ON/OFF switch for "Fedora screen
   notifications" with state shown in the list; settings merges
   (partial saves never wipe); "Test notification" button.
7. Morning brief (default 8:00 AM) — popup + in-app card, once per day,
   missed-run shows once on first login that day.
8. Pending carry-over — incomplete past tasks show as Pending with
   explicit Move to today / Move to tomorrow / Delete (confirm).
   Nothing auto-moves or auto-deletes.
9. Evening review (default 8:30 PM) — popup + in-app card, once per day,
   same missed-run rule; one-tap "Move unfinished to tomorrow".
10. Routine templates — named task sets applied to a date or weekdays;
    applying twice skips duplicates and says which.
11. Completed history by date, searchable; Backup button copies the DB
    or exports JSON to a folder you choose. Restore is out of scope for
    v1 (copy the DB file back manually).

## Tests

`python3 -m unittest discover -s tests` — 26 tests, all pass. They use
temporary databases under `/tmp`, never the real
`~/.local/share/my-day/my-day.db`.

Covers: quick-add parser (the 4 examples, no-date task, bad input that
asks), daily/weekday repeat semantics, Asia/Kolkata date grouping at
00:30/23:30, reminder checker (fire once, dedupe, snooze re-fire,
important 10-min repeat, done/dismissed never fire, OFF→Skipped,
notify-send failure→Failed), morning/evening brief once-per-day and
missed-run, pending move-only-on-choice, template no-duplicate.

## Known limits (v1)

- Only the word "call" auto-sets Call type; other types are chosen in
  the preview/edit dialog.
- Snooze "tomorrow" re-fires at the same clock time as the original
  reminder.
- Important-task 10-minute repeats are scheduled one at a time after
  each firing.
- Date-only tasks get a default 09:00 clock time for reminder
  computation.
- No restore function in v1; keep your backup copy.
- The reminder timer must be enabled by you (see commands above); it is
  not enabled silently.
- notify-send requires your graphical user session to be active.

## Manual checklist (verify after install)

1. Run `my-day`: app opens, no freeze. Load sample day (optional button),
   tick a task, see progress + Completed change.
2. Quick add: "Call someone tomorrow 11 AM remind 10 min before" —
   preview shows tomorrow, 11:00, Call, reminder 10:50; save it.
3. Calendar: click a future date, add a task there, dot appears.
4. Add a daily task, complete today, tomorrow still open.
5. Enable the timer (`systemctl --user enable --now my-day-reminders.timer`).
   Create an important call reminder 2 minutes from now, close the app
   window completely, wait: Fedora popup appears on screen.
6. Snooze it 10 minutes in the app; popup comes again. Mark Done; it
   stops repeating.
7. Restart `my-day`: tasks, completions, calendar, history all remain.
