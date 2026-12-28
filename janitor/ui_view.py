"""Pure view helpers shared by the GUI (unit-testable without Tk)."""

from __future__ import annotations

import time

CHECK_ON = "\u2611"   # ☑
CHECK_OFF = "\u2610"  # ☐

COLUMNS = ("include", "action", "name", "category", "destination", "size")
HEADINGS = {
    "include": "Include",
    "action": "Action",
    "name": "File",
    "category": "Category",
    "destination": "Destination",
    "size": "Size",
}
WIDTHS = {"include": 54, "action": 78, "name": 175, "category": 92, "destination": 195, "size": 74}
STRETCH = {"include": False, "action": False, "name": True, "category": False, "destination": True, "size": False}
ANCHORS = {"include": "center", "action": "w", "name": "w", "category": "w", "destination": "w", "size": "e"}
SORTABLE_COLUMNS = ("action", "name", "category", "destination", "size")
SORT_ARROWS = {False: " \u25b2", True: " \u25bc"}  # ▲ ascending, ▼ descending
KIND_CHOICES = ("all", "move", "duplicate")
DEFAULT_EMPTY_TEXT = "Choose a folder and hit Scan to preview every planned move."

_SORT_KEYS = {
    "action": lambda row: row["action"],
    "name": lambda row: row["name"].lower(),
    "category": lambda row: (row["category"].lower(), row["name"].lower()),
    "destination": lambda row: row["dest"].lower(),
    "size": lambda row: row["size"],
}


def _is_duplicate_row(row: dict) -> bool:
    return row.get("kind") == "duplicate" or row.get("action") == "Duplicate"


def view_rows(
    rows: list[dict],
    filter_text: str = "",
    sort_column: str | None = None,
    sort_reverse: bool = False,
    kind_filter: str = "all",
) -> list[dict]:
    """Return the rows to display: filtered by kind/search, then sorted.

    ``filter_text`` is split on whitespace; every token must appear somewhere
    in the row's searchable text (file name, category, destination, action),
    case-insensitively. ``kind_filter`` narrows to ``"move"`` or
    ``"duplicate"`` rows; ``"all"`` keeps both. Sorting is stable.
    """
    tokens = [token for token in (filter_text or "").lower().split() if token]
    selected: list[dict] = []
    for row in rows:
        if kind_filter == "duplicate" and not _is_duplicate_row(row):
            continue
        if kind_filter == "move" and _is_duplicate_row(row):
            continue
        if tokens and not all(token in row["haystack"] for token in tokens):
            continue
        selected.append(row)
    key = _SORT_KEYS.get(sort_column or "")
    if key is not None:
        selected.sort(key=key, reverse=sort_reverse)
    return selected


def row_values(row: dict) -> tuple[str, ...]:
    """The six cell strings for one row, ready for Treeview.insert/set."""
    return (
        CHECK_ON if row["include"] else CHECK_OFF,
        row["action"],
        row["name"],
        row["category"],
        row["dest"],
        row["size_text"],
    )


def row_tags(row: dict) -> tuple[str, ...]:
    if not row["include"]:
        return ("excluded",)
    return ("duplicate",) if _is_duplicate_row(row) else ("organize",)


def plan_breakdown(rows: list[dict], only_included: bool = False) -> list[dict]:
    """Aggregate rows by category: ``[{category, count, bytes}]``.

    Sorted by count (descending), then category name (case-insensitive).
    """
    totals: dict[str, dict] = {}
    for row in rows:
        if only_included and not row.get("include", True):
            continue
        category = row.get("category") or "Other"
        entry = totals.setdefault(category, {"category": category, "count": 0, "bytes": 0})
        entry["count"] += 1
        entry["bytes"] += int(row.get("size", 0) or 0)
    return sorted(totals.values(), key=lambda entry: (-entry["count"], entry["category"].lower()))


def plural(count: int, word: str, plural_form: str | None = None) -> str:
    if count == 1:
        return f"{count} {word}"
    if plural_form is None:
        if len(word) > 1 and word.endswith("y") and word[-2].lower() not in "aeiou":
            plural_form = word[:-1] + "ies"
        else:
            plural_form = word + "s"
    return f"{count} {plural_form}"


def ago(timestamp: float) -> str:
    delta = max(0.0, time.time() - timestamp)
    if delta < 60:
        return "just now"
    if delta < 3600:
        return f"{int(delta // 60)} min ago"
    if delta < 86400:
        return f"{int(delta // 3600)} h ago"
    return time.strftime("%d %b", time.localtime(timestamp))


def history_when(timestamp: float, now: float | None = None) -> str:
    """Human-friendly run timestamp: 'Today at 14:05', 'Yesterday at 09:12'..."""
    if not timestamp:
        return "Unknown time"
    now = time.time() if now is None else now
    then = time.localtime(timestamp)
    today = time.localtime(now)
    clock = time.strftime("%H:%M", then)
    if then[:3] == today[:3]:
        return f"Today at {clock}"
    yesterday = time.localtime(now - 86400)
    if then[:3] == yesterday[:3]:
        return f"Yesterday at {clock}"
    if then.tm_year == today.tm_year:
        return time.strftime(f"%d %b at {clock}", then)
    return time.strftime(f"%d %b %Y at {clock}", then)
