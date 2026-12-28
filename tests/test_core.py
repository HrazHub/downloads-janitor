"""Unit tests for janitor.core. Run: python -m unittest discover -s tests -v"""

from __future__ import annotations

import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path

from janitor import core


def json_loads(path: Path) -> dict:
    import json

    return json.loads(path.read_text(encoding="utf-8"))


def json_dumps(data: dict) -> str:
    import json

    return json.dumps(data)


class JanitorTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="janitor_test_"))
        self.downloads = self.tmp / "Downloads"
        self.downloads.mkdir()
        self.data = self.tmp / "appdata"
        self._old_data = os.environ.get("JANITOR_DATA_DIR")
        os.environ["JANITOR_DATA_DIR"] = str(self.data)

    def tearDown(self) -> None:
        if self._old_data is None:
            os.environ.pop("JANITOR_DATA_DIR", None)
        else:
            os.environ["JANITOR_DATA_DIR"] = self._old_data
        shutil.rmtree(self.tmp, ignore_errors=True)

    def make(self, name: str, content: bytes | None = None, mtime: float | None = None) -> Path:
        # Default content is unique per file so unrelated fixtures never look like duplicates.
        if content is None:
            content = f"content of {name}".encode()
        path = self.downloads / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        if mtime is not None:
            os.utime(path, (mtime, mtime))
        return path

    def names(self, folder: Path) -> set[str]:
        return {p.name for p in folder.iterdir()}


class ScanTests(JanitorTestCase):
    def test_categories_and_unknown_extensions(self) -> None:
        for name in ("photo.JPG", "report.pdf", "clip.mp4", "song.mp3", "pack.zip", "setup.exe", "script.py"):
            self.make(name)
        self.make("mystery.xyz")
        self.make("noextension")
        self.make(".hidden")

        plan = core.scan_folder(self.downloads)
        by_src = {item.src.name: item for item in plan.items}
        self.assertEqual(by_src["photo.JPG"].category, "Images")
        self.assertEqual(by_src["report.pdf"].category, "Documents")
        self.assertEqual(by_src["clip.mp4"].category, "Videos")
        self.assertEqual(by_src["song.mp3"].category, "Audio")
        self.assertEqual(by_src["pack.zip"].category, "Archives")
        self.assertEqual(by_src["setup.exe"].category, "Installers")
        self.assertEqual(by_src["script.py"].category, "Code")
        self.assertNotIn("mystery.xyz", by_src)
        self.assertNotIn("noextension", by_src)
        self.assertEqual(plan.organize_count, 7)
        self.assertEqual(plan.untouched, 2)
        self.assertEqual(plan.scanned, 9)  # hidden files are skipped entirely
        # Scan must not change anything on disk.
        self.assertIn("photo.JPG", self.names(self.downloads))
        self.assertFalse((self.downloads / "Images").exists())

    def test_duplicates_keep_oldest_and_set_aside_copies(self) -> None:
        self.make("original.jpg", b"same-bytes", mtime=1_600_000_000)
        self.make("copy one.jpg", b"same-bytes", mtime=1_600_000_100)
        self.make("copy two.jpg", b"same-bytes", mtime=1_600_000_200)
        self.make("different.jpg", b"other-bytes", mtime=1_600_000_000)

        plan = core.scan_folder(self.downloads)
        dupes = sorted(item.src.name for item in plan.items if item.action == "duplicate")
        self.assertEqual(dupes, ["copy one.jpg", "copy two.jpg"])
        org = [item for item in plan.items if item.action == "organize"]
        self.assertEqual({item.src.name for item in org}, {"original.jpg", "different.jpg"})
        for item in plan.items:
            if item.action == "duplicate":
                self.assertTrue(str(item.dst).endswith(str(Path("_Duplicates") / item.src.name)))
                self.assertIn("original.jpg", item.note)

    def test_same_content_different_sizes_never_grouped(self) -> None:
        self.make("a.txt", b"abc")
        self.make("b.txt", b"abcabc")
        plan = core.scan_folder(self.downloads)
        self.assertEqual(plan.duplicate_count, 0)
        self.assertEqual(plan.organize_count, 2)

    def test_destination_name_collision_gets_suffix(self) -> None:
        self.make("report.pdf", b"new")
        self.make("Documents/report.pdf", b"already here")
        self.make("Documents/report (1).pdf", b"also here")
        plan = core.scan_folder(self.downloads)
        item = plan.items[0]
        self.assertEqual(item.dst.name, "report (2).pdf")
        self.assertEqual(item.dst.parent.name, "Documents")

    def test_existing_folders_are_never_scanned_as_sources(self) -> None:
        self.make("Images/inner.png", b"inner")
        self.make("loose.png", b"loose")
        plan = core.scan_folder(self.downloads)
        self.assertEqual([item.src.name for item in plan.items], ["loose.png"])

    def test_duplicate_detection_spans_unknown_extensions(self) -> None:
        self.make("a.bin", b"blob", mtime=100)
        self.make("b.bin", b"blob", mtime=200)
        plan = core.scan_folder(self.downloads)
        self.assertEqual(plan.duplicate_count, 1)
        self.assertEqual(plan.untouched, 1)  # the keeper is left where it is
        self.assertEqual([i.src.name for i in plan.items], ["b.bin"])

    def test_empty_folder(self) -> None:
        plan = core.scan_folder(self.downloads)
        self.assertEqual(plan.items, [])
        self.assertEqual(plan.scanned, 0)

    def test_duplicate_groups_expose_keeper_and_copies(self) -> None:
        self.make("original.jpg", b"same", mtime=1_600_000_000)
        self.make("copy one.jpg", b"same", mtime=1_600_000_100)
        self.make("copy two.jpg", b"same", mtime=1_600_000_200)
        self.make("alpha.txt", b"pair", mtime=1_600_000_000)
        self.make("beta.txt", b"pair", mtime=1_600_000_050)
        plan = core.scan_folder(self.downloads)
        self.assertEqual(plan.duplicate_count, 3)
        self.assertEqual(plan.duplicate_groups, 2)
        groups = core.duplicate_groups(plan)
        self.assertEqual([group["keeper"] for group in groups], ["alpha.txt", "original.jpg"])
        by_keeper = {group["keeper"]: group for group in groups}
        self.assertEqual(by_keeper["original.jpg"]["count"], 2)
        self.assertEqual(by_keeper["original.jpg"]["bytes"], 8)
        self.assertEqual(
            sorted(copy.src.name for copy in by_keeper["original.jpg"]["copies"]),
            ["copy one.jpg", "copy two.jpg"],
        )
        duplicates = {item.src.name: item for item in plan.items if item.action == "duplicate"}
        self.assertEqual(duplicates["copy two.jpg"].keeper, "original.jpg")
        self.assertEqual(duplicates["beta.txt"].keeper, "alpha.txt")
        organized = [item for item in plan.items if item.action == "organize"]
        self.assertTrue(all(item.keeper == "" for item in organized))

    def test_duplicate_groups_fall_back_to_note_and_serialise_keeper(self) -> None:
        self.make("a.bin", b"blob", mtime=100)
        self.make("b.bin", b"blob", mtime=200)
        plan = core.scan_folder(self.downloads)
        duplicate = next(item for item in plan.items if item.action == "duplicate")
        legacy = core.PlanItem(
            "duplicate", "Duplicate", duplicate.src, duplicate.dst, duplicate.size, note="same content as a.bin"
        )
        groups = core.duplicate_groups(core.ScanResult(folder=self.downloads, items=[legacy]))
        self.assertEqual(groups[0]["keeper"], "a.bin")
        self.assertEqual(core.duplicate_groups(core.ScanResult(folder=self.downloads)), [])

        data = duplicate.to_dict()
        self.assertEqual(data["keeper"], "a.bin")
        self.assertEqual(core.PlanItem.from_dict(data), duplicate)
        without_keeper = {key: value for key, value in data.items() if key != "keeper"}
        self.assertEqual(core.PlanItem.from_dict(without_keeper).keeper, "")


class ValidationTests(JanitorTestCase):
    def test_rejects_missing_file_and_windows_dir(self) -> None:
        with self.assertRaises(ValueError):
            core.validate_folder(self.tmp / "nope")
        with self.assertRaises(ValueError):
            core.validate_folder(self.downloads / "file.txt")
        (self.downloads / "file.txt").write_text("x")
        with self.assertRaises(ValueError):
            core.validate_folder(self.downloads / "file.txt")
        root = Path(self.tmp.anchor)
        with self.assertRaises(ValueError):
            core.validate_folder(root)
        windir = os.environ.get("WINDIR")
        if windir:
            with self.assertRaises(ValueError):
                core.validate_folder(windir)


class ApplyUndoTests(JanitorTestCase):
    def test_apply_moves_files_and_undo_restores_everything(self) -> None:
        files = {
            "photo.jpg": b"jpeg-data",
            "report.pdf": b"pdf-data",
            "dup1.txt": b"same",
            "dup2.txt": b"same",
            "mystery.xyz": b"leave me",
        }
        for name, content in files.items():
            self.make(name, content)
        plan = core.scan_folder(self.downloads)
        result = core.apply_items(self.downloads, plan.items)

        self.assertEqual(result.errors, [])
        self.assertEqual(result.moved, len(plan.items))
        self.assertEqual(result.moved_duplicates, 1)
        self.assertTrue((self.downloads / "Images" / "photo.jpg").is_file())
        self.assertTrue((self.downloads / "Documents" / "report.pdf").is_file())
        # Oldest of the two dupes (dup1.txt) is kept and filed normally; dup2.txt is set aside.
        self.assertTrue((self.downloads / "Documents" / "dup1.txt").is_file())
        self.assertTrue((self.downloads / "_Duplicates" / "dup2.txt").is_file())
        self.assertTrue((self.downloads / "mystery.xyz").is_file())
        # Nothing was lost.
        for name, content in files.items():
            matches = [p for p in self.downloads.rglob("*") if p.is_file() and p.read_bytes() == content]
            self.assertTrue(matches, f"content of {name} vanished")

        info = core.undo_info()
        self.assertIsNotNone(info)
        self.assertEqual(info["count"], 4)

        undo = core.undo_last()
        self.assertEqual(undo.failed, 0)
        self.assertEqual(undo.restored, 4)
        self.assertEqual(self.names(self.downloads), set(files))
        for name, content in files.items():
            self.assertEqual((self.downloads / name).read_bytes(), content)
        # Created folders were cleaned up.
        self.assertFalse((self.downloads / "Images").exists())
        self.assertFalse((self.downloads / "Documents").exists())
        self.assertFalse((self.downloads / "_Duplicates").exists())
        self.assertIsNone(core.undo_info())

    def test_apply_only_selected_items(self) -> None:
        self.make("a.png", b"a")
        self.make("b.png", b"b")
        plan = core.scan_folder(self.downloads)
        result = core.apply_items(self.downloads, [plan.items[0]])
        self.assertEqual(result.moved, 1)
        self.assertTrue((self.downloads / "Images" / "a.png").exists())
        self.assertTrue((self.downloads / "b.png").exists())

    def test_destination_created_after_scan_is_not_overwritten(self) -> None:
        self.make("photo.jpg", b"new content")
        plan = core.scan_folder(self.downloads)
        (self.downloads / "Images").mkdir()
        (self.downloads / "Images" / "photo.jpg").write_bytes(b"precious")
        result = core.apply_items(self.downloads, plan.items)
        self.assertEqual(result.errors, [])
        self.assertEqual((self.downloads / "Images" / "photo.jpg").read_bytes(), b"precious")
        self.assertEqual((self.downloads / "Images" / "photo (1).jpg").read_bytes(), b"new content")

    def test_missing_source_is_reported_and_others_continue(self) -> None:
        self.make("a.png", b"a")
        b = self.make("b.png", b"b")
        plan = core.scan_folder(self.downloads)
        b.unlink()
        result = core.apply_items(self.downloads, plan.items)
        self.assertEqual(result.moved, 1)
        self.assertEqual(len(result.errors), 1)
        self.assertIn("b.png", result.errors[0])
        self.assertTrue((self.downloads / "Images" / "a.png").exists())

    def test_items_outside_folder_are_rejected(self) -> None:
        outside = self.tmp / "outside.txt"
        outside.write_bytes(b"nope")
        item = core.PlanItem("organize", "Documents", outside, self.downloads / "Documents" / "outside.txt", 4)
        result = core.apply_items(self.downloads, [item])
        self.assertEqual(result.moved, 0)
        self.assertEqual(len(result.errors), 1)
        self.assertTrue(outside.exists())

    def test_undo_conflict_is_reported_and_kept_for_retry(self) -> None:
        self.make("photo.jpg", b"data")
        plan = core.scan_folder(self.downloads)
        core.apply_items(self.downloads, plan.items)
        # User puts a new file at the original location before undoing.
        (self.downloads / "photo.jpg").write_bytes(b"new file")
        undo = core.undo_last()
        self.assertEqual(undo.restored, 0)
        self.assertEqual(undo.failed, 1)
        self.assertEqual((self.downloads / "photo.jpg").read_bytes(), b"new file")
        self.assertTrue((self.downloads / "Images" / "photo.jpg").exists())
        # Still available to retry once the conflict is removed.
        self.assertEqual(core.undo_info()["count"], 1)
        (self.downloads / "photo.jpg").unlink()
        retry = core.undo_last()
        self.assertEqual(retry.restored, 1)
        self.assertEqual((self.downloads / "photo.jpg").read_bytes(), b"data")

    def test_multiple_runs_undo_one_at_a_time(self) -> None:
        self.make("a.png", b"a")
        first = core.scan_folder(self.downloads)
        core.apply_items(self.downloads, first.items)
        self.make("b.pdf", b"b")
        second = core.scan_folder(self.downloads)
        core.apply_items(self.downloads, second.items)
        self.assertEqual(core.undo_info()["count"], 1)
        core.undo_last()
        self.assertTrue((self.downloads / "b.pdf").exists())
        self.assertFalse((self.downloads / "Documents" / "b.pdf").exists())
        self.assertTrue((self.downloads / "Images" / "a.png").exists())  # first run still applied
        self.assertEqual(core.undo_info()["count"], 1)
        core.undo_last()
        self.assertTrue((self.downloads / "a.png").exists())
        self.assertFalse((self.downloads / "Images").exists())
        self.assertIsNone(core.undo_info())

    def test_corrupt_journal_is_ignored(self) -> None:
        self.data.mkdir(parents=True, exist_ok=True)
        (self.data / "journal.json").write_text("{not json", encoding="utf-8")
        self.assertIsNone(core.undo_info())
        undo = core.undo_last()
        self.assertEqual(undo.restored, 0)

    def test_human_size(self) -> None:
        self.assertEqual(core.human_size(0), "0 B")
        self.assertEqual(core.human_size(1023), "1023 B")
        self.assertEqual(core.human_size(1024), "1.0 KB")
        self.assertEqual(core.human_size(5 * 1024 * 1024), "5.0 MB")


class HistoryTests(JanitorTestCase):
    def test_history_lists_runs_newest_first_with_moves(self) -> None:
        self.make("a.png", b"a")
        first = core.apply_items(self.downloads, core.scan_folder(self.downloads).items)
        self.assertEqual(first.moved, 1)
        self.make("b.pdf", b"bb")
        self.make("c.txt", b"cc")
        second = core.apply_items(self.downloads, core.scan_folder(self.downloads).items)
        self.assertEqual(second.moved, 2)

        runs = core.history()
        self.assertEqual(len(runs), 2)
        self.assertEqual([run["count"] for run in runs], [2, 1])
        self.assertEqual([run["bytes"] for run in runs], [4, 1])
        # validate_folder() resolves the path (expands 8.3 names on CI runners).
        resolved = core.validate_folder(self.downloads)
        self.assertTrue(all(Path(run["folder"]) == resolved for run in runs))
        self.assertTrue(all(run["id"] for run in runs))
        self.assertEqual(core.undo_info()["id"], runs[0]["id"])

        moves = {Path(move["src"]).name: move for move in runs[0]["moves"]}
        self.assertEqual(set(moves), {"b.pdf", "c.txt"})
        self.assertEqual(moves["b.pdf"]["action"], "organize")
        self.assertEqual(moves["b.pdf"]["size"], 2)
        self.assertEqual(Path(moves["b.pdf"]["dst"]).parent.name, "Documents")

        core.undo_last()
        remaining = core.history()
        self.assertEqual([run["id"] for run in remaining], [runs[1]["id"]])
        core.undo_last()
        self.assertEqual(core.history(), [])

    def test_history_keeps_duplicate_action_and_skips_bad_moves(self) -> None:
        self.make("one.txt", b"same", mtime=100)
        self.make("two.txt", b"same", mtime=200)
        plan = core.scan_folder(self.downloads)
        core.apply_items(self.downloads, plan.items)
        runs = core.history()
        self.assertEqual(runs[0]["count"], 2)
        actions = {Path(move["src"]).name: move["action"] for move in runs[0]["moves"]}
        self.assertEqual(actions, {"one.txt": "organize", "two.txt": "duplicate"})

        journal = self.data / "journal.json"
        data = json_loads(journal)
        data["runs"][0]["moves"].append("not a move")
        journal.write_text(json_dumps(data), encoding="utf-8")
        cleaned = core.history()
        self.assertEqual(cleaned[0]["count"], 2)

    def test_history_on_missing_or_corrupt_journal(self) -> None:
        self.assertEqual(core.history(), [])
        self.data.mkdir(parents=True, exist_ok=True)
        (self.data / "journal.json").write_text("{broken", encoding="utf-8")
        self.assertEqual(core.history(), [])


class MonthGroupingTests(JanitorTestCase):
    @staticmethod
    def _ts(year: int, month: int, day: int) -> float:
        return time.mktime((year, month, day, 12, 0, 0, 0, 0, -1))

    def test_default_grouping_is_by_type(self) -> None:
        self.make("photo.jpg")
        plan = core.scan_folder(self.downloads)
        self.assertEqual(plan.group_by, "type")
        self.assertEqual(plan.items[0].category, "Images")

    def test_invalid_group_by_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            core.scan_folder(self.downloads, group_by="week")

    def test_month_mode_files_all_files_by_modified_month(self) -> None:
        self.make("photo.jpg", b"jpeg", mtime=self._ts(2026, 1, 15))
        self.make("clip.mp4", b"video", mtime=self._ts(2026, 3, 2))
        self.make("mystery.xyz", b"unknown ext", mtime=self._ts(2026, 1, 20))
        self.make("dup-a.txt", b"same", mtime=self._ts(2026, 2, 1))
        self.make("dup-b.txt", b"same", mtime=self._ts(2026, 2, 5))

        plan = core.scan_folder(self.downloads, group_by="month")
        self.assertEqual(plan.group_by, "month")
        dest = {item.src.name: item.dst.relative_to(plan.folder).as_posix() for item in plan.items}
        self.assertEqual(dest["photo.jpg"], "2026-01/photo.jpg")
        self.assertEqual(dest["clip.mp4"], "2026-03/clip.mp4")
        self.assertEqual(dest["mystery.xyz"], "2026-01/mystery.xyz")
        self.assertEqual(dest["dup-a.txt"], "2026-02/dup-a.txt")
        self.assertEqual(dest["dup-b.txt"], "_Duplicates/dup-b.txt")
        self.assertEqual(plan.untouched, 0)
        self.assertEqual(plan.organize_count, 4)
        self.assertEqual(plan.duplicate_count, 1)
        by_name = {item.src.name: item for item in plan.items}
        self.assertEqual(by_name["photo.jpg"].category, "2026-01")
        self.assertEqual(by_name["dup-b.txt"].action, "duplicate")

    def test_month_mode_apply_and_undo(self) -> None:
        self.make("photo.jpg", b"jpeg", mtime=self._ts(2026, 1, 15))
        self.make("clip.mp4", b"video", mtime=self._ts(2026, 3, 2))
        plan = core.scan_folder(self.downloads, group_by="month")
        result = core.apply_items(self.downloads, plan.items)
        self.assertEqual(result.errors, [])
        self.assertTrue((self.downloads / "2026-01" / "photo.jpg").is_file())
        self.assertTrue((self.downloads / "2026-03" / "clip.mp4").is_file())

        undo = core.undo_last()
        self.assertEqual(undo.restored, 2)
        self.assertEqual(self.names(self.downloads), {"photo.jpg", "clip.mp4"})
        self.assertFalse((self.downloads / "2026-01").exists())
        self.assertFalse((self.downloads / "2026-03").exists())


class ProgressTests(JanitorTestCase):
    def test_scan_reports_hashing_progress(self) -> None:
        self.make("a.bin", b"1111", mtime=100)
        self.make("b.bin", b"1111", mtime=200)
        self.make("c.bin", b"1111", mtime=300)
        self.make("d.dat", b"22222", mtime=100)
        self.make("e.dat", b"22222", mtime=200)
        self.make("unique.txt", b"only one of this size")
        events: list[tuple] = []
        core.scan_folder(self.downloads, progress=lambda *ev: events.append(ev))
        self.assertEqual({event[0] for event in events}, {"hashing"})
        self.assertEqual(events[0], ("hashing", 0, 5))
        self.assertEqual([event[1] for event in events], [0, 1, 2, 3, 4, 5])
        self.assertTrue(all(event[2] == 5 for event in events))

    def test_no_progress_without_size_collisions(self) -> None:
        self.make("a.txt", b"a")
        self.make("b.txt", b"bb")
        self.make("c.txt", b"ccc")
        events: list[tuple] = []
        core.scan_folder(self.downloads, progress=lambda *ev: events.append(ev))
        self.assertEqual(events, [])

    def test_apply_reports_progress_even_for_failed_items(self) -> None:
        self.make("a.png", b"a")
        self.make("b.png", b"b")
        self.make("c.png", b"c")
        plan = core.scan_folder(self.downloads)
        (self.downloads / "b.png").unlink()  # second item will fail
        events: list[tuple[int, int]] = []
        result = core.apply_items(self.downloads, plan.items, progress=lambda done, total: events.append((done, total)))
        self.assertEqual(events, [(1, 3), (2, 3), (3, 3)])
        self.assertEqual(result.moved, 2)
        self.assertEqual(len(result.errors), 1)

    def test_apply_progress_with_no_items(self) -> None:
        events: list[tuple[int, int]] = []
        result = core.apply_items(self.downloads, [], progress=lambda done, total: events.append((done, total)))
        self.assertEqual(events, [])
        self.assertEqual(result.moved, 0)


if __name__ == "__main__":
    unittest.main()
