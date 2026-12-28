"""Tests for janitor.maintenance (remote maintenance switch)."""

from __future__ import annotations

import io
import json
import os
import shutil
import tempfile
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from janitor import maintenance
from janitor.maintenance import MaintenanceError


class FakeResponse(io.BytesIO):
    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *exc) -> bool:
        self.close()
        return False


def fake_opener(raw: bytes = b"", *, error: Exception | None = None, calls: list | None = None):
    def opener(request, timeout=0):
        if calls is not None:
            calls.append((request, timeout))
        if error is not None:
            raise error
        return FakeResponse(raw)

    return opener


class ParseStatusTests(unittest.TestCase):
    def test_active_must_be_the_json_boolean_true(self):
        self.assertTrue(maintenance.parse_status({"active": True})["active"])
        for value in ("true", 1, "yes", None, [True], {"active": True}, False):
            status = maintenance.parse_status({"active": value})
            self.assertFalse(status["active"], value)
            self.assertEqual(status["headline"], maintenance.DEFAULTS["headline"])
            self.assertEqual(status["message"], maintenance.DEFAULTS["message"])
            self.assertEqual(status["eta"], maintenance.DEFAULTS["eta"])

    def test_fields_are_read_from_a_dict(self):
        status = maintenance.parse_status(
            {"active": True, "headline": "  Big things  ", "message": "Line 1\r\nLine 2", "eta": "20:00", "updated": "today"}
        )
        self.assertEqual(status["headline"], "Big things")
        self.assertEqual(status["message"], "Line 1\nLine 2")
        self.assertEqual(status["eta"], "20:00")
        self.assertEqual(status["updated"], "today")

    def test_blank_or_wrong_type_fields_fall_back_to_defaults(self):
        status = maintenance.parse_status({"active": True, "headline": "   ", "message": 42, "eta": None, "updated": []})
        self.assertEqual(status["headline"], maintenance.DEFAULTS["headline"])
        self.assertEqual(status["message"], maintenance.DEFAULTS["message"])
        self.assertEqual(status["eta"], maintenance.DEFAULTS["eta"])
        self.assertEqual(status["updated"], "")

    def test_text_is_truncated_to_keep_the_screen_readable(self):
        status = maintenance.parse_status(
            {
                "active": True,
                "headline": "h" * 500,
                "message": "m" * 5000,
                "eta": "e" * 500,
                "updated": "u" * 500,
            }
        )
        self.assertEqual(len(status["headline"]), maintenance.MAX_HEADLINE)
        self.assertEqual(len(status["message"]), maintenance.MAX_MESSAGE)
        self.assertEqual(len(status["eta"]), maintenance.MAX_ETA)
        self.assertEqual(len(status["updated"]), maintenance.MAX_UPDATED)

    def test_json_bytes_and_strings_are_accepted(self):
        raw = json.dumps({"active": True, "headline": "Hola"}).encode("utf-8")
        self.assertEqual(maintenance.parse_status(raw)["headline"], "Hola")
        self.assertEqual(maintenance.parse_status(raw.decode("utf-8"))["headline"], "Hola")
        self.assertEqual(maintenance.parse_status(b"\xef\xbb\xbf" + raw)["headline"], "Hola")

    def test_malformed_inputs_are_inactive(self):
        for payload in ("{not json", b"\xff\xfe", [1, 2], 7, None, True):
            status = maintenance.parse_status(payload)
            self.assertFalse(status["active"], payload)
            self.assertEqual(status["headline"], maintenance.DEFAULTS["headline"])


class UrlAndGateTests(unittest.TestCase):
    def test_url_override_and_default(self):
        self.assertEqual(maintenance.maintenance_url(), maintenance.DEFAULT_URL)
        self.assertIn("raw.githubusercontent.com/HrazHub/downloads-janitor/main/maintenance.json", maintenance.DEFAULT_URL)
        with mock.patch.dict(os.environ, {"JANITOR_MAINTENANCE_URL": "https://example.test/status.json"}):
            self.assertEqual(maintenance.maintenance_url(), "https://example.test/status.json")

    def test_source_checkout_skips_unless_url_override_is_set(self):
        old = os.environ.pop("JANITOR_MAINTENANCE_URL", None)
        try:
            with mock.patch.object(maintenance.sys, "frozen", False, create=True):
                self.assertFalse(maintenance.check_enabled())
            with mock.patch.object(maintenance.sys, "frozen", True, create=True):
                self.assertTrue(maintenance.check_enabled())
            with mock.patch.object(maintenance.sys, "frozen", False, create=True):
                os.environ["JANITOR_MAINTENANCE_URL"] = "https://example.test/status.json"
                self.assertTrue(maintenance.check_enabled())
        finally:
            os.environ.pop("JANITOR_MAINTENANCE_URL", None)
            if old is not None:
                os.environ["JANITOR_MAINTENANCE_URL"] = old


class FetchStatusTests(unittest.TestCase):
    def test_success_returns_parsed_status_and_sends_headers(self):
        calls = []
        raw = json.dumps({"active": True, "headline": "Down for upgrades"}).encode("utf-8")
        status = maintenance.fetch_status(url="https://example.test/m.json", timeout=2.5, opener=fake_opener(raw, calls=calls))
        self.assertTrue(status["active"])
        self.assertEqual(status["headline"], "Down for upgrades")
        request, timeout = calls[0]
        self.assertEqual(request.full_url, "https://example.test/m.json")
        self.assertEqual(timeout, 2.5)
        self.assertIn("DownloadsJanitor/", request.get_header("User-agent"))
        self.assertEqual(request.get_header("Cache-control"), "no-cache")

    def test_http_and_network_errors_become_maintenance_error(self):
        errors = [
            urllib.error.HTTPError("https://example.test", 500, "boom", {}, None),
            urllib.error.URLError("offline"),
            TimeoutError("slow"),
            OSError("socket"),
        ]
        for error in errors:
            with self.subTest(error=type(error).__name__):
                with self.assertRaises(MaintenanceError):
                    maintenance.fetch_status(url="https://example.test/m.json", opener=fake_opener(error=error))

    def test_oversized_payload_is_rejected(self):
        raw = b" " * (maintenance.MAX_BYTES + 10)
        with self.assertRaises(MaintenanceError):
            maintenance.fetch_status(url="https://example.test/m.json", opener=fake_opener(raw))

    def test_malformed_or_non_object_json_is_rejected(self):
        for raw in (b"{not json", b"\xff\xfe", b"[1, 2, 3]", b'"text"'):
            with self.subTest(raw=raw):
                with self.assertRaises(MaintenanceError):
                    maintenance.fetch_status(url="https://example.test/m.json", opener=fake_opener(raw))

    def test_inactive_notice_is_returned_inactive(self):
        raw = json.dumps({"active": False}).encode("utf-8")
        status = maintenance.fetch_status(url="https://example.test/m.json", opener=fake_opener(raw))
        self.assertFalse(status["active"])


class CacheTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="janitor_maintenance_"))
        self.data = self.tmp / "appdata"
        self._old_data = os.environ.get("JANITOR_DATA_DIR")
        os.environ["JANITOR_DATA_DIR"] = str(self.data)

    def tearDown(self) -> None:
        if self._old_data is None:
            os.environ.pop("JANITOR_DATA_DIR", None)
        else:
            os.environ["JANITOR_DATA_DIR"] = self._old_data
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_active_notice_round_trips(self):
        notice = maintenance.parse_status({"active": True, "headline": "Back soon", "message": "Hold tight"})
        maintenance.save_cached(notice)
        self.assertTrue((self.data / maintenance.CACHE_FILE).exists())
        cached = maintenance.load_cached()
        self.assertIsNotNone(cached)
        self.assertEqual(cached["headline"], "Back soon")
        self.assertEqual(cached["message"], "Hold tight")

    def test_inactive_notice_clears_the_cache(self):
        maintenance.save_cached({"active": True, "headline": "Hi"})
        self.assertIsNotNone(maintenance.load_cached())
        maintenance.save_cached({"active": False})
        self.assertFalse((self.data / maintenance.CACHE_FILE).exists())
        self.assertIsNone(maintenance.load_cached())

    def test_stale_cache_is_ignored_and_removed(self):
        maintenance.save_cached({"active": True, "headline": "Stale"})
        path = self.data / maintenance.CACHE_FILE
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["saved_at"] = time.time() - maintenance.MAX_CACHE_AGE - 10
        path.write_text(json.dumps(payload), encoding="utf-8")
        self.assertIsNone(maintenance.load_cached())
        self.assertFalse(path.exists())

    def test_corrupt_cache_is_treated_as_absent(self):
        self.data.mkdir(parents=True)
        (self.data / maintenance.CACHE_FILE).write_text("{broken", encoding="utf-8")
        self.assertIsNone(maintenance.load_cached())
        (self.data / maintenance.CACHE_FILE).write_text(json.dumps({"saved_at": time.time(), "status": {"active": False}}), encoding="utf-8")
        self.assertIsNone(maintenance.load_cached())

    def test_unwritable_cache_never_raises(self):
        blocker = self.tmp / "blocker"
        blocker.write_text("file", encoding="utf-8")
        os.environ["JANITOR_DATA_DIR"] = str(blocker)
        maintenance.save_cached({"active": True})
        self.assertIsNone(maintenance.load_cached())
        maintenance.clear_cached()  # must not raise either


class RepoSwitchTests(unittest.TestCase):
    def test_repo_maintenance_json_is_valid_and_active(self):
        path = Path(__file__).resolve().parent.parent / "maintenance.json"
        self.assertTrue(path.is_file())
        payload = json.loads(path.read_text(encoding="utf-8"))
        status = maintenance.parse_status(payload)
        self.assertTrue(status["active"], "maintenance.json must keep the gate on for v2.0.1")
        self.assertTrue(status["headline"])
        self.assertTrue(status["message"])
        self.assertTrue(status["eta"])


if __name__ == "__main__":
    unittest.main()
