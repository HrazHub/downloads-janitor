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


class SettingsTests(PrefsTestCase):
    def test_defaults_when_nothing_is_saved(self):
        self.assertEqual(prefs.load_settings(), prefs.DEFAULTS)
        self.assertEqual(prefs.get_setting("theme"), "light")
        self.assertTrue(prefs.get_setting("check_updates_on_startup"))
        self.assertFalse(prefs.get_setting("compact_rows"))
        self.assertEqual(prefs.get_setting("missing_key", "fallback"), "fallback")

    def test_set_setting_merges_without_touching_other_keys(self):
        prefs.take_upgrade("1.0.3")
        prefs.set_setting("theme", "midnight")
        prefs.set_setting("compact_rows", True)
        state = prefs.load_state()
        self.assertEqual(state["last_version"], "1.0.3")
        self.assertEqual(state["theme"], "midnight")
        self.assertTrue(state["compact_rows"])
        settings = prefs.load_settings()
        self.assertEqual(settings["theme"], "midnight")
        self.assertTrue(settings["compact_rows"])
        self.assertEqual(settings["last_group_by"], "type")
        self.assertEqual(prefs.load_state()["last_version"], "1.0.3")

    def test_load_settings_sanitises_bad_values(self):
        prefs.save_state(
            {
                "theme": "neon",
                "last_group_by": "week",
                "last_folder": 42,
                "compact_rows": 1,
                "remember_last_folder": 0,
                "check_updates_on_startup": "yes",
                "auto_scan_last_folder": None,
                "last_version": "2.0.0",
                "future_key": {"kept": True},
            }
        )
        settings = prefs.load_settings()
        self.assertEqual(settings["theme"], "light")
        self.assertEqual(settings["last_group_by"], "type")
        self.assertEqual(settings["last_folder"], "")
        self.assertTrue(settings["compact_rows"])
        self.assertFalse(settings["remember_last_folder"])
        self.assertTrue(settings["check_updates_on_startup"])
        self.assertFalse(settings["auto_scan_last_folder"])
        self.assertNotIn("future_key", settings)
        self.assertNotIn("last_version", settings)
        # Unknown keys stay in the raw state so newer builds keep their data.
        self.assertEqual(prefs.load_state()["future_key"], {"kept": True})

    def test_every_valid_theme_and_group_survives_load(self):
        for theme in prefs.VALID_THEMES:
            prefs.set_setting("theme", theme)
            self.assertEqual(prefs.load_settings()["theme"], theme)
        prefs.set_setting("last_group_by", "month")
        self.assertEqual(prefs.load_settings()["last_group_by"], "month")

    def test_settings_round_trip_even_when_folder_is_missing(self):
        prefs.set_setting("last_folder", str(self.tmp / "gone"))
        prefs.set_setting("auto_scan_last_folder", True)
        settings = prefs.load_settings()
        self.assertEqual(settings["last_folder"], str(self.tmp / "gone"))
        self.assertTrue(settings["auto_scan_last_folder"])


if __name__ == "__main__":
    unittest.main()
