# My Day

Local-only Fedora desktop to-do and screen-reminder app built with Python 3, PySide6 Qt Widgets (no QtWebEngine), SQLite, and `notify-send`.

## Paths
- Project: `/home/tom/Projects/my-day`
- Database: `~/.local/share/my-day/my-day.db`
- Config: `~/.config/my-day/settings.json`
- Launcher: `~/.local/bin/my-day`
- Desktop entry: `~/.local/share/applications/my-day.desktop`
- Systemd user units: `~/.config/systemd/user/my-day-reminders.{service,timer}`

## Usage
- Open GUI: `my-day`
- Run headless reminder checker once: `my-day --check-reminders`
- Install launcher + desktop entry + systemd units (does not enable timer): `./install-systemd.sh`

## Systemd Reminder Timer Commands
- Enable & start:
  `systemctl --user enable --now my-day-reminders.timer`
- Check status:
  `systemctl --user status my-day-reminders.timer`
  `systemctl --user list-timers my-day-reminders.timer`
  `journalctl --user -u my-day-reminders.service -n 20 --no-pager`
- Fully disable & stop:
  `systemctl --user disable --now my-day-reminders.timer`

## Backup & Scope Notes
- Use **Backup...** (in Completed tab or Settings) to copy the SQLite DB safely and export a JSON snapshot to a chosen folder.
- Restore from backup is out of scope for v1.
- No account, no cloud, no internet, no telemetry, no web server, no open port.

## Android Phone App (`android/`)
A native Kotlin + Jetpack Compose + Material 3 port lives in `android/` (package `com.myday.app`, `minSdk = 26`, `targetSdk = 35`), using device-local timezone, SQLite, `AlarmManager` exact/inexact alarms, notification action buttons (`Done` / `Snooze 10m`), boot rescheduling, and JSON backup export via Storage Access Framework.

- Build debug APK & run unit tests:
  ```bash
  cd android
  JAVA_HOME=/home/tom/Downloads/android-studio/jbr JAVA_TOOL_OPTIONS="-Djava.net.preferIPv4Stack=true" ./gradlew testDebugUnitTest assembleDebug
  ```
- Debug APK path: `android/app/build/outputs/apk/debug/app-debug.apk`
- Install onto a connected Android phone (USB debugging enabled) or emulator:
  ```bash
  adb install -r android/app/build/outputs/apk/debug/app-debug.apk
  ```
- Or open `/home/tom/Projects/my-day/android` directly in Android Studio and press **Run**.

