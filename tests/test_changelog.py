"""Tests for janitor.changelog and the bundled CHANGELOG.md."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from janitor import __version__, changelog

SAMPLE = """# Changelog

Intro line with **bold** and a [link](https://example.com).

## [2.0.0] - 2026-02-01

### Added

- First **bold** item
- Second item with `code`

### Fixed

- A bug

## 1.5.0

Plain paragraph text.
"""


class ParseTests(unittest.TestCase):
    def test_parse_releases_splits_and_trims_sections(self):
        releases = changelog.parse_releases(SAMPLE)
        self.assertEqual([r.version for r in releases], ["2.0.0", "1.5.0"])
        self.assertEqual(releases[0].date, "2026-02-01")
        self.assertEqual(releases[1].date, "")
        self.assertTrue(releases[0].body.startswith("### Added"))
        self.assertTrue(releases[0].body.endswith("- A bug"))
        self.assertEqual(releases[1].body, "Plain paragraph text.")

    def test_find_release_accepts_plain_or_v_prefixed_versions(self):
        releases = changelog.parse_releases(SAMPLE)
        self.assertIs(changelog.find_release(releases, "1.5.0"), releases[1])
        self.assertIs(changelog.find_release(releases, "v2.0.0"), releases[0])
        self.assertIsNone(changelog.find_release(releases, "9.9.9"))

    def test_non_release_headings_are_not_versions(self):
        text = "# Changelog\n\n## Unreleased\n\n- stuff\n\n### Added\n\n- more\n"
        self.assertEqual(changelog.parse_releases(text), [])

    def test_v_prefixed_heading_with_date(self):
        releases = changelog.parse_releases("## v3.1.4 - 2026-05-06\n\n- note\n")
        self.assertEqual(releases[0].version, "3.1.4")
        self.assertEqual(releases[0].date, "2026-05-06")


class InlineSpansTests(unittest.TestCase):
    def test_plain_text_single_span(self):
        self.assertEqual(changelog.inline_spans("nothing special"), [("plain", "nothing special", None)])

    def test_all_inline_styles(self):
        text = "A **bold** word, *italic*, `code`, and [link](https://example.com)."
        self.assertEqual(
            changelog.inline_spans(text),
            [
                ("plain", "A ", None),
                ("bold", "bold", None),
                ("plain", " word, ", None),
                ("italic", "italic", None),
                ("plain", ", ", None),
                ("code", "code", None),
                ("plain", ", and ", None),
                ("link", "link", "https://example.com"),
                ("plain", ".", None),
            ],
        )

    def test_unclosed_markup_stays_plain(self):
        for text in ("**not closed", "`not closed", "*not closed", "5 * 3 * 2", "keep _underscores_"):
            spans = changelog.inline_spans(text)
            self.assertEqual("".join(span[1] for span in spans), text)
            if text != "5 * 3 * 2":
                self.assertEqual([style for style, _t, _u in spans], ["plain"], text)

    def test_code_inside_bold(self):
        text = "**Single portable `.exe`** today"
        self.assertEqual(
            changelog.inline_spans(text),
            [
                ("bold", "Single portable ", None),
                ("bold_code", ".exe", None),
                ("plain", " today", None),
            ],
        )

    def test_empty_text(self):
        self.assertEqual(changelog.inline_spans(""), [])


class ClassifyTests(unittest.TestCase):
    def test_kinds_and_current_version_marker(self):
        blocks = changelog.classify_lines(SAMPLE, current_version="1.5.0")
        self.assertEqual(blocks[0], ("intro", "Intro line with **bold** and a [link](https://example.com)."))
        self.assertEqual(blocks[1], ("version", "v2.0.0  \u00b7  2026-02-01"))
        self.assertIn(("section", "Added"), blocks)
        self.assertIn(("bullet", "First **bold** item"), blocks)
        self.assertIn(("bullet", "Second item with `code`"), blocks)
        self.assertIn(("bullet", "A bug"), blocks)
        self.assertIn(("version_current", "v1.5.0  \u00b7  installed"), blocks)
        self.assertIn(("text", "Plain paragraph text."), blocks)

    def test_blank_lines_collapse_and_trim(self):
        blocks = changelog.classify_lines("\n\n# Title\n\n## [1.0.0] - 2026-01-01\n\n\n\n- one\n\n\n", "1.0.0")
        kinds = [kind for kind, _text in blocks]
        self.assertEqual(kinds, ["version_current", "blank", "bullet"])
        self.assertNotIn("blank", [kind for kind, _ in blocks[-1:]])
        self.assertNotIn("Title", " ".join(text for _k, text in blocks))

    def test_no_current_version_marks_nothing_installed(self):
        labels = [text for kind, text in changelog.classify_lines(SAMPLE, current_version="9.9.9") if kind.startswith("version")]
        self.assertEqual(labels, ["v2.0.0  \u00b7  2026-02-01", "v1.5.0"])
        self.assertTrue(all("installed" not in label for label in labels))

    def test_empty_input(self):
        self.assertEqual(changelog.classify_lines(""), [])


class BundledChangelogTests(unittest.TestCase):
    def test_changelog_file_sits_at_repo_root_and_loads(self):
        path = changelog.changelog_path()
        self.assertEqual(path.name, "CHANGELOG.md")
        self.assertEqual(path.parent, Path(__file__).resolve().parent.parent)
        raw = changelog.load_changelog()
        self.assertIn("## [1.0.2]", raw)

    def test_newest_entry_matches_app_version(self):
        releases = changelog.parse_releases(changelog.load_changelog())
        self.assertTrue(releases, "CHANGELOG.md has no release sections")
        self.assertEqual(releases[0].version, __version__, "newest CHANGELOG.md entry must match janitor.__version__")
        self.assertRegex(releases[0].date, r"^\d{4}-\d{2}-\d{2}$")

    def test_matches_release_notes_for_current_version(self):
        notes = Path(__file__).resolve().parent.parent / "release-notes" / f"v{__version__}.md"
        self.assertTrue(notes.is_file(), f"missing release notes for v{__version__}")

    def test_every_release_has_a_section_and_bullets(self):
        releases = changelog.parse_releases(changelog.load_changelog())
        versions = [release.version for release in releases]
        self.assertEqual(len(versions), len(set(versions)), "duplicate version headings")
        self.assertIn("1.0.0", versions)
        self.assertIn("1.0.1", versions)
        for release in releases:
            self.assertIn("### ", release.body, f"v{release.version} has no section heading")
            self.assertIn("\n- ", release.body, f"v{release.version} has no bullets")

    def test_missing_file_returns_empty_text(self):
        tmp = Path(tempfile.mkdtemp(prefix="janitor_changelog_"))
        try:
            self.assertEqual(changelog.load_changelog(tmp / "nope.md"), "")
            self.assertEqual(changelog.load_changelog(tmp), "")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
