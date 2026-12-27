"""Rename the PyInstaller bootloader's private environment variables in a built exe.

Why: in one-file mode the PyInstaller bootloader (parent process) extracts the
bundle to ``%TEMP%\\_MEIxxxxxx`` and tells its re-executed child (the app) where
to find it through environment variables named ``_PYI_APPLICATION_HOME_DIR`` /
``_PYI_ARCHIVE_FILE`` / ``_PYI_PARENT_PROCESS_LEVEL``. Those variables stay in
the app's environment, so any process it starts -- including the PowerShell
update helper -- inherits them, and so does the *newly updated* app the helper
launches. The new exe then believes it is a child of an old bootloader, skips
extraction, and fails with::

    Failed to load Python DLL '...\\_MEIxxxxxx\\python312.dll'.
    LoadLibrary: The specified module could not be found.

Renaming the private prefix from ``_PYI_`` to ``_DJN_`` (same length, so the
binary layout is unchanged) makes new builds ignore stale ``_PYI_*`` variables
left over from older versions, while parent and child of the new build still
find each other through ``_DJN_*``. ``janitor/updater.py`` also strips these
variables before spawning its helper, so helpers spawned by new builds don't
leak them either.

Usage:  python tools/patch_bootloader.py dist\\DownloadsJanitor.exe
"""

from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

OLD_PREFIX = b"_PYI_"
NEW_PREFIX = b"_DJN_"
assert len(OLD_PREFIX) == len(NEW_PREFIX)


class BootloaderPatchError(Exception):
    """The file is not a PE image we can safely patch."""


def bootloader_end(data: bytes) -> int:
    """Return the file offset where the appended PyInstaller archive begins.

    That is the end of the PE image: headers plus every section's raw data.
    Only bytes before this offset belong to the bootloader.
    """
    if len(data) < 0x40 or data[:2] != b"MZ":
        raise BootloaderPatchError("not an MZ executable")
    pe_offset = struct.unpack_from("<I", data, 0x3C)[0]
    if pe_offset + 24 > len(data) or data[pe_offset : pe_offset + 4] != b"PE\0\0":
        raise BootloaderPatchError("missing PE signature")
    _machine, section_count = struct.unpack_from("<HH", data, pe_offset + 4)
    optional_size = struct.unpack_from("<H", data, pe_offset + 20)[0]
    optional = pe_offset + 24
    if optional_size < 64 or optional + optional_size > len(data):
        raise BootloaderPatchError("truncated optional header")
    magic = struct.unpack_from("<H", data, optional)[0]
    if magic not in (0x10B, 0x20B):
        raise BootloaderPatchError(f"unknown optional header magic 0x{magic:x}")
    size_of_headers = struct.unpack_from("<I", data, optional + 60)[0]
    sections = optional + optional_size
    if not (0 < section_count < 256) or sections + section_count * 40 > len(data):
        raise BootloaderPatchError("invalid section table")
    end = size_of_headers
    for index in range(section_count):
        entry = sections + index * 40
        raw_size, raw_pointer = struct.unpack_from("<II", data, entry + 16)
        if raw_size:
            end = max(end, raw_pointer + raw_size)
    if not (0 < end <= len(data)):
        raise BootloaderPatchError("section data lies outside the file")
    return end


def patch_bytes(data: bytes) -> tuple[bytes, int]:
    """Replace ``_PYI_`` with ``_DJN_`` in the bootloader region only."""
    end = bootloader_end(data)
    bootloader = data[:end]
    count = bootloader.count(OLD_PREFIX)
    if count == 0:
        raise BootloaderPatchError(
            "no _PYI_ environment variables found in the bootloader (already patched, or PyInstaller changed?)"
        )
    patched = bootloader.replace(OLD_PREFIX, NEW_PREFIX) + data[end:]
    assert len(patched) == len(data)
    return patched, count


def patch_file(path: str | os.PathLike[str]) -> int:
    target = Path(path)
    original = target.read_bytes()
    patched, count = patch_bytes(original)
    temp = target.with_name(target.name + ".patch-tmp")
    temp.write_bytes(patched)
    os.replace(temp, target)
    return count


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python tools/patch_bootloader.py <path-to-exe>", file=sys.stderr)
        return 2
    path = Path(argv[1])
    try:
        count = patch_file(path)
    except (OSError, BootloaderPatchError) as exc:
        print(f"bootloader patch failed: {exc}", file=sys.stderr)
        return 1
    print(f"Patched bootloader environment prefix in {path} ({count} references)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
