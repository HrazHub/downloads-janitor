"""Tests for tools.patch_bootloader (build-time environment prefix rename)."""

from __future__ import annotations

import struct
import tempfile
import unittest
from pathlib import Path

from tools import patch_bootloader as pb


def make_pe(section_data: bytes, overlay: bytes = b"") -> bytes:
    pe_offset = 0x80
    headers_size = 0x200
    data = bytearray(headers_size)
    data[0:2] = b"MZ"
    struct.pack_into("<I", data, 0x3C, pe_offset)
    data[pe_offset : pe_offset + 4] = b"PE\0\0"
    struct.pack_into("<HH", data, pe_offset + 4, 0x8664, 1)
    struct.pack_into("<H", data, pe_offset + 20, 240)
    optional = pe_offset + 24
    struct.pack_into("<H", data, optional, 0x20B)
    struct.pack_into("<I", data, optional + 60, headers_size)
    section = optional + 240
    data[section : section + 8] = b".text\0\0\0"
    struct.pack_into("<II", data, section + 8, len(section_data), 0x1000)
    struct.pack_into("<II", data, section + 16, len(section_data), headers_size)
    return bytes(data) + section_data + overlay


class PatchBytesTests(unittest.TestCase):
    def test_renames_only_bootloader_variables_and_keeps_length(self):
        section = b"\0_PYI_APPLICATION_HOME_DIR\0_PYI_PARENT_PROCESS_LEVEL\0"
        overlay = b"archive _PYI_ARCHIVE_FILE stays untouched"
        original = make_pe(section, overlay)
        patched, count = pb.patch_bytes(original)
        self.assertEqual(count, 2)
        self.assertEqual(len(patched), len(original))
        self.assertIn(b"_DJN_APPLICATION_HOME_DIR", patched)
        self.assertIn(b"_DJN_PARENT_PROCESS_LEVEL", patched)
        self.assertNotIn(b"_PYI_", patched[: len(original) - len(overlay)])
        self.assertIn(b"_PYI_ARCHIVE_FILE", patched[-len(overlay) :])
        self.assertEqual(patched[-len(overlay) :], overlay)

    def test_non_pe_is_rejected(self):
        with self.assertRaises(pb.BootloaderPatchError):
            pb.patch_bytes(b"not an executable")

    def test_truncated_pe_is_rejected(self):
        with self.assertRaises(pb.BootloaderPatchError):
            pb.patch_bytes(b"MZ" + b"\0" * 10)

    def test_no_variables_is_an_error(self):
        with self.assertRaises(pb.BootloaderPatchError):
            pb.patch_bytes(make_pe(b"no bootstrap variables here"))

    def test_section_outside_file_is_rejected(self):
        data = bytearray(make_pe(b"x" * 16))
        section_table = 0x80 + 24 + 240
        struct.pack_into("<I", data, section_table + 16, 0xFFFFFF)
        with self.assertRaises(pb.BootloaderPatchError):
            pb.patch_bytes(bytes(data))

    def test_patch_file_rewrites_atomically(self):
        tmp = Path(tempfile.mkdtemp(prefix="janitor_patch_test_"))
        try:
            target = tmp / "app.exe"
            target.write_bytes(make_pe(b"_PYI_PARENT_PROCESS_LEVEL\0", b"tail"))
            count = pb.patch_file(target)
            self.assertEqual(count, 1)
            self.assertIn(b"_DJN_PARENT_PROCESS_LEVEL", target.read_bytes())
            self.assertEqual(list(tmp.iterdir()), [target])
        finally:
            for child in tmp.iterdir():
                child.unlink()
            tmp.rmdir()


if __name__ == "__main__":
    unittest.main()
