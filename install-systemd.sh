#!/bin/sh
set -eu

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
BIN_DIR="$HOME/.local/bin"
APP_DIR="$HOME/.local/share/applications"
UNIT_DIR="$HOME/.config/systemd/user"

mkdir -p "$BIN_DIR" "$APP_DIR" "$UNIT_DIR"

cp "$SCRIPT_DIR/.local-bin-my-day" "$BIN_DIR/my-day"
chmod +x "$BIN_DIR/my-day"

cp "$SCRIPT_DIR/my-day.desktop" "$APP_DIR/my-day.desktop"
chmod +x "$APP_DIR/my-day.desktop"
cp "$SCRIPT_DIR/my-day-reminders.service" "$UNIT_DIR/my-day-reminders.service"
cp "$SCRIPT_DIR/my-day-reminders.timer" "$UNIT_DIR/my-day-reminders.timer"

systemctl --user daemon-reload

cat <<'EOF'
Installed My Day launcher, desktop entry, and systemd user units:
  - ~/.local/bin/my-day
  - ~/.local/share/applications/my-day.desktop
  - ~/.config/systemd/user/my-day-reminders.service
  - ~/.config/systemd/user/my-day-reminders.timer

The timer has NOT been enabled automatically.

Enable and start the reminder timer:
  systemctl --user enable --now my-day-reminders.timer

Check timer and checker status:
  systemctl --user status my-day-reminders.timer
  systemctl --user list-timers my-day-reminders.timer
  journalctl --user -u my-day-reminders.service -n 20 --no-pager

Fully disable and stop the reminder timer:
  systemctl --user disable --now my-day-reminders.timer
EOF
