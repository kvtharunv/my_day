"""Desktop notification sender wrapping Fedora's notify-send."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass

from .constants import APP_NAME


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
    runner=subprocess.run,
) -> NotifyResult:
    """Send one desktop popup via notify-send and return explicit success/error."""
    clean_title = (title or APP_NAME).strip()
    clean_body = (body or "").strip()
    level = urgency if urgency in ("low", "normal", "critical") else "normal"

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
        # Keep error message single-line and safe for DB storage/display
        safe_err = " ".join(err.splitlines())[:240]
        return NotifyResult(False, safe_err or f"notify-send exited {proc.returncode}")

    return NotifyResult(True, "")
