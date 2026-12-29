#!/bin/sh
# Install My Day systemd --user unit files.
# This ONLY copies the files and reloads systemd - it does NOT enable the timer.
# Run the enable command yourself (see below).
set -e

USER_DIR="$HOME/.config/systemd/user"
mkdir -p "$USER_DIR"

cp "$(dirname "$0")/my-day-reminders.service" "$USER_DIR/"
cp "$(dirname "$0")/my-day-reminders.timer" "$USER_DIR/"

systemctl --user daemon-reload

echo "systemd user unit files installed in $USER_DIR"
echo ""
echo "Exact commands to enable / check / disable the reminder timer:"
echo ""
echo "  Enable and start (runs the checker every minute):"
echo "    systemctl --user enable --now my-day-reminders.timer"
echo ""
echo "  Check status:"
echo "    systemctl --user status my-day-reminders.timer"
echo "    systemctl --user list-timers my-day-reminders.timer"
echo "    journalctl --user -u my-day-reminders.service -n 20"
echo ""
echo "  Fully disable and stop:"
echo "    systemctl --user disable --now my-day-reminders.timer"
echo "    systemctl --user reset-failed my-day-reminders.service (if needed)"
echo ""
echo "  Remove the unit files entirely:"
echo "    rm -f $USER_DIR/my-day-reminders.service $USER_DIR/my-day-reminders.timer"
echo "    systemctl --user daemon-reload"
echo ""
echo "The checker is headless (no window, no display) and uses notify-send."
echo "It is light: one short SQLite query per minute."
