"""Tests for janitor.prefs (last-run version tracking)."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from janitor import prefs


class PrefsTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="janitor_prefs_"))
        self.data = self.tmp / "appdata"
        self._old_data = os.environ.get("JANITOR_DATA_DIR")
        os.environ["JANITOR_DATA_DIR"] = str(self.data)

    def tearDown(self) -> None:
        if self._old_data is None:
            os.environ.pop("JANITOR_DATA_DIR", None)
        else:
            os.environ["JANITOR_DATA_DIR"] = self._old_data
        shutil.rmtree(self.tmp, ignore_errors=True)


class TakeUpgradeTests(PrefsTestCase):
    def test_first_run_records_version_without_reporting_upgrade(self):
        self.assertIsNone(prefs.take_upgrade("1.0.2"))
        state = json.loads((self.data / prefs.STATE_FILE).read_text(encoding="utf-8"))
        self.assertEqual(state["last_version"], "1.0.2")

    def test_same_version_is_not_an_upgrade(self):
        self.assertIsNone(prefs.take_upgrade("1.0.2"))
        self.assertIsNone(prefs.take_upgrade("1.0.2"))
        self.assertEqual(prefs.load_state()["last_version"], "1.0.2")

    def test_version_change_reports_previous_and_persists_once(self):
        prefs.take_upgrade("1.0.2")
        self.assertEqual(prefs.take_upgrade("1.0.3"), "1.0.2")
        self.assertEqual(prefs.load_state()["last_version"], "1.0.3")
        self.assertIsNone(prefs.take_upgrade("1.0.3"))

    def test_other_state_keys_are_preserved(self):
        self.data.mkdir(parents=True)
        (self.data / prefs.STATE_FILE).write_text(json.dumps({"last_version": "1.0.1", "theme": "light"}), encoding="utf-8")
        self.assertEqual(prefs.take_upgrade("1.0.2"), "1.0.1")
        state = prefs.load_state()
        self.assertEqual(state["theme"], "light")
        self.assertEqual(state["last_version"], "1.0.2")


class CorruptAndUnwritableStateTests(PrefsTestCase):
    def test_corrupt_json_is_treated_as_empty_and_repaired(self):
        self.data.mkdir(parents=True)
        (self.data / prefs.STATE_FILE).write_text("{not json", encoding="utf-8")
        self.assertEqual(prefs.load_state(), {})
        self.assertIsNone(prefs.take_upgrade("1.0.2"))
        self.assertEqual(prefs.load_state(), {"last_version": "1.0.2"})

    def test_non_object_json_is_ignored(self):
        self.data.mkdir(parents=True)
        (self.data / prefs.STATE_FILE).write_text("[1, 2, 3]", encoding="utf-8")
        self.assertEqual(prefs.load_state(), {})
        self.assertIsNone(prefs.take_upgrade("1.0.2"))

    def test_empty_previous_value_is_not_an_upgrade(self):
        self.data.mkdir(parents=True)
        (self.data / prefs.STATE_FILE).write_text(json.dumps({"last_version": ""}), encoding="utf-8")
        self.assertIsNone(prefs.take_upgrade("1.0.2"))

    def test_unwritable_data_dir_never_raises(self):
        blocker = self.tmp / "not_a_folder"
        blocker.write_text("file", encoding="utf-8")
        os.environ["JANITOR_DATA_DIR"] = str(blocker)
        self.assertEqual(prefs.load_state(), {})
        self.assertIsNone(prefs.take_upgrade("1.0.2"))  # save fails silently


if __name__ == "__main__":
    unittest.main()
