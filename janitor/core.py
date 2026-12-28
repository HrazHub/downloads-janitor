"""Core logic for Downloads Janitor.

Everything here is UI-independent so it can be unit-tested and reused.

Design rules
------------
* The janitor only ever *moves* files inside the folder you picked.
  Nothing is deleted, and no file is overwritten (name clashes get " (1)").
* Only files sitting directly in the chosen folder are considered;
  sub-folders (including ones created by earlier runs) are left alone.
* Every applied run is recorded in a journal so it can be undone in one step.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import APP_NAME

ProgressFn = Callable[[str, int, int], None]      # progress(stage, done, total) while scanning
ApplyProgressFn = Callable[[int, int], None]      # progress(done, total) while applying
GROUP_BY_CHOICES = ("type", "month")

# --------------------------------------------------------------------------
# Categories
# --------------------------------------------------------------------------

CATEGORY_BY_EXT: dict[str, tuple[str, ...]] = {
    "Images": (
        "jpg", "jpeg", "png", "gif", "bmp", "webp", "svg", "tif", "tiff",
        "heic", "heif", "avif", "ico", "psd", "raw", "cr2", "nef",
    ),
    "Documents": (
        "pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "txt", "rtf",
        "md", "csv", "odt", "ods", "odp", "epub", "mobi", "tex",
    ),
    "Videos": (
        "mp4", "mkv", "avi", "mov", "wmv", "flv", "webm", "m4v", "mpg",
        "mpeg", "3gp", "mts",
    ),
    "Audio": (
        "mp3", "wav", "flac", "aac", "ogg", "m4a", "wma", "opus", "mid", "midi",
    ),
    "Archives": (
        "zip", "rar", "7z", "tar", "gz", "bz2", "xz", "tgz", "iso", "cab",
    ),
    "Installers": ("exe", "msi", "msix", "appx", "msixbundle"),
    "Code": (
        "py", "js", "ts", "jsx", "tsx", "json", "html", "htm", "css", "scss",
        "c", "cpp", "h", "hpp", "java", "cs", "go", "rs", "rb", "php", "sh",
        "bat", "cmd", "ps1", "yml", "yaml", "xml", "sql", "ipynb", "toml",
    ),
}

_EXT_TO_CATEGORY = {
    ext: category
    for category, exts in CATEGORY_BY_EXT.items()
    for ext in exts
}

DUPLICATES_DIR = "_Duplicates"
IGNORED_NAMES = {"desktop.ini", "thumbs.db", ".ds_store"}
MAX_JOURNAL_RUNS = 20
HASH_CHUNK = 1024 * 1024  # 1 MiB


# --------------------------------------------------------------------------
# Data types
# --------------------------------------------------------------------------


@dataclass
class PlanItem:
    """One proposed move."""

    action: str          # "organize" | "duplicate"
    category: str        # target category folder name, or "Duplicate"
    src: Path
    dst: Path
    size: int
    note: str = ""
    keeper: str = ""     # for duplicates: file name of the copy that is kept

    def to_dict(self) -> dict:
        return {
            "action": self.action,
            "category": self.category,
            "src": str(self.src),
            "dst": str(self.dst),
            "size": self.size,
            "note": self.note,
            "keeper": self.keeper,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "PlanItem":
        return cls(
            action=data["action"],
            category=data["category"],
            src=Path(data["src"]),
            dst=Path(data["dst"]),
            size=int(data["size"]),
            note=data.get("note", ""),
            keeper=data.get("keeper", ""),
        )


@dataclass
class ScanResult:
    folder: Path
    items: list[PlanItem] = field(default_factory=list)
    scanned: int = 0          # top-level files examined
    untouched: int = 0        # files deliberately left alone
    organize_count: int = 0
    duplicate_count: int = 0
    duplicate_groups: int = 0
    total_bytes: int = 0
    group_by: str = "type"    # "type" (category folders) or "month" (YYYY-MM folders)


@dataclass
class ApplyResult:
    moved: int = 0
    bytes_moved: int = 0
    errors: list[str] = field(default_factory=list)
    moved_organize: int = 0
    moved_duplicates: int = 0


@dataclass
class UndoResult:
    restored: int = 0
    failed: int = 0
    messages: list[str] = field(default_factory=list)
    folder: str | None = None


# --------------------------------------------------------------------------
# Paths / helpers
# --------------------------------------------------------------------------


def data_dir() -> Path:
    """Folder for the undo journal (overridable for tests)."""
    override = os.environ.get("JANITOR_DATA_DIR")
    if override:
        return Path(override)
    base = os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / APP_NAME


def journal_file() -> Path:
    return data_dir() / "journal.json"


def human_size(num: float) -> str:
    """1536 -> '1.5 KB'."""
    step = 1024.0
    value = float(num)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < step or unit == "TB":
            if unit == "B":
                return f"{int(value)} B"
            return f"{value:.1f} {unit}"
        value /= step
    return f"{value:.1f} TB"


def category_for(filename: str) -> str | None:
    ext = Path(filename).suffix.lower().lstrip(".")
    return _EXT_TO_CATEGORY.get(ext) if ext else None


def validate_folder(folder: str | os.PathLike) -> Path:
    """Resolve and sanity-check a folder the user wants to tidy.

    Raises ValueError with a human-friendly message when it is not usable.
    """
    try:
        path = Path(folder).expanduser().resolve()
    except OSError as exc:
        raise ValueError(f"That path can't be read: {exc}") from exc
    if not path.exists():
        raise ValueError("That folder doesn't exist.")
    if not path.is_dir():
        raise ValueError("That's a file, not a folder. Pick a folder to tidy.")
    if path.parent == path:
        raise ValueError("That's the root of a drive — pick a normal folder instead.")
    windir = os.environ.get("WINDIR")
    if windir:
        try:
            path.relative_to(Path(windir).resolve())
        except ValueError:
            pass
        else:
            raise ValueError("That's a Windows system folder — pick something safer.")
    return path


def _file_digest(path: Path) -> str:
    """SHA-256 of a file. Uses the C-level `file_digest` helper when available (3.11+)."""
    with open(path, "rb") as handle:
        file_digest = getattr(hashlib, "file_digest", None)
        if file_digest is not None:
            return file_digest(handle, "sha256").hexdigest()
        digest = hashlib.sha256()
        while True:
            chunk = handle.read(HASH_CHUNK)
            if not chunk:
                break
            digest.update(chunk)
        return digest.hexdigest()


def _unique_path(desired: Path, reserved: set[str] | None = None) -> Path:
    """Return `desired`, or `name (1).ext`, `name (2).ext`... if taken."""
    reserved = reserved or set()

    def taken(candidate: Path) -> bool:
        return candidate.exists() or str(candidate).lower() in reserved

    if not taken(desired):
        return desired
    stem, suffix = desired.stem, desired.suffix
    counter = 1
    while True:
        candidate = desired.with_name(f"{stem} ({counter}){suffix}")
        if not taken(candidate):
            return candidate
        counter += 1


# --------------------------------------------------------------------------
# Scanning / planning
# --------------------------------------------------------------------------


def _duplicate_groups(
    entries: list[tuple[Path, int, float]],
    progress: ProgressFn | None = None,
) -> dict[Path, list[Path]]:
    """Map each redundant file to the copies it duplicates.

    `entries` holds (path, size, mtime) captured during the directory listing,
    so no file is stat-ed twice. Files are grouped by size first and only
    same-size candidates are hashed (SHA-256). Within a group of identical
    files the earliest-modified copy (then alphabetical) is kept.
    """
    by_size: dict[int, list[tuple[Path, int, float]]] = {}
    for entry in entries:
        by_size.setdefault(entry[1], []).append(entry)

    candidates = [entry for group in by_size.values() if len(group) > 1 for entry in group]
    if not candidates:
        return {}

    total = len(candidates)
    if progress:
        progress("hashing", 0, total)
    by_hash: dict[tuple[int, str], list[tuple[Path, int, float]]] = {}
    hashed = 0
    for path, size, _mtime in candidates:
        try:
            digest = _file_digest(path)
        except OSError:
            digest = None
        if digest is not None:
            by_hash.setdefault((size, digest), []).append((path, size, _mtime))
        hashed += 1
        if progress:
            progress("hashing", hashed, total)

    redundant: dict[Path, list[Path]] = {}
    for group in by_hash.values():
        if len(group) < 2:
            continue
        ordered = sorted(group, key=lambda e: (e[2], e[0].name.lower()))
        keeper = ordered[0][0]
        copies = [entry[0] for entry in ordered[1:]]
        for copy in copies:
            redundant[copy] = [keeper, *[c for c in copies if c is not copy]]
    return redundant


def scan_folder(
    folder: str | os.PathLike,
    *,
    group_by: str = "type",
    progress: ProgressFn | None = None,
) -> ScanResult:
    """Inspect a folder and return a preview plan. Touches nothing on disk.

    group_by="type"   files go to category folders (Images, Documents, ...);
                      files with unknown extensions are left alone.
    group_by="month"  every file goes to a YYYY-MM folder based on its
                      last-modified time (duplicates still go to _Duplicates).

    `progress(stage, done, total)` is called while hashing duplicate candidates.
    """
    if group_by not in GROUP_BY_CHOICES:
        raise ValueError(f"group_by must be one of {GROUP_BY_CHOICES}")
    root = validate_folder(folder)
    result = ScanResult(folder=root, group_by=group_by)

    # One stat per entry: size and mtime are reused for hashing, keeper choice and month grouping.
    # os.scandir's is_file() uses the directory entry type on Windows, so no extra stat is needed.
    entries: list[tuple[Path, int, float]] = []
    with os.scandir(root) as iterator:
        for dirent in sorted(iterator, key=lambda entry: entry.name.lower()):
            if dirent.name.startswith(".") or dirent.name.lower() in IGNORED_NAMES:
                continue
            try:
                if dirent.is_symlink() or not dirent.is_file(follow_symlinks=False):
                    continue
                stat = dirent.stat(follow_symlinks=False)
            except OSError:
                continue
            entries.append((Path(dirent.path), stat.st_size, stat.st_mtime))

    result.scanned = len(entries)
    redundant = _duplicate_groups(entries, progress)
    reserved: set[str] = set()
    organized: list[PlanItem] = []
    duplicates: list[PlanItem] = []

    for path, size, mtime in entries:
        if path in redundant:
            keeper = redundant[path][0]
            desired = root / DUPLICATES_DIR / path.name
            dst = _unique_path(desired, reserved)
            reserved.add(str(dst).lower())
            duplicates.append(
                PlanItem(
                    action="duplicate",
                    category="Duplicate",
                    src=path,
                    dst=dst,
                    size=size,
                    note=f"same content as {keeper.name}",
                    keeper=keeper.name,
                )
            )
            continue
        if group_by == "month":
            category = time.strftime("%Y-%m", time.localtime(mtime))
        else:
            category = category_for(path.name)
            if category is None:
                result.untouched += 1
                continue
        desired = root / category / path.name
        dst = _unique_path(desired, reserved)
        reserved.add(str(dst).lower())
        organized.append(
            PlanItem(action="organize", category=category, src=path, dst=dst, size=size)
        )

    organized.sort(key=lambda item: (item.category.lower(), item.src.name.lower()))
    duplicates.sort(key=lambda item: item.src.name.lower())
    result.items = organized + duplicates
    result.organize_count = len(organized)
    result.duplicate_count = len(duplicates)
    result.duplicate_groups = len({item.keeper for item in duplicates if item.keeper})
    result.total_bytes = sum(item.size for item in result.items)
    return result


def duplicate_groups(result: ScanResult) -> list[dict]:
    """Group a scan's duplicate items by the copy that will be kept.

    Each group is a dict with ``keeper`` (file name), ``copies`` (the
    :class:`PlanItem` objects that would be set aside), ``count`` and
    ``bytes`` (combined size of those copies). Groups are sorted by keeper
    name, case-insensitively.
    """
    grouped: dict[str, list[PlanItem]] = {}
    for item in result.items:
        if item.action != "duplicate":
            continue
        keeper = item.keeper
        if not keeper and item.note.startswith("same content as "):
            keeper = item.note[len("same content as "):]
        grouped.setdefault(keeper or "?", []).append(item)
    groups = [
        {
            "keeper": keeper,
            "copies": copies,
            "count": len(copies),
            "bytes": sum(copy.size for copy in copies),
        }
        for keeper, copies in grouped.items()
    ]
    groups.sort(key=lambda group: group["keeper"].lower())
    return groups


# --------------------------------------------------------------------------
# Journal
# --------------------------------------------------------------------------


def _load_journal() -> list[dict]:
    path = journal_file()
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    runs = data.get("runs", []) if isinstance(data, dict) else []
    return [run for run in runs if isinstance(run, dict) and run.get("moves")]


def _save_journal(runs: list[dict]) -> None:
    path = journal_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps({"runs": runs[-MAX_JOURNAL_RUNS:]}, indent=2), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        # A missing journal only costs undo history; never fail a move over it.
        pass


def undo_info() -> dict | None:
    """Peek at the most recent run that can still be undone."""
    runs = _load_journal()
    if not runs:
        return None
    last = runs[-1]
    return {
        "id": str(last.get("id", "")),
        "count": len(last.get("moves", [])),
        "bytes": sum(int(m.get("size", 0)) for m in last.get("moves", [])),
        "folder": last.get("folder", ""),
        "ts": float(last.get("ts", 0.0)),
    }


def history() -> list[dict]:
    """All saved runs, newest first, with their moves (for the History page).

    The journal can contain at most :data:`MAX_JOURNAL_RUNS` entries. A corrupt
    or missing journal yields an empty list.
    """
    result: list[dict] = []
    for run in reversed(_load_journal()):
        raw_moves = run.get("moves", [])
        moves: list[dict] = []
        for move in raw_moves:
            if not isinstance(move, dict):
                continue
            moves.append(
                {
                    "src": str(move.get("src", "")),
                    "dst": str(move.get("dst", "")),
                    "action": str(move.get("action", "organize")),
                    "category": str(move.get("category", "")),
                    "size": int(move.get("size", 0) or 0),
                }
            )
        result.append(
            {
                "id": str(run.get("id", "")),
                "ts": float(run.get("ts", 0.0) or 0.0),
                "folder": str(run.get("folder", "")),
                "count": len(moves),
                "bytes": sum(move["size"] for move in moves),
                "moves": moves,
            }
        )
    return result


# --------------------------------------------------------------------------
# Apply / undo
# --------------------------------------------------------------------------


def _cleanup_empty_dirs(start: Path, stop: Path) -> None:
    """Remove `start` and its parents while they are empty, stopping at `stop`."""
    current = start
    stop = stop.resolve()
    while True:
        try:
            if current.resolve() == stop:
                return
            current.rmdir()  # only succeeds when empty
        except OSError:
            return
        if current.parent == current:
            return
        current = current.parent


def apply_items(
    folder: str | os.PathLike,
    items: list[PlanItem],
    *,
    progress: ApplyProgressFn | None = None,
) -> ApplyResult:
    """Move the selected items. Records successful moves so they can be undone.

    `progress(done, total)` is called after each item has been handled.
    """
    root = validate_folder(folder)
    result = ApplyResult()
    moves: list[dict] = []
    total = len(items)

    for index, item in enumerate(items, start=1):
        try:
            src = Path(item.src)
            try:
                if src.parent != root:
                    raise ValueError("file is not directly inside the chosen folder")
                if not src.is_file():
                    raise FileNotFoundError("file no longer exists")
                # Re-validate destination now; the folder may have changed since scanning.
                desired = Path(item.dst)
                try:
                    rel_dst = desired.relative_to(root)
                except ValueError as exc:
                    raise ValueError("destination is outside the chosen folder") from exc
                if ".." in rel_dst.parts:
                    raise ValueError("destination is outside the chosen folder")
                final_dst = _unique_path(desired)
                final_dst.parent.mkdir(parents=True, exist_ok=True)
                size = src.stat().st_size
                shutil.move(str(src), str(final_dst))
            except Exception as exc:  # noqa: BLE001 - report every failure per file
                result.errors.append(f"{src.name}: {exc}")
                continue

            result.moved += 1
            result.bytes_moved += size
            if item.action == "duplicate":
                result.moved_duplicates += 1
            else:
                result.moved_organize += 1
            moves.append(
                {
                    "src": str(src.relative_to(root)),
                    "dst": str(final_dst.relative_to(root)),
                    "action": item.action,
                    "category": item.category,
                    "size": size,
                }
            )
        finally:
            if progress:
                progress(index, total)

    if moves:
        runs = _load_journal()
        runs.append(
            {
                "id": uuid.uuid4().hex[:12],
                "ts": time.time(),
                "folder": str(root),
                "moves": moves,
            }
        )
        _save_journal(runs)
    return result


def undo_last() -> UndoResult:
    """Undo the most recent run. Conflicting restores are reported, not forced."""
    result = UndoResult()
    runs = _load_journal()
    if not runs:
        return result

    run = runs.pop()
    folder = Path(run.get("folder", ""))
    result.folder = str(folder)
    leftover: list[dict] = []

    for move in reversed(run.get("moves", [])):
        src = folder / move["src"]
        dst = folder / move["dst"]
        try:
            if src.exists():
                raise FileExistsError(f"{move['src']} already exists in the folder")
            if not dst.is_file():
                raise FileNotFoundError(f"{move['dst']} is missing")
            src.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(dst), str(src))
        except Exception as exc:  # noqa: BLE001
            result.failed += 1
            result.messages.append(str(exc))
            leftover.append(move)
            continue
        result.restored += 1
        _cleanup_empty_dirs(dst.parent, folder)

    if leftover:
        # Keep unresolved moves so the user can retry after fixing the conflict.
        runs.append({**run, "moves": list(reversed(leftover))})
    _save_journal(runs)
    return result
