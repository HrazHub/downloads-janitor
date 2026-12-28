"""Duplicate studio page: exact-copy groups, keepers and a safe bulk action."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from . import core
from .ui_theme import FONT, GradientBar, make_button, make_scrollbar
from .ui_view import plural


class DuplicatesMixin:
    def _build_duplicates_page(self, parent: tk.Frame) -> tk.Frame:
        c = self.c
        page = tk.Frame(parent, bg=c["bg"])
        wrap = tk.Frame(page, bg=c["bg"])
        wrap.pack(fill="both", expand=True, padx=26, pady=(22, 18))

        self._page_header(
            wrap,
            "Duplicate studio",
            "Exact copies matched by size and SHA-256 content. The earliest copy is always kept \u2014 nothing is deleted.",
            badge_text="\u25cf  SHA-256 matching",
            badge_kind="info",
        )

        stats = tk.Frame(wrap, bg=c["bg"])
        stats.pack(fill="x", pady=(14, 14))
        for col in range(3):
            stats.columnconfigure(col, weight=1, uniform="dupstat")
        self.dup_stats: dict[str, tuple[tk.Label, tk.Label]] = {}
        tiles = (
            ("groups", "Duplicate groups", c["accent"]),
            ("copies", "Copies to set aside", c["warn"]),
            ("size", "Space in copies", c["success"]),
        )
        for index, (key, title, color) in enumerate(tiles):
            card, value_label, sub_label = self._make_stat_tile(stats, title, color)
            card.grid(row=0, column=index, sticky="ew", padx=(0 if index == 0 else 6, 0 if index == 2 else 6))
            self.dup_stats[key] = (value_label, sub_label)

        main = tk.Frame(wrap, bg=c["bg"])
        main.pack(fill="both", expand=True)
        main.rowconfigure(0, weight=1)
        main.columnconfigure(0, weight=1)
        main.columnconfigure(1, weight=0, minsize=270)
        # The side column is pinned to its design width by pack_propagate below.
        table_card = tk.Frame(main, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        table_card.grid(row=0, column=0, sticky="nsew")
        GradientBar(table_card, c["gradient"], bg=c["card"], height=4).pack(fill="x")

        top = tk.Frame(table_card, bg=c["card"])
        top.pack(fill="x", padx=16, pady=(12, 8))
        left = tk.Frame(top, bg=c["card"])
        left.pack(side="left", fill="x", expand=True)
        tk.Label(left, text="Duplicate groups", font=(FONT, 11, "bold"), bg=c["card"], fg=c["text"]).pack(anchor="w")
        self.dup_count_label = tk.Label(left, text="", font=(FONT, 9), bg=c["card"], fg=c["muted"])
        self.dup_count_label.pack(anchor="w", pady=(2, 0))
        self.dup_apply_btn = make_button(
            top, "Set aside duplicates", self.apply_duplicates, "primary", palette=c
        )
        self.dup_apply_btn.pack(side="right")

        body = tk.Frame(table_card, bg=c["card"])
        body.pack(fill="both", expand=True, padx=1, pady=(0, 1))
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=1)
        self.dup_tree = ttk.Treeview(
            body,
            columns=("role", "size", "destination"),
            show="tree headings",
            style="Janitor.Treeview",
            selectmode="browse",
        )
        self.dup_tree.heading("#0", text="Duplicate group / file", anchor="w")
        self.dup_tree.column("#0", width=250, minwidth=160, stretch=True, anchor="w")
        self.dup_tree.heading("role", text="Role", anchor="w")
        self.dup_tree.column("role", width=82, minwidth=70, stretch=False, anchor="w")
        self.dup_tree.heading("size", text="Size", anchor="e")
        self.dup_tree.column("size", width=78, minwidth=70, stretch=False, anchor="e")
        self.dup_tree.heading("destination", text="Where it goes", anchor="w")
        self.dup_tree.column("destination", width=200, minwidth=120, stretch=True, anchor="w")
        self.dup_tree.tag_configure("group", font=(FONT, 10, "bold"), foreground=c["text"], background=c["card_alt"])
        self.dup_tree.tag_configure("keeper", foreground=c["success_text"])
        self.dup_tree.tag_configure("copy", foreground=c["warn_text"])
        self.dup_tree.tag_configure("copy_excluded", foreground=c["excluded_fg"])
        self.dup_tree.grid(row=0, column=0, sticky="nsew")
        scroll = make_scrollbar(body, self.dup_tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.dup_tree.configure(yscrollcommand=scroll.set)

        self.dup_empty = tk.Label(
            body,
            text="Scan a folder to discover exact duplicates.",
            font=(FONT, 10),
            bg=c["card"],
            fg=c["muted"],
            justify="center",
            wraplength=380,
        )

        side = tk.Frame(main, bg=c["bg"], width=270)
        side.grid(row=0, column=1, sticky="ns", padx=(14, 0))
        side.pack_propagate(False)

        summary_card = tk.Frame(side, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        summary_card.pack(fill="x")
        sh = tk.Frame(summary_card, bg=c["card"])
        sh.pack(fill="x", padx=14, pady=(12, 6))
        tk.Label(sh, text="What happens here", font=(FONT, 10, "bold"), bg=c["card"], fg=c["text"]).pack(anchor="w")
        self.dup_summary_var = tk.StringVar(value="No scan yet.")
        tk.Label(
            sh,
            textvariable=self.dup_summary_var,
            font=(FONT, 9),
            bg=c["card"],
            fg=c["muted"],
            justify="left",
            anchor="w",
            wraplength=225,
        ).pack(anchor="w", pady=(4, 0))

        notes = tk.Frame(side, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        notes.pack(fill="x", pady=(14, 0))
        nh = tk.Frame(notes, bg=c["card"])
        nh.pack(fill="x", padx=14, pady=(12, 10))
        tk.Label(nh, text="Why it stays safe", font=(FONT, 10, "bold"), bg=c["card"], fg=c["text"]).pack(anchor="w")
        for line in (
            "The earliest copy stays in the folder and is filed normally.",
            "Extra copies move into _Duplicates \u2014 never deleted.",
            "Name clashes get a (1), (2)\u2026 suffix, never overwritten.",
            "Undo puts every copy back in one click.",
        ):
            row = tk.Frame(nh, bg=c["card"])
            row.pack(fill="x", pady=3)
            tk.Label(row, text="\u2713", font=(FONT, 9, "bold"), bg=c["card"], fg=c["success_text"]).pack(
                side="left", anchor="n"
            )
            tk.Label(
                row,
                text=line,
                font=(FONT, 9),
                bg=c["card"],
                fg=c["muted"],
                justify="left",
                anchor="w",
                wraplength=210,
            ).pack(side="left", padx=(6, 0))
        return page

    def _refresh_duplicates_page(self) -> None:
        tree = getattr(self, "dup_tree", None)
        if tree is None:
            return
        c = self.c
        tree.delete(*tree.get_children())
        result = self.scan_result
        groups = core.duplicate_groups(result) if result is not None else []
        included_map = {id(row["item"]): row["include"] for row in self.rows}

        total_copies = sum(group["count"] for group in groups)
        total_bytes = sum(group["bytes"] for group in groups)
        selected_copies = 0
        selected_bytes = 0
        for group in groups:
            keeper = group["keeper"] or "original"
            iid = f"dg{len(tree.get_children())}"
            tree.insert(
                "",
                "end",
                iid=iid,
                text=f"{keeper}  +  {plural(group['count'], 'copy', 'copies')}",
                values=("Group", core.human_size(group["bytes"]), f"{group['count']} copies in _Duplicates"),
                tags=("group",),
                open=True,
            )
            tree.insert(
                iid,
                "end",
                text=f"{keeper}  (kept)",
                values=("Keeper", "", "stays and is filed normally"),
                tags=("keeper",),
            )
            for copy in group["copies"]:
                included = included_map.get(id(copy), True)
                if included:
                    selected_copies += 1
                    selected_bytes += copy.size
                try:
                    dest = str(copy.dst.relative_to(result.folder)) if result is not None else str(copy.dst)
                except ValueError:
                    dest = str(copy.dst)
                tree.insert(
                    iid,
                    "end",
                    text=copy.src.name,
                    values=(
                        "Copy" if included else "Excluded",
                        core.human_size(copy.size),
                        dest if included else "excluded in Organize",
                    ),
                    tags=("copy",) if included else ("copy_excluded",),
                )

        if groups:
            self.dup_empty.place_forget()
            self.dup_count_label.config(
                text=f"{plural(len(groups), 'group')}  \u00b7  {plural(total_copies, 'copy', 'copies')}  \u00b7  {core.human_size(total_bytes)}"
            )
            if selected_copies:
                self.dup_summary_var.set(
                    f"{plural(selected_copies, 'copy', 'copies')} ({core.human_size(selected_bytes)}) "
                    "will move into _Duplicates. Keepers stay and are filed normally."
                )
            else:
                self.dup_summary_var.set(
                    f"{plural(total_copies, 'copy', 'copies')} found, but none are ticked in Organize right now."
                )
        else:
            if result is None:
                empty_text = "Scan a folder to discover exact duplicates."
                summary = "No scan yet. Head to Organize, scan a folder, and any exact copies will appear here."
                count_text = "No scan yet"
            else:
                empty_text = "No duplicates found \u2014 every file in this folder looks unique."
                summary = "Every file in this scan has unique content. Nothing to set aside."
                count_text = "No exact copies in this scan"
            self.dup_empty.config(text=empty_text)
            self.dup_empty.place(relx=0.5, rely=0.52, anchor="center")
            self.dup_empty.lift()
            self.dup_summary_var.set(summary)
            self.dup_count_label.config(text=count_text)

        values = {
            "groups": (f"{len(groups):,}", "earliest copy kept" if groups else "SHA-256 content match"),
            "copies": (f"{total_copies:,}", f"{selected_copies} selected now" if total_copies else "none found"),
            "size": (core.human_size(total_bytes) if total_bytes else "0 B", "never deleted" if total_bytes else "copies stay undoable"),
        }
        for key, (value, sub) in values.items():
            value_label, sub_label = self.dup_stats[key]
            value_label.config(text=value, fg=c["text"])
            sub_label.config(text=sub)

    def apply_duplicates(self) -> None:
        if self.busy or self.rendering or self.folder is None:
            return
        chosen = [row["item"] for row in self.rows if row["include"] and row.get("kind") == "duplicate"]
        if not chosen:
            messagebox.showinfo(
                "No duplicates selected",
                "Tick at least one duplicate row in Organize first, or rescan the folder.",
                parent=self.root,
            )
            return
        folder = self.folder
        total = sum(item.size for item in chosen)
        message = (
            f"Move {plural(len(chosen), 'duplicate copy', 'duplicate copies')} ({core.human_size(total)}) "
            f"into _Duplicates inside:\n{folder}\n\n"
            "The kept copies stay where they are and are filed normally. "
            "Nothing is deleted or overwritten, and you can undo this in one click."
        )
        if not messagebox.askokcancel("Set aside duplicates?", message, icon="question", parent=self.root):
            return
        self._launch_apply(chosen)
