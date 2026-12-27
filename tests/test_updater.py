"""Unit tests for janitor.updater. Run: python -m unittest discover -s tests -v"""

from __future__ import annotations

import hashlib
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

from janitor import updater
from janitor.updater import UpdateError

NEW_BYTES = b"NEW-EXE!!"  # 9 bytes
GOOD_DIGEST = "sha256:" + hashlib.sha256(NEW_BYTES).hexdigest()


class FakeResponse(io.BytesIO):
    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *exc) -> bool:
        self.close()
        return False


def fake_opener(payload=None, *, raw: bytes | None = None, error: Exception | None = None, calls: list | None = None):
    def opener(request, timeout=0):
        if calls is not None:
            calls.append(request)
        if error is not None:
            raise error
        data = raw if raw is not None else json.dumps(payload).encode("utf-8")
        return FakeResponse(data)

    return opener


def make_release(tag: str = "v1.1.0", **overrides) -> dict:
    release = {
        "tag_name": tag,
        "name": tag,
        "draft": False,
        "prerelease": False,
        "body": "## Highlights\n- Faster scans\n- Bug fixes",
        "html_url": f"https://github.com/HrazHub/downloads-janitor/releases/tag/{tag}",
        "published_at": "2026-12-28T10:00:00Z",
        "assets": [
            {"name": "DownloadsJanitor.exe", "size": len(NEW_BYTES), "browser_download_url": f"https://github.com/HrazHub/downloads-janitor/releases/download/{tag}/DownloadsJanitor.exe", "digest": GOOD_DIGEST},
            {"name": "SHA256SUMS.txt", "size": 80, "browser_download_url": f"https://github.com/HrazHub/downloads-janitor/releases/download/{tag}/SHA256SUMS.txt"},
        ],
    }
    release.update(overrides)
    return release


class VersionTests(unittest.TestCase):
    def test_parse_version(self) -> None:
        self.assertEqual(updater.parse_version("v1.2.3"), (1, 2, 3))
        self.assertEqual(updater.parse_version("1.0"), (1, 0))
        self.assertEqual(updater.parse_version(" V2.0.0-beta.1 "), (2, 0, 0))
        self.assertEqual(updater.parse_version("3"), (3,))
        self.assertIsNone(updater.parse_version("nightly"))
        self.assertIsNone(updater.parse_version(""))
        self.assertIsNone(updater.parse_version(None))

    def test_is_newer(self) -> None:
        self.assertTrue(updater.is_newer("v1.0.1", "1.0.0"))
        self.assertTrue(updater.is_newer("1.10.0", "1.9.9"))
        self.assertTrue(updater.is_newer("2.0", "1.99.99"))
        self.assertFalse(updater.is_newer("1.0.0", "1.0.0"))
        self.assertFalse(updater.is_newer("v1.0", "1.0.0"))
        self.assertFalse(updater.is_newer("0.9.9", "1.0.0"))
        self.assertFalse(updater.is_newer("garbage", "1.0.0"))
        self.assertFalse(updater.is_newer("1.1.0", "garbage"))

    def test_normalized_version(self) -> None:
        self.assertEqual(updater.normalized_version("v1.1.0"), "1.1.0")
        self.assertEqual(updater.normalized_version("v1.1"), "1.1")
        self.assertIsNone(updater.normalized_version("latest"))


class FetchTests(unittest.TestCase):
    def test_fetch_sends_expected_headers(self) -> None:
        calls: list = []
        release = updater.fetch_latest_release(opener=fake_opener(make_release(), calls=calls))
        self.assertEqual(release["tag_name"], "v1.1.0")
        request = calls[0]
        self.assertTrue(request.full_url.endswith("/repos/HrazHub/downloads-janitor/releases/latest"))
        self.assertIn("DownloadsJanitor-Updater", request.get_header("User-agent"))

    def test_http_errors_become_friendly_messages(self) -> None:
        cases = {404: "No published release", 403: "request limit", 429: "request limit", 500: "HTTP 500"}
        for code, expected in cases.items():
            error = urllib.error.HTTPError("https://api.github.com/x", code, "err", {}, None)
            with self.subTest(code=code):
                with self.assertRaises(UpdateError) as ctx:
                    updater.fetch_latest_release(opener=fake_opener(error=error))
                self.assertIn(expected, str(ctx.exception))

    def test_network_error_and_bad_json(self) -> None:
        with self.assertRaises(UpdateError) as ctx:
            updater.fetch_latest_release(opener=fake_opener(error=urllib.error.URLError("offline")))
        self.assertIn("Couldn't reach GitHub", str(ctx.exception))
        with self.assertRaises(UpdateError) as ctx2:
            updater.fetch_latest_release(opener=fake_opener(raw=b"not json"))
        self.assertIn("couldn't read", str(ctx2.exception))
        with self.assertRaises(UpdateError) as ctx3:
            updater.fetch_latest_release(opener=fake_opener(raw=b"[1, 2]"))
        self.assertIn("couldn't read", str(ctx3.exception))

    def test_bad_repo_setting(self) -> None:
        with self.assertRaises(UpdateError):
            updater.fetch_latest_release(repo="not-a-slug", opener=fake_opener(make_release()))

    def test_check_for_update_end_to_end(self) -> None:
        info = updater.check_for_update(current="1.0.0", opener=fake_opener(make_release("v1.1.0")))
        self.assertIsNotNone(info)
        assert info is not None
        self.assertEqual(info.version, "1.1.0")
        self.assertEqual(info.tag, "v1.1.0")
        self.assertEqual(info.size, len(NEW_BYTES))
        self.assertEqual(info.asset.digest, GOOD_DIGEST)
        self.assertIn("Faster scans", info.notes)
        self.assertTrue(info.page_url.startswith("https://github.com/"))
        self.assertTrue(info.download_url.endswith("/DownloadsJanitor.exe"))

        # Same version, older version -> nothing to do.
        self.assertIsNone(updater.check_for_update(current="1.1.0", opener=fake_opener(make_release("v1.1.0"))))
        self.assertIsNone(updater.check_for_update(current="2.0.0", opener=fake_opener(make_release("v1.1.0"))))
        # Version with fewer parts still compares sensibly.
        self.assertIsNotNone(updater.check_for_update(current="1.0", opener=fake_opener(make_release("v1.0.1"))))

    def test_unusable_releases_are_ignored(self) -> None:
        variants = {
            "draft": make_release(draft=True),
            "prerelease": make_release(prerelease=True),
            "bad tag": make_release(tag="nightly"),
            "no matching asset": make_release(assets=[{"name": "Other.exe", "size": 1, "browser_download_url": "https://example.com/Other.exe"}]),
            "empty assets": make_release(assets=[]),
            "insecure url": make_release(assets=[{"name": "DownloadsJanitor.exe", "size": 1, "browser_download_url": "http://example.com/x.exe"}]),
        }
        for label, release in variants.items():
            with self.subTest(label=label):
                self.assertIsNone(updater.build_update_info(release, current="1.0.0"))
        self.assertIsNone(updater.build_update_info({}, current="1.0.0"))

    def test_asset_name_match_is_case_insensitive_and_digest_optional(self) -> None:
        release = make_release(assets=[{"name": "downloadsjanitor.EXE", "size": 5, "browser_download_url": "https://example.com/dl.exe"}])
        info = updater.build_update_info(release, current="1.0.0")
        self.assertIsNotNone(info)
        assert info is not None
        self.assertIsNone(info.asset.digest)


class DownloadTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="janitor_upd_test_"))
        self.dest = self.tmp / "updates"
        self.info = updater.build_update_info(make_release("v1.1.0"), current="1.0.0")
        assert self.info is not None

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_download_verifies_and_reports_progress(self) -> None:
        progress: list[tuple[int, int]] = []
        path = updater.download_update(
            self.info, dest_dir=self.dest, progress=lambda done, total: progress.append((done, total)), opener=fake_opener(raw=NEW_BYTES)
        )
        self.assertEqual(path, self.dest / "DownloadsJanitor.exe")
        self.assertEqual(path.read_bytes(), NEW_BYTES)
        self.assertEqual(progress[-1], (len(NEW_BYTES), len(NEW_BYTES)))
        self.assertEqual([p for p in self.dest.iterdir() if p.suffix == ".part"], [])

    def test_second_download_reuses_verified_file(self) -> None:
        updater.download_update(self.info, dest_dir=self.dest, opener=fake_opener(raw=NEW_BYTES))

        def forbidden(request, timeout=0):
            raise AssertionError("network should not be used when the cached file is valid")

        progress: list[tuple[int, int]] = []
        path = updater.download_update(self.info, dest_dir=self.dest, progress=lambda d, t: progress.append((d, t)), opener=forbidden)
        self.assertEqual(path.read_bytes(), NEW_BYTES)
        self.assertEqual(progress, [(len(NEW_BYTES), len(NEW_BYTES))])

    def test_checksum_mismatch_is_rejected(self) -> None:
        bad = make_release()
        bad["assets"][0]["digest"] = "sha256:" + "0" * 64
        info = updater.build_update_info(bad, current="1.0.0")
        assert info is not None
        with self.assertRaises(UpdateError) as ctx:
            updater.download_update(info, dest_dir=self.dest, opener=fake_opener(raw=NEW_BYTES))
        self.assertIn("integrity", str(ctx.exception))
        self.assertEqual(list(self.dest.iterdir()), [])

    def test_truncated_download_is_rejected(self) -> None:
        with self.assertRaises(UpdateError) as ctx:
            updater.download_update(self.info, dest_dir=self.dest, opener=fake_opener(raw=NEW_BYTES[:4]))
        self.assertIn("incomplete", str(ctx.exception))
        self.assertEqual(list(self.dest.iterdir()), [])

    def test_interrupted_download_leaves_nothing_behind(self) -> None:
        error = urllib.error.URLError("connection reset")
        with self.assertRaises(UpdateError) as ctx:
            updater.download_update(self.info, dest_dir=self.dest, opener=fake_opener(error=error))
        self.assertIn("interrupted", str(ctx.exception))
        self.assertEqual(list(self.dest.iterdir()), [])

    def test_download_without_declared_size_or_digest(self) -> None:
        release = make_release(assets=[{"name": "DownloadsJanitor.exe", "size": 0, "browser_download_url": "https://example.com/dl.exe"}])
        info = updater.build_update_info(release, current="1.0.0")
        assert info is not None
        progress: list[tuple[int, int]] = []
        path = updater.download_update(info, dest_dir=self.dest, progress=lambda d, t: progress.append((d, t)), opener=fake_opener(raw=NEW_BYTES))
        self.assertEqual(path.read_bytes(), NEW_BYTES)
        self.assertEqual(progress[-1], (len(NEW_BYTES), len(NEW_BYTES)))


class InstallTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="janitor_install_test_"))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_missing_source_is_rejected(self) -> None:
        target = self.tmp / "DownloadsJanitor.exe"
        target.write_bytes(b"old")
        with self.assertRaises(UpdateError):
            updater.install_update(self.tmp / "missing.exe", target)

    @unittest.skipUnless(os.name == "nt", "helper script is Windows-only")
    def test_helper_replaces_target_without_launching(self) -> None:
        source = self.tmp / "downloaded.exe"
        source.write_bytes(b"NEW VERSION BYTES")
        target = self.tmp / "app" / "DownloadsJanitor.exe"
        target.parent.mkdir()
        target.write_bytes(b"OLD")
        workdir = self.tmp / "work"

        # A PID that doesn't exist skips the wait loop, and -NoLaunch keeps the test side-effect free.
        script = updater.install_update(source, target, pid=999_999, launch=False, workdir=workdir)

        deadline = time.time() + 25
        log = workdir / "update.log"
        log_text = ""
        while time.time() < deadline:
            if log.exists():
                log_text = log.read_text(encoding="utf-8", errors="replace")
                if "NoLaunch" in log_text or "FAILED" in log_text:
                    break
            time.sleep(0.2)

        self.assertIn("NoLaunch", log_text, log_text)
        self.assertEqual(target.read_bytes(), b"NEW VERSION BYTES")
        self.assertFalse(source.exists())
        time.sleep(0.5)
        self.assertFalse(script.exists(), "helper script should delete itself")

    def test_cleanup_stale_files(self) -> None:
        target = self.tmp / "DownloadsJanitor.exe"
        target.write_bytes(b"exe")
        backup = self.tmp / "DownloadsJanitor.exe.old"
        backup.write_bytes(b"old")
        updater.cleanup_stale_files(target)
        self.assertFalse(backup.exists())
        self.assertTrue(target.exists())

    def test_clean_bootstrap_env_strips_pyinstaller_variables_case_insensitively(self) -> None:
        env = {
            "_PYI_APPLICATION_HOME_DIR": r"C:\Temp\_MEI1",
            "_PYI_ARCHIVE_FILE": r"C:\app.exe",
            "_PYI_PARENT_PROCESS_LEVEL": "1",
            "_pyi_splash_ipc": "123",
            "_DJN_APPLICATION_HOME_DIR": r"C:\Temp\_MEI2",
            "_MEIPASS2": r"C:\Temp\_MEI3",
            "_MEIPASS": r"C:\Temp\_MEI4",
            "JANITOR_DATA_DIR": r"C:\data",
            "PATH": r"C:\Windows",
        }
        cleaned = updater.clean_bootstrap_env(env)
        self.assertEqual(cleaned, {"JANITOR_DATA_DIR": r"C:\data", "PATH": r"C:\Windows"})
        self.assertEqual(env["_PYI_PARENT_PROCESS_LEVEL"], "1", "input must not be mutated")

    def test_apply_script_removes_bootstrap_variables_before_launching(self) -> None:
        script = updater._APPLY_SCRIPT
        self.assertIn("_PYI_|_DJN_|_MEIPASS", script)
        self.assertIn("Remove-Item", script)
        self.assertLess(script.index("Remove-Item"), script.index("Start-Process -FilePath $Target"))

    def test_helper_process_gets_sanitized_environment(self) -> None:
        source = self.tmp / "downloaded.exe"
        source.write_bytes(b"NEW")
        target = self.tmp / "app" / "DownloadsJanitor.exe"
        target.parent.mkdir()
        target.write_bytes(b"OLD")
        workdir = self.tmp / "work"
        captured: dict = {}

        def fake_popen(args, **kwargs):
            captured["args"] = args
            captured["env"] = kwargs.get("env")
            return mock.MagicMock()

        polluted = {
            "_PYI_APPLICATION_HOME_DIR": r"C:\Temp\_MEI33442",
            "_PYI_ARCHIVE_FILE": str(target),
            "_PYI_PARENT_PROCESS_LEVEL": "1",
            "_MEIPASS2": r"C:\Temp\_MEI33442",
            "JANITOR_DATA_DIR": r"C:\data",
        }
        with mock.patch.dict(os.environ, polluted, clear=False):
            with mock.patch.object(updater.subprocess, "Popen", side_effect=fake_popen):
                updater.install_update(source, target, pid=999_999, launch=False, workdir=workdir)
        env = captured["env"]
        self.assertIsNotNone(env)
        self.assertEqual(env.get("JANITOR_DATA_DIR"), r"C:\data")
        for name in polluted:
            if name.startswith(("_PYI_", "_MEIPASS")):
                self.assertNotIn(name, env)


if __name__ == "__main__":
    unittest.main()
