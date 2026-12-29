"""notify-send wrapper - the only external command My Day calls."""
from __future__ import annotations

import subprocess
from typing import Tuple

APP_NAME = "My Day"


def send(title: str, body: str, app_name: str = APP_NAME) -> Tuple[bool, str]:
    """Send one Fedora popup via notify-send.

    Returns (ok, error_message). Never raises - callers decide what to do
    with a failure (record it as Failed in reminder history).
    """
    try:
        subprocess.run(
            ["notify-send", "-a", app_name, title, body],
            check=True,
            capture_output=True,
            timeout=15,
        )
        return True, ""
    except FileNotFoundError:
        return False, "notify-send not installed"
    except subprocess.CalledProcessError as exc:
        err = exc.stderr.decode("utf-8", "replace").strip() if exc.stderr else str(exc)
        return False, f"notify-send exited {exc.returncode}: {err}"
    except Exception as exc:  # pragma: no cover - defensive
        return False, f"notify-send error: {exc}"
