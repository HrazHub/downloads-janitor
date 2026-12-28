"""Tiny persisted UI state (currently: the version that last ran).

Used to notice that the app was just updated: after the self-updater swaps in
a new exe and relaunches it, the stored version differs from the running one,
so the app can open its changelog to show what's new.
"""

from __future__ import annotations

import json
from pathlib import Path

from . import core

STATE_FILE = "ui_state.json"
DEFAULT_THEME = "light"
VALID_THEMES = ("light", "midnight")
DEFAULTS: dict = {
    "theme": DEFAULT_THEME,
    "check_updates_on_startup": True,
    "remember_last_folder": True,
    "auto_scan_last_folder": False,
    "compact_rows": False,
    "last_group_by": "type",
    "last_folder": "",
}


def state_path() -> Path:
    return core.data_dir() / STATE_FILE


def load_state() -> dict:
    """Read the state file; a missing or corrupt file is treated as empty."""
    try:
        data = json.loads(state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_state(state: dict) -> None:
    """Best-effort save: this state is a nicety and must never break the app."""
    try:
        path = state_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")
    except OSError:
        pass


def get_setting(key: str, default=None):
    """Return one persisted setting, falling back to a known default."""
    fallback = DEFAULTS.get(key, default)
    value = load_state().get(key, fallback)
    return fallback if value is None else value


def set_setting(key: str, value) -> None:
    """Persist one setting without touching the others (best-effort)."""
    state = load_state()
    state[key] = value
    save_state(state)


def load_settings() -> dict:
    """All settings merged over :data:`DEFAULTS`, with values sanity-checked."""
    state = load_state()
    settings = dict(DEFAULTS)
    for key in DEFAULTS:
        if key in state:
            settings[key] = state[key]
    if settings.get("theme") not in VALID_THEMES:
        settings["theme"] = DEFAULT_THEME
    if settings.get("last_group_by") not in ("type", "month"):
        settings["last_group_by"] = "type"
    for flag in ("check_updates_on_startup", "remember_last_folder", "auto_scan_last_folder", "compact_rows"):
        settings[flag] = bool(settings.get(flag))
    if not isinstance(settings.get("last_folder"), str):
        settings["last_folder"] = ""
    return settings


def take_upgrade(current_version: str) -> str | None:
    """Record that ``current_version`` is running now.

    Returns the previously recorded version when it differs from the current
    one (the app was just updated), otherwise ``None``. The very first call
    with no state file records the version silently and returns ``None``.
    """
    state = load_state()
    previous = state.get("last_version")
    state["last_version"] = current_version
    save_state(state)
    if isinstance(previous, str) and previous and previous != current_version:
        return previous
    return None
