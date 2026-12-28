"""Remote maintenance notice shown while a big release is being prepared.

A tiny JSON file in the repository (``maintenance.json``) is the switch. The
app checks it at startup and periodically while it is open. When ``active``
is ``true`` the workspace is replaced by a full-window maintenance screen;
when the file says ``false``, can't be reached or is malformed, the app works
normally. Failing open keeps Downloads Janitor's offline promise: a network
hiccup never locks anyone out of their files.

The last active notice is cached in the app data folder so restarting the app
during maintenance keeps showing the screen immediately (even before the live
refresh finishes). The cache expires after :data:`MAX_CACHE_AGE` seconds so an
offline install can never be stuck in maintenance forever.

Source checkouts skip the remote check unless ``JANITOR_MAINTENANCE_URL`` is
set, so developing locally stays friction-free. Packaged builds always check
the repository file (or the URL override).
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

from . import GITHUB_REPO, __version__, core

DEFAULT_URL = f"https://raw.githubusercontent.com/{GITHUB_REPO}/main/maintenance.json"
DEFAULT_TIMEOUT = 4.0
MAX_BYTES = 16 * 1024
MAX_CACHE_AGE = 24 * 60 * 60
MAX_HEADLINE = 100
MAX_MESSAGE = 900
MAX_ETA = 60
MAX_UPDATED = 40
CACHE_FILE = "maintenance_cache.json"

DEFAULTS: dict = {
    "active": False,
    "headline": "Something big is on the way.",
    "message": (
        "We're preparing the biggest Downloads Janitor update yet \u2014 bigger than v2.0.0.\n\n"
        "The app is taking a short maintenance break while we get everything ready. "
        "Your files, settings and undo history are untouched \u2014 nothing was deleted or moved."
    ),
    "eta": "Back soon",
    "updated": "",
}


class MaintenanceError(Exception):
    """The maintenance notice couldn't be loaded right now."""


def maintenance_url() -> str:
    """URL of the maintenance notice (``JANITOR_MAINTENANCE_URL`` overrides it)."""
    override = os.environ.get("JANITOR_MAINTENANCE_URL", "").strip()
    return override or DEFAULT_URL


def check_enabled() -> bool:
    """True when this process should check the maintenance switch.

    Packaged builds always check. A source checkout only checks when an
    explicit URL override is set (handy for local testing).
    """
    if os.environ.get("JANITOR_MAINTENANCE_URL", "").strip():
        return True
    return bool(getattr(sys, "frozen", False))


def cache_path() -> Path:
    return core.data_dir() / CACHE_FILE


def _clean_text(value, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    text = value.replace("\r\n", "\n").replace("\r", "\n").strip()
    return text[:limit].rstrip()


def parse_status(payload) -> dict:
    """Normalise a decoded maintenance file into the full status dict.

    ``active`` must be the JSON boolean ``true``. Anything unusual (wrong
    types, malformed text, a list...) is treated as inactive so a broken notice
    can never block the app.
    """
    if isinstance(payload, (bytes, bytearray)):
        try:
            payload = payload.decode("utf-8-sig")
        except UnicodeDecodeError:
            return dict(DEFAULTS)
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except ValueError:
            return dict(DEFAULTS)
    status = dict(DEFAULTS)
    if not isinstance(payload, dict):
        return status
    status["active"] = payload.get("active") is True
    for key, limit in (
        ("headline", MAX_HEADLINE),
        ("message", MAX_MESSAGE),
        ("eta", MAX_ETA),
        ("updated", MAX_UPDATED),
    ):
        text = _clean_text(payload.get(key), limit)
        if text:
            status[key] = text
    return status


def fetch_status(
    url: str | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    opener: Callable = urllib.request.urlopen,
) -> dict:
    """Fetch and parse the maintenance notice, raising :class:`MaintenanceError`."""
    target = url or maintenance_url()
    request = urllib.request.Request(
        target,
        headers={
            "User-Agent": f"DownloadsJanitor/{__version__}",
            "Accept": "application/json",
            "Cache-Control": "no-cache",
        },
    )
    try:
        with opener(request, timeout=timeout) as response:
            raw = response.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as exc:
        raise MaintenanceError(f"The status server returned HTTP {exc.code}.") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise MaintenanceError("Couldn't reach the status server.") from exc
    if len(raw) > MAX_BYTES:
        raise MaintenanceError("The maintenance notice was unexpectedly large.")
    try:
        payload = json.loads(raw.decode("utf-8-sig") if isinstance(raw, (bytes, bytearray)) else raw)
    except (ValueError, UnicodeDecodeError) as exc:
        raise MaintenanceError("The maintenance notice couldn't be read.") from exc
    if not isinstance(payload, dict):
        raise MaintenanceError("The maintenance notice couldn't be read.")
    return parse_status(payload)


def load_cached(max_age: float = MAX_CACHE_AGE) -> dict | None:
    """Return the cached active notice, or ``None`` when absent/stale/inactive."""
    try:
        payload = json.loads(cache_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    saved_at = payload.get("saved_at")
    if not isinstance(saved_at, (int, float)) or time.time() - saved_at > max_age:
        clear_cached()
        return None
    status = parse_status(payload.get("status"))
    if not status["active"]:
        return None
    return status


def save_cached(status: dict) -> None:
    """Cache the last notice when active; an inactive notice clears the cache."""
    if not isinstance(status, dict) or status.get("active") is not True:
        clear_cached()
        return
    notice = parse_status(status)
    if not notice["active"]:
        clear_cached()
        return
    try:
        path = cache_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"saved_at": time.time(), "status": notice}, indent=2),
            encoding="utf-8",
        )
    except OSError:
        pass


def clear_cached() -> None:
    try:
        cache_path().unlink()
    except OSError:
        pass
