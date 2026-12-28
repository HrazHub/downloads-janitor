import time
import unittest

from janitor import gui, prefs, ui_theme, ui_view


def make_row(name: str, category: str, dest: str, action: str = "Move", size: int = 0, include: bool = True) -> dict:
    return {
        "include": include,
        "action": action,
        "name": name,
        "category": category,
        "dest": dest,
        "size": size,
        "size_text": f"{size} B",
        "haystack": f"{name} {category} {dest} {action}".lower(),
    }


ROWS = [
    make_row("photo.jpg", "Images", "Images\\photo.jpg", size=500),
    make_row("photo (1).jpg", "Duplicate", "_Duplicates\\photo (1).jpg", action="Duplicate", size=500),
    make_row("notes.txt", "Documents", "Documents\\notes.txt", size=12),
    make_row("clip.mp4", "Videos", "Videos\\clip.mp4", size=9000),
    make_row("readme.md", "Documents", "Documents\\readme.md", size=12),
]


class ViewRowsTests(unittest.TestCase):
    def names(self, rows):
        return [row["name"] for row in rows]

    def test_no_filter_keeps_natural_order(self):
        self.assertEqual(self.names(gui.view_rows(ROWS)), [row["name"] for row in ROWS])

    def test_filter_is_case_insensitive_and_matches_names(self):
        result = gui.view_rows(ROWS, filter_text="PHOTO")
        self.assertEqual(self.names(result), ["photo.jpg", "photo (1).jpg"])

    def test_filter_matches_category_destination_and_action(self):
        self.assertEqual(self.names(gui.view_rows(ROWS, filter_text="documents")), ["notes.txt", "readme.md"])
        self.assertEqual(self.names(gui.view_rows(ROWS, filter_text="videos\\")), ["clip.mp4"])
        self.assertEqual(self.names(gui.view_rows(ROWS, filter_text="duplicate")), ["photo (1).jpg"])

    def test_filter_tokens_are_combined_with_and(self):
        self.assertEqual(self.names(gui.view_rows(ROWS, filter_text="  photo   duplicate ")), ["photo (1).jpg"])
        self.assertEqual(gui.view_rows(ROWS, filter_text="photo videos"), [])

    def test_blank_filter_matches_everything(self):
        self.assertEqual(len(gui.view_rows(ROWS, filter_text="   ")), len(ROWS))

    def test_sort_by_name_is_case_insensitive(self):
        rows = [make_row("b.txt", "Documents", "Documents\\b.txt"), make_row("A.txt", "Documents", "Documents\\A.txt")]
        self.assertEqual(self.names(gui.view_rows(rows, sort_column="name")), ["A.txt", "b.txt"])
        self.assertEqual(self.names(gui.view_rows(rows, sort_column="name", sort_reverse=True)), ["b.txt", "A.txt"])

    def test_sort_by_size_keeps_plan_order_for_ties(self):
        result = gui.view_rows(ROWS, sort_column="size")
        self.assertEqual(self.names(result), ["notes.txt", "readme.md", "photo.jpg", "photo (1).jpg", "clip.mp4"])
        result = gui.view_rows(ROWS, sort_column="size", sort_reverse=True)
        self.assertEqual(self.names(result), ["clip.mp4", "photo.jpg", "photo (1).jpg", "notes.txt", "readme.md"])

    def test_sort_by_category_action_and_destination(self):
        self.assertEqual(
            self.names(gui.view_rows(ROWS, sort_column="category")),
            ["notes.txt", "readme.md", "photo (1).jpg", "photo.jpg", "clip.mp4"],
        )
        self.assertEqual(
            self.names(gui.view_rows(ROWS, sort_column="action")),
            ["photo (1).jpg", "photo.jpg", "notes.txt", "clip.mp4", "readme.md"],
        )
        self.assertEqual(
            self.names(gui.view_rows(ROWS, sort_column="destination")),
            ["photo (1).jpg", "notes.txt", "readme.md", "photo.jpg", "clip.mp4"],
        )

    def test_filter_and_sort_combine(self):
        result = gui.view_rows(ROWS, filter_text="documents", sort_column="name", sort_reverse=True)
        self.assertEqual(self.names(result), ["readme.md", "notes.txt"])
        # Equal sort keys keep the plan's order even when sorting descending.
        result = gui.view_rows(ROWS, filter_text="documents", sort_column="size", sort_reverse=True)
        self.assertEqual(self.names(result), ["notes.txt", "readme.md"])

    def test_unknown_sort_column_is_ignored(self):
        self.assertEqual(self.names(gui.view_rows(ROWS, sort_column="include")), [row["name"] for row in ROWS])

    def test_kind_filter_splits_moves_and_duplicates(self):
        self.assertEqual(self.names(gui.view_rows(ROWS, kind_filter="duplicate")), ["photo (1).jpg"])
        self.assertEqual(
            self.names(gui.view_rows(ROWS, kind_filter="move")),
            ["photo.jpg", "notes.txt", "clip.mp4", "readme.md"],
        )
        self.assertEqual(len(gui.view_rows(ROWS, kind_filter="all")), len(ROWS))
        self.assertEqual(len(gui.view_rows(ROWS, kind_filter="unknown")), len(ROWS))

    def test_kind_filter_combines_with_search_and_sort(self):
        result = gui.view_rows(ROWS, filter_text="documents", kind_filter="move", sort_column="name", sort_reverse=True)
        self.assertEqual(self.names(result), ["readme.md", "notes.txt"])
        self.assertEqual(self.names(gui.view_rows(ROWS, filter_text="photo", kind_filter="move")), ["photo.jpg"])
        self.assertEqual(gui.view_rows(ROWS, filter_text="documents", kind_filter="duplicate"), [])


class RowRenderingTests(unittest.TestCase):
    def test_row_values_reflect_include_state(self):
        row = make_row("photo.jpg", "Images", "Images\\photo.jpg", size=500, include=True)
        self.assertEqual(gui.row_values(row), ("\u2611", "Move", "photo.jpg", "Images", "Images\\photo.jpg", "500 B"))
        row["include"] = False
        self.assertEqual(gui.row_values(row)[0], "\u2610")

    def test_row_tags(self):
        self.assertEqual(gui.row_tags(make_row("a.txt", "Documents", "Documents\\a.txt")), ("organize",))
        self.assertEqual(
            gui.row_tags(make_row("a.txt", "Duplicate", "_Duplicates\\a.txt", action="Duplicate")),
            ("duplicate",),
        )
        excluded = make_row("a.txt", "Documents", "Documents\\a.txt", include=False)
        self.assertEqual(gui.row_tags(excluded), ("excluded",))


class PlanBreakdownTests(unittest.TestCase):
    def test_breakdown_counts_and_bytes_sort_by_count_then_name(self):
        entries = gui.plan_breakdown(ROWS)
        self.assertEqual([entry["category"] for entry in entries], ["Documents", "Duplicate", "Images", "Videos"])
        self.assertEqual(entries[0], {"category": "Documents", "count": 2, "bytes": 24})
        self.assertEqual(entries[1], {"category": "Duplicate", "count": 1, "bytes": 500})
        self.assertEqual(entries[2]["bytes"], 500)

    def test_only_included_and_missing_category(self):
        rows = [make_row("a.txt", "", "x", size=5), make_row("b.txt", "Documents", "y", size=7, include=False)]
        self.assertEqual(
            gui.plan_breakdown(rows),
            [{"category": "Documents", "count": 1, "bytes": 7}, {"category": "Other", "count": 1, "bytes": 5}],
        )
        self.assertEqual(gui.plan_breakdown(rows, only_included=True), [{"category": "Other", "count": 1, "bytes": 5}])
        rows[0]["include"] = False
        self.assertEqual(gui.plan_breakdown(rows, only_included=True), [])

    def test_empty_rows(self):
        self.assertEqual(gui.plan_breakdown([]), [])
        self.assertEqual(gui.plan_breakdown([], only_included=True), [])


class FormatTests(unittest.TestCase):
    def test_plural(self):
        self.assertEqual(ui_view.plural(0, "copy"), "0 copies")
        self.assertEqual(ui_view.plural(1, "copy"), "1 copy")
        self.assertEqual(ui_view.plural(2, "copy", "copies"), "2 copies")
        self.assertEqual(ui_view.plural(3, "file"), "3 files")

    def test_history_when(self):
        now = time.mktime((2026, 12, 28, 15, 0, 0, 0, 0, -1))
        today = time.mktime((2026, 12, 28, 9, 5, 0, 0, 0, -1))
        self.assertEqual(ui_view.history_when(today, now), "Today at 09:05")
        yesterday = time.mktime((2026, 12, 27, 23, 59, 0, 0, 0, -1))
        self.assertEqual(ui_view.history_when(yesterday, now), "Yesterday at 23:59")
        earlier = time.mktime((2026, 3, 2, 8, 7, 0, 0, 0, -1))
        self.assertEqual(ui_view.history_when(earlier, now), "02 Mar at 08:07")
        last_year = time.mktime((2025, 3, 2, 8, 7, 0, 0, 0, -1))
        self.assertEqual(ui_view.history_when(last_year, now), "02 Mar 2025 at 08:07")
        self.assertEqual(ui_view.history_when(0, now), "Unknown time")

    def test_ago(self):
        now = time.time()
        self.assertEqual(ui_view.ago(now + 5), "just now")
        self.assertEqual(ui_view.ago(now - 120), "2 min ago")
        self.assertEqual(ui_view.ago(now - 7200), "2 h ago")
        self.assertRegex(ui_view.ago(now - 3 * 86400), r"^\d{2} \w{3}$")


class ThemeTests(unittest.TestCase):
    def test_both_palettes_define_the_same_keys(self):
        light = ui_theme.PALETTES["light"]
        midnight = ui_theme.PALETTES["midnight"]
        self.assertEqual(set(light), set(midnight))
        self.assertEqual(set(ui_theme.PALETTES), set(prefs.VALID_THEMES))
        self.assertTrue(all(isinstance(value, (str, tuple)) for value in light.values()))
        self.assertTrue(all(isinstance(value, (str, tuple)) for value in midnight.values()))

    def test_palette_for_falls_back_to_light(self):
        self.assertIs(ui_theme.palette_for("midnight"), ui_theme.PALETTES["midnight"])
        self.assertIs(ui_theme.palette_for("nope"), ui_theme.PALETTES["light"])

    def test_button_colors_cover_every_kind(self):
        kinds = ("primary", "success", "danger", "ghost", "soft", "banner_ghost", "secondary")
        for kind in kinds:
            for name, palette in ui_theme.PALETTES.items():
                colors = ui_theme.button_colors(kind, palette)
                self.assertEqual(len(colors), 5, f"{kind}/{name}")
                self.assertTrue(
                    all(isinstance(value, str) and value.startswith("#") for value in colors), f"{kind}/{name}"
                )

    def test_gui_exposes_v2_pages_and_helpers(self):
        for attr in (
            "_build_organize_page",
            "_build_duplicates_page",
            "_build_history_page",
            "_build_settings_page",
            "_request_theme",
            "_show_page",
            "_enter_maintenance",
            "_exit_maintenance",
            "_start_maintenance_check",
        ):
            self.assertTrue(hasattr(gui.JanitorApp, attr), attr)
        for helper in ("view_rows", "row_values", "row_tags", "plan_breakdown"):
            self.assertTrue(hasattr(gui, helper), helper)


if __name__ == "__main__":
    unittest.main()
