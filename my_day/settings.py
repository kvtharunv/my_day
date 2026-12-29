"""Atomic JSON settings store with deep-merge partial saves."""

from __future__ import annotations

import copy
import json
import os
import tempfile
from pathlib import Path
from typing import Any

from .constants import get_settings_path

DEFAULT_SETTINGS: dict[str, Any] = {
    "notifications_on": True,
    "theme": "system",  # "system" | "light" | "dark"
    "morning_brief": {
        "on": True,
        "time": "08:00",
    },
    "evening_brief": {
        "on": True,
        "time": "20:30",
    },
}


def deep_merge(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge patch into a deep copy of base without losing sibling keys."""
    result = copy.deepcopy(base)
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


class SettingsStore:
    """Persistent JSON settings store at ~/.config/my-day/settings.json."""

    def __init__(self, settings_path: str | Path | None = None) -> None:
        self.path = Path(settings_path) if settings_path is not None else get_settings_path()

    def load(self) -> dict[str, Any]:
        """Load settings merged with defaults."""
        if not self.path.exists():
            return copy.deepcopy(DEFAULT_SETTINGS)
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return copy.deepcopy(DEFAULT_SETTINGS)
        if not isinstance(raw, dict):
            return copy.deepcopy(DEFAULT_SETTINGS)
        return deep_merge(DEFAULT_SETTINGS, raw)

    def save_partial(self, patch: dict[str, Any]) -> dict[str, Any]:
        """Merge patch into existing on-disk settings and write atomically."""
        current = self.load()
        merged = deep_merge(current, patch)
        self._write_atomic(merged)
        return merged

    def save_full(self, data: dict[str, Any]) -> dict[str, Any]:
        """Normalize against defaults and write atomically."""
        merged = deep_merge(DEFAULT_SETTINGS, data)
        self._write_atomic(merged)
        return merged

    def _write_atomic(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(data, indent=2, sort_keys=False) + "\n"
        fd, tmp_name = tempfile.mkstemp(
            prefix=".settings-",
            suffix=".tmp",
            dir=str(self.path.parent),
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, self.path)
        finally:
            if os.path.exists(tmp_name):
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
