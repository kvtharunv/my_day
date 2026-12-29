"""Desktop notification sender wrapping Fedora's notify-send (blocking-free actions)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from .constants import APP_NAME

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class NotifyResult:
    """Outcome of a desktop notification attempt."""

    success: bool
    error: str = ""


def send_desktop_notification(
    title: str,
    body: str,
    *,
    urgency: str = "normal",
    app_name: str = APP_NAME,
    icon: str = "appointment-soon",
    actions: Sequence[tuple[str, str]] | None = None,
    popup_watch_db: str | Path | None = None,
    popup_reminder_id: int | None = None,
    popup_step_seq: int | None = None,
    runner=subprocess.run,
) -> NotifyResult:
    """Send one desktop popup via notify-send without ever blocking the checker."""
    clean_title = (title or APP_NAME).strip()
    clean_body = (body or "").strip()
    level = urgency if urgency in ("low", "normal", "critical") else "normal"

    if actions and popup_watch_db is not None and popup_reminder_id is not None:
        return _launch_nonblocking_action_popup(
            title=clean_title,
            body=clean_body,
            urgency=level,
            app_name=app_name,
            icon=icon,
            actions=actions,
            db_path=Path(popup_watch_db),
            reminder_id=popup_reminder_id,
            step_seq=int(popup_step_seq or 0),
        )

    cmd = [
        "notify-send",
        "--app-name",
        app_name,
        "--urgency",
        level,
        "--icon",
        icon,
        clean_title,
        clean_body,
    ]
    try:
        proc = runner(
            cmd,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except FileNotFoundError:
        return NotifyResult(False, "notify-send executable not found")
    except subprocess.TimeoutExpired:
        return NotifyResult(False, "notify-send timed out")
    except Exception as exc:  # pragma: no cover - defensive safe message
        return NotifyResult(False, f"notify-send error: {type(exc).__name__}")

    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or f"exit code {proc.returncode}").strip()
        safe_err = " ".join(err.splitlines())[:240]
        return NotifyResult(False, safe_err or f"notify-send exited {proc.returncode}")

    return NotifyResult(True, "")


def _launch_nonblocking_action_popup(
    *,
    title: str,
    body: str,
    urgency: str,
    app_name: str,
    icon: str,
    actions: Sequence[tuple[str, str]],
    db_path: Path,
    reminder_id: int,
    step_seq: int,
) -> NotifyResult:
    """Spawn detached --popup-watch helper so action buttons never block --check-reminders."""
    if shutil.which("notify-send") is None:
        return NotifyResult(False, "notify-send executable not found")

    fd, status_path_str = tempfile.mkstemp(prefix="my-day-pop-", suffix=".status")
    os.close(fd)
    status_path = Path(status_path_str)

    worker_cmd = [
        sys.executable,
        "-m",
        "my_day",
        "--popup-watch",
        "--db",
        str(db_path),
        "--reminder-id",
        str(reminder_id),
        "--step-seq",
        str(step_seq),
        "--title",
        title,
        "--body",
        body,
        "--urgency",
        urgency,
        "--app-name",
        app_name,
        "--icon",
        icon,
        "--status-file",
        str(status_path),
    ]
    for key, label in actions:
        worker_cmd.extend(["--action", f"{key}={label}"])

    env = dict(os.environ)
    existing_pp = env.get("PYTHONPATH", "")
    root_str = str(PROJECT_ROOT)
    if root_str not in existing_pp.split(os.pathsep):
        env["PYTHONPATH"] = f"{root_str}{os.pathsep}{existing_pp}" if existing_pp else root_str

    # If invoked under a live systemd --user session bus, isolate watcher in its own transient scope
    launch_cmd = worker_cmd
    user_bus = Path(f"/run/user/{os.getuid()}/bus")
    if (
        os.environ.get("INVOCATION_ID")
        and os.environ.get("DBUS_SESSION_BUS_ADDRESS")
        and user_bus.exists()
        and shutil.which("systemd-run")
    ):
        unit_name = f"my-day-popup-{reminder_id}-{step_seq}-{int(time.time())}"
        launch_cmd = [
            "systemd-run",
            "--user",
            "--quiet",
            "--scope",
            "--unit",
            unit_name,
            "--",
            *worker_cmd,
        ]

    try:
        devnull_fd = os.open(os.devnull, os.O_RDWR)
        try:
            file_actions = [
                (os.POSIX_SPAWN_DUP2, devnull_fd, 0),
                (os.POSIX_SPAWN_DUP2, devnull_fd, 1),
                (os.POSIX_SPAWN_DUP2, devnull_fd, 2),
            ]
            pid = os.posix_spawnp(launch_cmd[0], launch_cmd, env, file_actions=file_actions)
        finally:
            os.close(devnull_fd)
    except Exception as exc:
        try:
            status_path.unlink(missing_ok=True)
        except OSError:
            pass
        return NotifyResult(False, f"Failed to launch popup watcher: {type(exc).__name__}")

    # Briefly poll status file (up to 0.8s) to catch immediate notify-send / D-Bus failures
    deadline = time.monotonic() + 0.8
    while time.monotonic() < deadline:
        try:
            content = status_path.read_text(encoding="utf-8").strip()
        except OSError:
            content = ""
        if content == "OK":
            try:
                status_path.unlink(missing_ok=True)
            except OSError:
                pass
            return NotifyResult(True, "")
        if content.startswith("ERR:"):
            try:
                status_path.unlink(missing_ok=True)
            except OSError:
                pass
            return NotifyResult(False, content[4:].strip() or "notify-send failed")
        try:
            waited_pid, wait_status = os.waitpid(pid, os.WNOHANG)
        except ChildProcessError:
            waited_pid, wait_status = 0, 0
        if waited_pid == pid:
            exit_code = os.waitstatus_to_exitcode(wait_status)
            if exit_code != 0:
                try:
                    status_path.unlink(missing_ok=True)
                except OSError:
                    pass
                return NotifyResult(False, f"Popup watcher exited {exit_code}")
            # Watcher completed immediately (e.g. instant click or close)
            try:
                status_path.unlink(missing_ok=True)
            except OSError:
                pass
            return NotifyResult(True, "")
        time.sleep(0.02)

    # If still running and no error written within 0.8s, cleanup status file and return non-blocking success
    try:
        status_path.unlink(missing_ok=True)
    except OSError:
        pass
    return NotifyResult(True, "")


def run_popup_watch(
    *,
    title: str,
    body: str,
    urgency: str,
    app_name: str,
    icon: str,
    actions: Sequence[str],
    status_file: Path | None,
    timeout_seconds: int = 900,
) -> str | None:
    """Invoke notify-send with -A buttons, signal readiness quickly, and wait for user click."""
    cmd = [
        "notify-send",
        "--app-name",
        app_name,
        "--urgency",
        urgency,
        "--icon",
        icon,
    ]
    for spec in actions:
        cmd.extend(["--action", spec])
    cmd.extend([title, body])

    try:
        os.setsid()
    except OSError:
        pass

    try:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
    except FileNotFoundError:
        if status_file:
            status_file.write_text("ERR:notify-send executable not found\n", encoding="utf-8")
        return None
    except Exception as exc:
        if status_file:
            status_file.write_text(f"ERR:notify-send error: {type(exc).__name__}\n", encoding="utf-8")
        return None

    with proc:
        time.sleep(0.15)
        rc = proc.poll()
        if rc is not None and rc != 0:
            _, err_raw = proc.communicate()
            err_text = " ".join((err_raw or "").splitlines())[:240]
            if status_file:
                status_file.write_text(
                    f"ERR:{err_text or f'notify-send exited {rc}'}\n",
                    encoding="utf-8",
                )
            return None

        if status_file:
            try:
                status_file.write_text("OK\n", encoding="utf-8")
            except OSError:
                pass

        try:
            stdout_data, _ = proc.communicate(timeout=timeout_seconds)
        except subprocess.TimeoutExpired:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=2)
            return None

    chosen = (stdout_data or "").strip().splitlines()
    return chosen[0].strip() if chosen else None
