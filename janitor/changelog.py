"""Changelog loading, parsing and line styling (UI-independent).

The release history lives in ``CHANGELOG.md`` at the repo root, written in a
small subset of Markdown (Keep a Changelog style). It is bundled into the exe
by ``build.ps1`` and rendered by the in-app changelog window.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

CHANGELOG_FILE = "CHANGELOG.md"

# "## [1.0.2] - 2026-12-28" (brackets and the date are optional; a leading "v" is allowed)
_VERSION_RE = re.compile(
    r"^##\s+\[?v?(?P<version>\d+\.\d+(?:\.\d+)?[^\]\s]*)\]?(?:\s+[-\u2013\u2014]\s*(?P<date>.+?))?\s*$"
)
_SECTION_RE = re.compile(r"^#{3,6}\s+(?P<title>.+?)\s*#*\s*$")
_BULLET_RE = re.compile(r"^\s*[-*+]\s+(?P<text>.*)$")
_TITLE_RE = re.compile(r"^#\s+")

# Inline markup: **bold**, `code`, *italic*, [label](url)
_INLINE_RE = re.compile(
    r"\*\*(?P<bold>.+?)\*\*"
    r"|`(?P<code>[^`]+)`"
    r"|\*(?P<italic>[^*\s][^*]*?)\*"
    r"|\[(?P<link_text>[^\]]+)\]\((?P<link_url>[^)\s]+)\)"
)


def changelog_path() -> Path:
    """Where CHANGELOG.md lives: inside the PyInstaller bundle, or the repo root in a checkout."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / CHANGELOG_FILE
    return Path(__file__).resolve().parent.parent / CHANGELOG_FILE


def load_changelog(path: str | Path | None = None) -> str:
    """Return the raw changelog Markdown, or "" when it can't be read."""
    target = Path(path) if path is not None else changelog_path()
    try:
        return target.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


@dataclass
class Release:
    """One version section of the changelog."""

    version: str
    date: str = ""
    lines: list[str] = field(default_factory=list)

    @property
    def body(self) -> str:
        return "\n".join(self.lines).strip()


def parse_releases(text: str) -> list[Release]:
    """Split changelog Markdown into releases, in the order they appear (newest first)."""
    releases: list[Release] = []
    current: Release | None = None
    for line in text.splitlines():
        match = _VERSION_RE.match(line.strip())
        if match:
            current = Release(version=match.group("version"), date=(match.group("date") or "").strip())
            releases.append(current)
        elif current is not None:
            current.lines.append(line)
    for release in releases:
        while release.lines and not release.lines[0].strip():
            release.lines.pop(0)
        while release.lines and not release.lines[-1].strip():
            release.lines.pop()
    return releases


def find_release(releases: list[Release], version: str) -> Release | None:
    """Look up one release by version string ("1.0.2" or "v1.0.2")."""
    wanted = version.strip().lstrip("vV")
    for release in releases:
        if release.version == wanted:
            return release
    return None


def inline_spans(text: str) -> list[tuple[str, str, str | None]]:
    """Split one line into ``(style, text, url)`` spans.

    Styles: ``plain``, ``bold``, ``italic``, ``code``, ``bold_code`` (code
    nested inside bold) and ``link`` (links carry their URL). Anything that
    isn't recognised markup is kept verbatim.
    """
    spans: list[tuple[str, str, str | None]] = []
    pos = 0
    for match in _INLINE_RE.finditer(text):
        if match.start() > pos:
            spans.append(("plain", text[pos : match.start()], None))
        if match.group("bold") is not None:
            # Let `code` sit inside **bold** instead of keeping its backticks.
            for index, part in enumerate(match.group("bold").split("`")):
                if part:
                    spans.append(("bold_code" if index % 2 else "bold", part, None))
        elif match.group("code") is not None:
            spans.append(("code", match.group("code"), None))
        elif match.group("italic") is not None:
            spans.append(("italic", match.group("italic"), None))
        else:
            spans.append(("link", match.group("link_text"), match.group("link_url")))
        pos = match.end()
    if pos < len(text):
        spans.append(("plain", text[pos:], None))
    return spans


def classify_lines(text: str, current_version: str | None = None) -> list[tuple[str, str]]:
    """Turn changelog Markdown into ``(kind, text)`` display lines.

    Kinds: ``intro`` (text before the first release), ``version`` /
    ``version_current`` (a release heading, preformatted), ``section``
    ("Added", "Fixed", ...), ``bullet``, ``text`` and ``blank``.
    Lines still contain inline Markdown; run them through :func:`inline_spans`.
    The H1 title is skipped, and blank lines are collapsed/trimmed.
    """
    blocks: list[tuple[str, str]] = []
    seen_release = False
    for raw in text.splitlines():
        line = raw.rstrip()
        stripped = line.strip()
        if _TITLE_RE.match(stripped):
            continue
        version = _VERSION_RE.match(stripped)
        if version:
            seen_release = True
            label = f"v{version.group('version')}"
            date = (version.group("date") or "").strip()
            if date:
                label += f"  \u00b7  {date}"
            if current_version and version.group("version") == current_version.lstrip("vV"):
                label += "  \u00b7  installed"
                blocks.append(("version_current", label))
            else:
                blocks.append(("version", label))
            continue
        if not seen_release:
            if stripped:
                blocks.append(("intro", stripped))
            continue
        if not stripped:
            if blocks and blocks[-1][0] != "blank" and blocks[-1][0] not in ("intro",):
                blocks.append(("blank", ""))
            continue
        section = _SECTION_RE.match(stripped)
        if section:
            blocks.append(("section", section.group("title")))
            continue
        bullet = _BULLET_RE.match(line)
        if bullet:
            blocks.append(("bullet", bullet.group("text").strip()))
            continue
        blocks.append(("text", stripped))
    while blocks and blocks[-1][0] == "blank":
        blocks.pop()
    return blocks
