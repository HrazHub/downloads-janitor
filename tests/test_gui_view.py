import unittest

from janitor import gui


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


if __name__ == "__main__":
    unittest.main()
