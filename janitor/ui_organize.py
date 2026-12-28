"""Organize page and all scan/apply/undo interaction for the v2 workspace."""

from __future__ import annotations

import os
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import core, prefs
from .ui_theme import FONT, GradientBar, apply_segment_style, make_button, make_hscrollbar, make_scrollbar
from .ui_view import (
    ANCHORS,
    CHECK_OFF,
    CHECK_ON,
    COLUMNS,
    DEFAULT_EMPTY_TEXT,
    HEADINGS,
    SORTABLE_COLUMNS,
    SORT_ARROWS,
    STRETCH,
    WIDTHS,
    plural,
    row_tags,
    row_values,
    view_rows,
)

RENDER_CHUNK = 200


class OrganizeMixin:
    # ---- stat tiles shared by Organize / Duplicates / History ------------

    def _make_stat_tile(self, parent: tk.Misc, title: str, color: str, value: str = "0", sub: str = ""):
        c = self.c
        card = tk.Frame(parent, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        head = tk.Frame(card, bg=c["card"])
        head.pack(fill="x", padx=12, pady=(10, 0))
        dot = tk.Canvas(head, width=8, height=8, bg=c["card"], highlightthickness=0, bd=0)
        dot.create_oval(0, 0, 8, 8, fill=color, outline=color)
        dot.pack(side="left")
        tk.Label(head, text=title.upper(), font=(FONT, 8, "bold"), bg=c["card"], fg=c["muted"]).pack(
            side="left", padx=(6, 0)
        )
        value_label = tk.Label(card, text=value, font=(FONT, 19, "bold"), bg=c["card"], fg=c["text"], anchor="w")
        value_label.pack(fill="x", padx=12, pady=(3, 0))
        sub_label = tk.Label(
            card,
            text=sub,
            font=(FONT, 8),
            bg=c["card"],
            fg=c["muted"],
            anchor="w",
            justify="left",
            wraplength=190,
        )
        sub_label.pack(fill="x", padx=12, pady=(1, 9))
        card.bind(
            "<Configure>",
            lambda event, label=sub_label: label.config(wraplength=max(70, event.width - 26)),
            add="+",
        )
        return card, value_label, sub_label

    # ---- page builder -----------------------------------------------------

    def _build_organize_page(self, parent: tk.Frame) -> tk.Frame:
        c = self.c
        page = tk.Frame(parent, bg=c["bg"])
        footer_host = tk.Frame(page, bg=c["bg"])
        footer_host.pack(side="bottom", fill="x", padx=26, pady=(8, 12))
        wrap = tk.Frame(page, bg=c["bg"])
        wrap.pack(fill="both", expand=True, padx=26, pady=(16, 0))

        self._page_header(
            wrap,
            "Organize workspace",
            "Preview every planned move before anything touches the folder. Nothing moves until you click Apply.",
            badge_text="\u25cf  100% offline",
        )

        # Folder card ------------------------------------------------------
        folder_card = tk.Frame(wrap, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        folder_card.pack(fill="x", pady=(10, 10))
        GradientBar(folder_card, c["gradient"], bg=c["card"], height=3).pack(fill="x")
        inner = tk.Frame(folder_card, bg=c["card"])
        inner.pack(fill="x", padx=16, pady=(10, 10))
        inner.columnconfigure(0, weight=1)

        tk.Label(inner, text="TARGET FOLDER", font=(FONT, 8, "bold"), bg=c["card"], fg=c["muted"]).grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 4)
        )
        self.entry = tk.Entry(
            inner,
            textvariable=self.path_var,
            font=(FONT, 10),
            bg=c["input_bg"],
            fg=c["text"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=c["border"],
            highlightcolor=c["accent"],
            insertbackground=c["text"],
        )
        self.entry.grid(row=1, column=0, sticky="ew", ipady=5, ipadx=6)
        self.entry.bind("<Return>", lambda _e: self.start_scan())

        self.browse_btn = make_button(inner, "Browse\u2026", self.browse, "secondary", palette=c)
        self.browse_btn.grid(row=1, column=1, padx=(8, 0))
        self.scan_btn = make_button(inner, "Scan folder", self.start_scan, "primary", palette=c)
        self.scan_btn.grid(row=1, column=2, padx=(8, 0))

        opts = tk.Frame(inner, bg=c["card"])
        opts.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(8, 0))
        tk.Label(opts, text="Arrange by", font=(FONT, 9, "bold"), bg=c["card"], fg=c["text"]).pack(
            side="left", padx=(0, 8)
        )
        self.group_buttons: dict[str, tk.Button] = {}
        for mode, label in (("type", "File type"), ("month", "Month (YYYY-MM)")):
            btn = make_button(opts, label, lambda m=mode: self._set_group(m), "secondary", small=True, palette=c)
            btn.pack(side="left", padx=(0, 6))
            self.group_buttons[mode] = btn
        self.group_hint_var = tk.StringVar(value="")
        tk.Label(
            opts,
            textvariable=self.group_hint_var,
            font=(FONT, 8),
            bg=c["card"],
            fg=c["muted"],
            anchor="w",
            justify="left",
            wraplength=470,
        ).pack(side="left", fill="x", expand=True, padx=(6, 0))

        strip = tk.Frame(inner, bg=c["card_alt"], highlightbackground=c["border"], highlightthickness=1)
        strip.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(8, 0))
        self.summary_var = tk.StringVar(value="Pick a folder and hit Scan. Nothing moves until you click Apply.")
        tk.Label(
            strip,
            textvariable=self.summary_var,
            font=(FONT, 9),
            bg=c["card_alt"],
            fg=c["muted"],
            anchor="w",
            justify="left",
            padx=10,
            pady=4,
        ).pack(fill="x")

        # Stat tiles -------------------------------------------------------
        stats = tk.Frame(wrap, bg=c["bg"])
        stats.pack(fill="x", pady=(0, 10))
        for col in range(4):
            stats.columnconfigure(col, weight=1, uniform="stat")
        self.stat_values: dict[str, tuple[tk.Label, tk.Label]] = {}
        tiles = (
            ("scanned", "Files scanned", c["accent"]),
            ("planned", "Planned moves", "#0EA5E9"),
            ("dupes", "Duplicates", c["warn"]),
            ("size", "Space to move", c["success"]),
        )
        for index, (key, title, color) in enumerate(tiles):
            card, value_label, sub_label = self._make_stat_tile(stats, title, color)
            card.grid(row=0, column=index, sticky="nsew", padx=(0 if index == 0 else 5, 0 if index == 3 else 5))
            self.stat_values[key] = (value_label, sub_label)

        # Main area: plan table + insights --------------------------------
        main = tk.Frame(wrap, bg=c["bg"])
        main.pack(fill="both", expand=True)
        main.rowconfigure(0, weight=1)
        main.columnconfigure(0, weight=1)
        main.columnconfigure(1, weight=0, minsize=254)

        table_card = tk.Frame(main, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        table_card.grid(row=0, column=0, sticky="nsew")
        table_card.rowconfigure(2, weight=1)
        table_card.columnconfigure(0, weight=1)

        toolbar = tk.Frame(table_card, bg=c["card"])
        toolbar.grid(row=0, column=0, columnspan=2, sticky="ew", padx=14, pady=(12, 6))
        left = tk.Frame(toolbar, bg=c["card"])
        left.pack(side="left", fill="x", expand=True)
        tk.Label(left, text="Planned changes", font=(FONT, 11, "bold"), bg=c["card"], fg=c["text"]).pack(anchor="w")
        self.sel_label = tk.Label(left, text="", font=(FONT, 9), bg=c["card"], fg=c["muted"])
        self.sel_label.pack(anchor="w", pady=(2, 0))
        right = tk.Frame(toolbar, bg=c["card"])
        right.pack(side="right", anchor="n")
        self.none_btn = make_button(right, "Select none", self.select_none, "ghost", small=True, palette=c)
        self.none_btn.pack(side="right")
        self.all_btn = make_button(right, "Select all", self.select_all, "ghost", small=True, palette=c)
        self.all_btn.pack(side="right", padx=(0, 4))

        filters = tk.Frame(table_card, bg=c["card"])
        filters.grid(row=1, column=0, columnspan=2, sticky="ew", padx=14, pady=(2, 8))
        self.kind_buttons: dict[str, tk.Button] = {}
        for kind in ("all", "move", "duplicate"):
            btn = make_button(
                filters, "All", lambda k=kind: self._on_kind_filter(k), "secondary", small=True, palette=c
            )
            btn.pack(side="left", padx=(0, 5))
            self.kind_buttons[kind] = btn

        filter_box = tk.Frame(filters, bg=c["input_bg"], highlightbackground=c["border"], highlightthickness=1)
        filter_box.pack(side="right")
        tk.Label(filter_box, text="Search", font=(FONT, 9, "bold"), bg=c["input_bg"], fg=c["muted"], padx=6).pack(
            side="left"
        )
        self.filter_entry = tk.Entry(
            filter_box,
            textvariable=self.filter_var,
            font=(FONT, 9),
            bg=c["input_bg"],
            fg=c["text"],
            relief="flat",
            width=16,
            highlightthickness=0,
            insertbackground=c["text"],
        )
        self.filter_entry.pack(side="left", ipady=4)
        self.filter_clear = tk.Label(
            filter_box, text="\u2715", font=(FONT, 9, "bold"), bg=c["input_bg"], fg=c["muted"], cursor="hand2", padx=6
        )
        self.filter_clear.bind("<Button-1>", lambda _e: self.clear_filter())
        self.filter_clear.bind("<Enter>", lambda _e: self.filter_clear.config(fg=c["text"]))
        self.filter_clear.bind("<Leave>", lambda _e: self.filter_clear.config(fg=c["muted"]))
        if self.filter_var.get().strip():
            self.filter_clear.pack(side="left")
        self.filter_var.trace_add("write", lambda *_: self._on_filter_changed())
        self.filter_entry.bind("<Return>", lambda _e: self._apply_filter_now())
        self.filter_entry.bind("<Escape>", lambda _e: self.clear_filter())

        body = tk.Frame(table_card, bg=c["card"])
        body.grid(row=2, column=0, columnspan=2, sticky="nsew")
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=1)
        self._tree_body = body
        self.tree = ttk.Treeview(
            body, columns=COLUMNS, show="headings", style="Janitor.Treeview", selectmode="extended"
        )
        for column in COLUMNS:
            if column in SORTABLE_COLUMNS:
                self.tree.heading(
                    column,
                    text=HEADINGS[column],
                    anchor=ANCHORS[column],
                    command=lambda col=column: self._on_heading_click(col),
                )
            else:
                self.tree.heading(column, text=HEADINGS[column], anchor=ANCHORS[column])
            self.tree.column(
                column,
                width=WIDTHS[column],
                minwidth=WIDTHS[column] if column in ("include", "action", "size") else 70,
                stretch=STRETCH[column],
                anchor=ANCHORS[column],
            )
        self.tree.tag_configure("organize", foreground=c["text"])
        self.tree.tag_configure("duplicate", foreground=c["warn_text"])
        self.tree.tag_configure("excluded", foreground=c["excluded_fg"])
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll = make_scrollbar(body, self.tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        hscroll = make_hscrollbar(body, self.tree.xview)
        hscroll.grid(row=1, column=0, sticky="ew")
        self.tree.configure(yscrollcommand=scroll.set, xscrollcommand=hscroll.set)
        self.tree.bind("<Button-1>", self._on_click)
        self.tree.bind("<Double-1>", self._on_double_click)
        self.tree.bind("<space>", self._on_space)
        self.tree.bind("<Control-a>", self._on_ctrl_a)
        self.empty_label = tk.Label(body, text="", font=(FONT, 10), bg=c["card"], fg=c["muted"], justify="center")
        self._show_empty(DEFAULT_EMPTY_TEXT)

        # Right insights column --------------------------------------------
        side = tk.Frame(main, bg=c["bg"], width=254)
        side.grid(row=0, column=1, sticky="ns", padx=(14, 0))
        # Children are packed, so pack_propagate is what pins the side column.
        side.pack_propagate(False)
        breakdown_card = tk.Frame(side, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        breakdown_card.pack(fill="x")
        bh = tk.Frame(breakdown_card, bg=c["card"])
        bh.pack(fill="x", padx=14, pady=(12, 6))
        tk.Label(bh, text="Plan breakdown", font=(FONT, 10, "bold"), bg=c["card"], fg=c["text"]).pack(anchor="w")
        tk.Label(bh, text="Included files by destination", font=(FONT, 8), bg=c["card"], fg=c["muted"]).pack(
            anchor="w", pady=(2, 0)
        )
        self.breakdown_body = tk.Frame(breakdown_card, bg=c["card"])
        self.breakdown_body.pack(fill="x", padx=14, pady=(4, 12))

        safety = tk.Frame(side, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)

        def _fit_side(event, breakdown=breakdown_card, guard=safety) -> None:
            # On short windows the guardrail card is dropped so the breakdown
            # card above it is never cut in half.
            need = breakdown.winfo_reqheight() + guard.winfo_reqheight() + 14
            if event.height >= need:
                if not guard.winfo_ismapped():
                    guard.pack(fill="x", pady=(14, 0))
            elif guard.winfo_ismapped():
                guard.pack_forget()

        side.bind("<Configure>", _fit_side, add="+")
        safety.pack(fill="x", pady=(14, 0))
        sh = tk.Frame(safety, bg=c["card"])
        sh.pack(fill="x", padx=14, pady=(12, 8))
        tk.Label(sh, text="Built-in guardrails", font=(FONT, 10, "bold"), bg=c["card"], fg=c["text"]).pack(anchor="w")
        for line in (
            "Moves only \u2014 nothing is deleted",
            "Never overwrites existing files",
            "Undo any run in one click",
            "Top-level files only",
        ):
            row = tk.Frame(sh, bg=c["card"])
            row.pack(fill="x", pady=2)
            tk.Label(row, text="\u2713", font=(FONT, 9, "bold"), bg=c["card"], fg=c["success_text"]).pack(side="left")
            tk.Label(
                row, text=line, font=(FONT, 9), bg=c["card"], fg=c["muted"], anchor="w", justify="left", wraplength=195
            ).pack(side="left", padx=(6, 0))

        # Footer action bar (pinned below the scrolling area) ---------------
        footer = tk.Frame(footer_host, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        footer.pack(fill="x")
        fin = tk.Frame(footer, bg=c["card"])
        fin.pack(fill="x", padx=14, pady=10)
        self.undo_label = tk.Label(fin, text="", font=(FONT, 9), bg=c["card"], fg=c["muted"], anchor="w")
        self.undo_label.pack(side="left", fill="x", expand=True)
        self.apply_btn = make_button(fin, "Apply moves", self.start_apply, "success", palette=c)
        self.apply_btn.pack(side="right")
        self.open_btn = make_button(fin, "Open folder", self.open_folder, "secondary", palette=c)
        self.open_btn.pack(side="right", padx=(0, 8))
        self.undo_btn = make_button(fin, "Undo last run", self.start_undo, "secondary", palette=c)
        self.undo_btn.pack(side="right", padx=(0, 8))
        return page

    # ---- filter / kind / sort -------------------------------------------

    def _kind_name(self, kind: str) -> str:
        return {"all": "All", "move": "Moves", "duplicate": "Duplicates"}.get(kind, kind)

    def _kind_label(self, kind: str) -> str:
        if not self.rows:
            return self._kind_name(kind)
        total = len(self.rows)
        duplicates = sum(1 for row in self.rows if row.get("kind") == "duplicate")
        counts = {"all": total, "move": total - duplicates, "duplicate": duplicates}
        return f"{self._kind_name(kind)} {counts.get(kind, 0):,}"

    def _update_kind_labels(self) -> None:
        buttons = getattr(self, "kind_buttons", None)
        if not buttons:
            return
        for kind, btn in buttons.items():
            btn.config(text=self._kind_label(kind))

    def _style_kind_buttons(self) -> None:
        buttons = getattr(self, "kind_buttons", None)
        if not buttons:
            return
        for kind, btn in buttons.items():
            apply_segment_style(btn, kind == self.kind_filter)

    def _style_group_buttons(self) -> None:
        buttons = getattr(self, "group_buttons", None)
        if not buttons:
            return
        for mode, btn in buttons.items():
            apply_segment_style(btn, mode == self.group_mode)

    def _update_group_hint(self) -> None:
        if not hasattr(self, "group_hint_var"):
            return
        if self.group_mode == "month":
            text = "Every file goes into a YYYY-MM folder by modified date; duplicates still go to _Duplicates."
        else:
            text = "Files go into Images, Documents, Videos, Audio, Archives, Installers or Code; unknown types stay put."
        self.group_hint_var.set(text)

    def _on_kind_filter(self, kind: str) -> None:
        if self.busy or kind not in ("all", "move", "duplicate") or kind == self.kind_filter:
            return
        self.kind_filter = kind
        self._style_kind_buttons()
        self._render_view(reset_scroll=True)

    def focus_filter(self) -> str:
        if not self.busy:
            self.filter_entry.focus_set()
            self.filter_entry.select_range(0, "end")
            self.filter_entry.icursor("end")
        return "break"

    def clear_filter(self) -> str:
        if getattr(self, "_filter_job", None) is not None:
            try:
                self.root.after_cancel(self._filter_job)
            except Exception:
                pass
            self._filter_job = None
        if self.filter_var.get():
            self._suspend_filter = True
            self.filter_var.set("")
            self._suspend_filter = False
        self._apply_filter_now()
        return "break"

    def _on_filter_changed(self) -> None:
        if self._suspend_filter:
            return
        if getattr(self, "_filter_job", None) is not None:
            try:
                self.root.after_cancel(self._filter_job)
            except Exception:
                pass
        self._filter_job = self.root.after(140, self._apply_filter_now)

    def _apply_filter_now(self) -> None:
        if getattr(self, "_filter_job", None) is not None:
            try:
                self.root.after_cancel(self._filter_job)
            except Exception:
                pass
            self._filter_job = None
        raw = self.filter_var.get()
        if raw.strip():
            if not self.filter_clear.winfo_ismapped():
                self.filter_clear.pack(side="left")
        else:
            self.filter_clear.pack_forget()
        if self.busy:
            return
        self.filter_text = raw.strip().lower()
        self._render_view(reset_scroll=True)

    def _update_headings(self) -> None:
        for column in SORTABLE_COLUMNS:
            label = HEADINGS[column]
            if column == self.sort_column:
                label += SORT_ARROWS[self.sort_reverse]
            self.tree.heading(column, text=label)

    def _on_heading_click(self, column: str) -> None:
        if self.busy or self.rendering or not self.rows or column not in SORTABLE_COLUMNS:
            return
        if self.sort_column == column:
            if self.sort_reverse:
                self.sort_column = None
                self.sort_reverse = False
            else:
                self.sort_reverse = True
        else:
            self.sort_column = column
            self.sort_reverse = column == "size"
        self._update_headings()
        self._render_view(reset_scroll=True)

    def _reset_view_state(self) -> None:
        if getattr(self, "_filter_job", None) is not None:
            try:
                self.root.after_cancel(self._filter_job)
            except Exception:
                pass
            self._filter_job = None
        self._suspend_filter = True
        self.filter_var.set("")
        self._suspend_filter = False
        self.filter_text = ""
        self.kind_filter = "all"
        self.filter_clear.pack_forget()
        self.sort_column = None
        self.sort_reverse = False
        self._style_kind_buttons()
        self._update_headings()

    # ---- plan rows / tree rendering ---------------------------------------

    @staticmethod
    def _make_rows(result: core.ScanResult) -> list[dict]:
        rows: list[dict] = []
        for order, item in enumerate(result.items):
            name = item.src.name
            try:
                destination = str(item.dst.relative_to(result.folder))
            except ValueError:
                destination = str(item.dst)
            action = "Duplicate" if item.action == "duplicate" else "Move"
            rows.append(
                {
                    "item": item,
                    "include": True,
                    "iid": f"r{order}",
                    "order": order,
                    "kind": "duplicate" if item.action == "duplicate" else "move",
                    "action": action,
                    "name": name,
                    "category": item.category,
                    "dest": destination,
                    "size": item.size,
                    "size_text": core.human_size(item.size),
                    "haystack": f"{name} {item.category} {destination} {action} {item.note}".lower(),
                }
            )
        return rows

    def _cancel_render(self) -> None:
        self._render_generation += 1
        if getattr(self, "_render_job", None) is not None:
            try:
                self.root.after_cancel(self._render_job)
            except Exception:
                pass
            self._render_job = None
        self.rendering = False

    def _update_empty_message(self) -> None:
        if not self.rows:
            self._show_empty(self._scan_empty_text)
        elif not self._view:
            if self.filter_text:
                self._show_empty(
                    f"No files match \u201c{self.filter_var.get().strip()}\u201d.\nTry another word or clear the search.")
            elif self.kind_filter == "duplicate":
                self._show_empty("No duplicates in this plan \u2014 every file looks unique.")
            elif self.kind_filter == "move":
                self._show_empty("No moves to show in this plan.")
            else:
                self._show_empty(self._scan_empty_text)
        else:
            self._hide_empty()

    def _render_view(self, reset_scroll: bool = False) -> None:
        self._cancel_render()
        generation = self._render_generation
        self.tree.delete(*self.tree.get_children())
        self._displayed = set()
        self._view = view_rows(
            self.rows, self.filter_text, self.sort_column, self.sort_reverse, self.kind_filter
        )
        self.rendering = True
        if reset_scroll:
            self.tree.yview_moveto(0)
        self._update_empty_message()
        self._sync_buttons()
        self._render_chunk(generation, 0)

    def _render_chunk(self, generation: int, start: int) -> None:
        if generation != self._render_generation:
            return
        end = min(start + RENDER_CHUNK, len(self._view))
        tree = self.tree
        for row in self._view[start:end]:
            iid = row["iid"]
            tree.insert("", "end", iid=iid, values=row_values(row), tags=row_tags(row))
            self._displayed.add(iid)
        if start == 0 and end > 0:
            self._hide_empty()
        if end < len(self._view):
            self._render_job = self.root.after(1, self._render_chunk, generation, end)
        else:
            self._render_job = None
            self.rendering = False
            self._sync_buttons()

    def _toggle(self, iid: str) -> None:
        if self.busy:
            return
        row = self._row_by_iid.get(iid)
        if row is None or iid not in self._displayed:
            return
        row["include"] = not row["include"]
        self.tree.set(iid, "include", CHECK_ON if row["include"] else CHECK_OFF)
        self.tree.item(iid, tags=row_tags(row))
        self._update_plan_ui()
        self._sync_buttons()

    def _on_click(self, event) -> str | None:
        if self.tree.identify_region(event.x, event.y) != "cell":
            return None
        if self.tree.identify_column(event.x) == "#1":
            iid = self.tree.identify_row(event.y)
            if iid:
                self._toggle(iid)
            return "break"
        return None

    def _on_double_click(self, event) -> str | None:
        if self.tree.identify_region(event.x, event.y) != "cell":
            return None
        iid = self.tree.identify_row(event.y)
        if iid:
            self._toggle(iid)
        return "break"

    def _on_space(self, _event=None) -> str:
        for iid in self.tree.selection():
            self._toggle(iid)
        return "break"

    def _on_ctrl_a(self, _event=None) -> str:
        self.select_all()
        return "break"

    def select_all(self) -> None:
        self._set_all_included(True)

    def select_none(self) -> None:
        self._set_all_included(False)

    def _set_all_included(self, include: bool) -> None:
        if self.busy or self.rendering or not self.rows:
            return
        changed = False
        displayed = self._displayed
        for row in self.rows:
            if row["include"] != include:
                row["include"] = include
                changed = True
                iid = row["iid"]
                if iid in displayed:
                    self.tree.set(iid, "include", CHECK_ON if include else CHECK_OFF)
                    self.tree.item(iid, tags=row_tags(row))
        if changed:
            self._update_plan_ui()
            self._sync_buttons()

    # ---- live stats / breakdown panel -------------------------------------

    def _update_plan_ui(self) -> None:
        if not hasattr(self, "stat_values"):
            return
        c = self.c
        result = self.scan_result
        folder_name = self.folder.name if self.folder else ""
        if result is None:
            scanned, scanned_sub = "0", "no folder scanned yet"
        else:
            scanned = f"{result.scanned:,}"
            scanned_sub = f"inside {folder_name}" if folder_name else "folder"

        included = [row for row in self.rows if row["include"]]
        inc_count = len(included)
        inc_bytes = sum(int(row["size"]) for row in included)
        organized = sum(1 for row in included if row.get("kind") == "move")
        duplicates = inc_count - organized
        planned = f"{inc_count:,}"
        if inc_count:
            parts = []
            if organized:
                parts.append(f"{organized:,} to organize")
            if duplicates:
                parts.append(f"{duplicates:,} duplicate{'s' if duplicates != 1 else ''}")
            planned_sub = " \u00b7 ".join(parts)
        else:
            planned_sub = "nothing selected"

        dup_total = result.duplicate_count if result else 0
        dup_groups = result.duplicate_groups if result else 0
        dup_value = f"{dup_total:,}"
        dup_sub = f"in {plural(dup_groups, 'group')} \u00b7 SHA-256" if dup_total else "no exact copies"
        size_value = core.human_size(inc_bytes) if inc_count else "0 B"
        size_sub = "ready to move" if inc_count else ("scan a folder" if result is None else "nothing selected")

        values = {
            "scanned": (scanned, scanned_sub),
            "planned": (planned, planned_sub),
            "dupes": (dup_value, dup_sub),
            "size": (size_value, size_sub),
        }
        for key, (value, sub) in values.items():
            value_label, sub_label = self.stat_values[key]
            value_label.config(text=value, fg=c["text"])
            sub_label.config(text=sub)
        self._refresh_breakdown()
        self._update_kind_labels()

    def _draw_bar(self, canvas: tk.Canvas, fraction: float, color: str) -> None:
        width = canvas.winfo_width()
        height = canvas.winfo_height()
        if width <= 1 or height <= 1:
            return
        canvas.delete("all")
        canvas.create_rectangle(0, 0, width, height, fill=self.c["bar_bg"], outline="")
        fill_width = max(4, int(width * max(0.0, min(1.0, fraction))))
        canvas.create_rectangle(0, 0, min(width, fill_width), height, fill=color, outline="")

    def _refresh_breakdown(self) -> None:
        body = getattr(self, "breakdown_body", None)
        if body is None:
            return
        c = self.c
        for child in body.winfo_children():
            child.destroy()
        included = [row for row in self.rows if row["include"]]
        if not included:
            tk.Label(
                body,
                text="Nothing selected yet.\nScan a folder or tick rows to see the mix.",
                font=(FONT, 9),
                bg=c["card"],
                fg=c["muted"],
                justify="left",
                anchor="w",
                wraplength=210,
            ).pack(anchor="w", pady=4)
            return
        entries = self._breakdown_entries()
        total = sum(entry["count"] for entry in entries) or 1
        colors = c["cat_colors"]
        for index, entry in enumerate(entries[:6]):
            category = entry["category"]
            display = "Duplicates" if category == "Duplicate" else category
            color = c["warn"] if category == "Duplicate" else colors[index % len(colors)]
            row = tk.Frame(body, bg=c["card"])
            row.pack(fill="x", pady=(0, 8))
            top = tk.Frame(row, bg=c["card"])
            top.pack(fill="x")
            tk.Label(top, text=display, font=(FONT, 9, "bold"), bg=c["card"], fg=c["text"], anchor="w").pack(
                side="left"
            )
            tk.Label(
                top,
                text=f"{entry['count']:,} \u00b7 {core.human_size(entry['bytes'])}",
                font=(FONT, 8),
                bg=c["card"],
                fg=c["muted"],
            ).pack(side="right")
            bar = tk.Canvas(row, height=6, bg=c["card"], highlightthickness=0, bd=0)
            bar.pack(fill="x", pady=(4, 0))
            fraction = entry["count"] / total
            bar.bind("<Configure>", lambda _e, cv=bar, f=fraction, col=color: self._draw_bar(cv, f, col))
        if len(entries) > 6:
            tk.Label(
                body,
                text=f"+{len(entries) - 6} more categories",
                font=(FONT, 8),
                bg=c["card"],
                fg=c["muted"],
                anchor="w",
            ).pack(anchor="w", pady=(0, 4))

    def _breakdown_entries(self) -> list[dict]:
        from .ui_view import plan_breakdown

        return plan_breakdown(self.rows, only_included=True)

    # ---- navigation actions around the plan -------------------------------

    def browse(self) -> None:
        if self.busy:
            return
        current = Path(self.path_var.get().strip().strip('"') or str(self.initial_folder))
        initial = current if current.is_dir() else Path.home()
        chosen = filedialog.askdirectory(
            parent=self.root, initialdir=str(initial), title="Choose a folder to tidy", mustexist=True
        )
        if chosen:
            self.path_var.set(str(Path(chosen)))
            self.start_scan()

    def open_folder(self) -> None:
        folder = self.folder
        if folder is None or not folder.is_dir():
            messagebox.showinfo("Nothing to open", "Scan a folder first.", parent=self.root)
            return
        try:
            os.startfile(str(folder))  # type: ignore[attr-defined]
        except OSError as exc:
            messagebox.showerror("Couldn't open folder", str(exc), parent=self.root)

    def _set_group(self, mode: str) -> None:
        if self.busy or mode not in ("type", "month") or mode == self.group_mode:
            return
        self.group_mode = mode
        self._style_group_buttons()
        self._update_group_hint()
        prefs.set_setting("last_group_by", mode)
        if self.folder is not None and self.folder.is_dir():
            self._begin_scan(self.folder)
        self._sync_buttons()

    def _on_group_toggle(self) -> None:
        self._set_group("month" if self.group_mode == "type" else "type")

    # ---- scanning ---------------------------------------------------------

    def start_scan(self) -> None:
        if self.busy:
            return
        raw = self.path_var.get().strip().strip('"')
        if not raw:
            messagebox.showwarning("Choose a folder", "Type or browse to a folder first.", parent=self.root)
            return
        try:
            folder = core.validate_folder(raw)
        except ValueError as exc:
            messagebox.showerror("Can't scan that folder", str(exc), parent=self.root)
            return
        self._begin_scan(folder)

    def _begin_scan(self, folder: Path) -> None:
        self._scan_serial += 1
        serial = self._scan_serial
        self._cancel_render()
        group_by = self.group_mode
        self.path_var.set(str(folder))
        if self.settings.get("remember_last_folder", True):
            prefs.set_setting("last_folder", str(folder))
        prefs.set_setting("last_group_by", group_by)
        self._set_busy(True)
        self.summary_var.set("Scanning\u2026")
        self.tree.delete(*self.tree.get_children())
        self._displayed = set()
        self._view = []
        self._show_empty("Scanning\u2026")
        self._sync_buttons()
        threading.Thread(target=self._scan_worker, args=(folder, group_by, serial), daemon=True).start()

    def _auto_scan(self, path_text: str) -> None:
        if self.busy or not path_text or self._in_maintenance():
            return
        try:
            folder = core.validate_folder(path_text)
        except ValueError:
            return
        self.path_var.set(str(folder))
        self._begin_scan(folder)

    def _scan_worker(self, folder: Path, group_by: str, serial: int) -> None:
        last_post = [0.0]

        def progress(stage: str, done: int, total: int) -> None:
            now = time.monotonic()
            if done >= total or now - last_post[0] >= 0.1:
                last_post[0] = now
                self._post(self._scan_progress, serial, stage, done, total)

        try:
            result = core.scan_folder(folder, group_by=group_by, progress=progress)
        except Exception as exc:  # noqa: BLE001
            self._post(self._scan_failed, serial, str(exc))
        else:
            self._post(self._scan_done, serial, result)

    def _scan_progress(self, serial: int, stage: str, done: int, total: int) -> None:
        if serial != self._scan_serial or not self.busy:
            return
        if stage == "hashing" and total:
            line = f"Scanning\u2026 checking duplicate content ({done:,}/{total:,})"
        else:
            line = "Scanning\u2026"
        self.summary_var.set(line)
        if self.empty_label.winfo_ismapped():
            self.empty_label.config(text=line)

    def _scan_done(self, serial: int, result: core.ScanResult) -> None:
        if serial != self._scan_serial:
            return
        self.scan_result = result
        self.folder = result.folder
        self.rows = self._make_rows(result)
        self._row_by_iid = {row["iid"]: row for row in self.rows}
        self._reset_view_state()
        self._scan_empty_text = self._empty_text_for(result)
        self.summary_var.set(self._describe_scan(result))
        self._set_busy(False)
        self._render_view(reset_scroll=True)
        self._update_plan_ui()
        self._refresh_undo()
        self._refresh_duplicates_page()
        self._sync_buttons()

    def _scan_failed(self, serial: int, message: str) -> None:
        if serial != self._scan_serial:
            return
        self._cancel_render()
        self.scan_result = None
        self.rows = []
        self._row_by_iid = {}
        self._view = []
        self._displayed = set()
        self._reset_view_state()
        self.tree.delete(*self.tree.get_children())
        self._scan_empty_text = "The scan failed \u2014 see the message for details."
        self._show_empty(self._scan_empty_text)
        self.summary_var.set("The scan failed.")
        self._set_busy(False)
        self._update_plan_ui()
        self._refresh_duplicates_page()
        self._sync_buttons()
        messagebox.showerror("Scan failed", message, parent=self.root)

    @staticmethod
    def _empty_text_for(result: core.ScanResult) -> str:
        if result.scanned == 0:
            return "This folder is empty \u2014 nothing to tidy."
        if result.untouched and not result.items:
            return f"Nothing to tidy here \u2014 the {plural(result.untouched, 'unmatched file')} will stay where they are."
        if not result.items:
            return "Nothing to tidy here \u2014 this folder is already clean."
        return DEFAULT_EMPTY_TEXT

    @staticmethod
    def _describe_scan(result: core.ScanResult) -> str:
        parts = [f"{plural(result.scanned, 'file')} scanned"]
        if result.organize_count:
            if result.group_by == "month":
                parts.append(f"{result.organize_count} to file by month")
            else:
                parts.append(f"{result.organize_count} to organize")
        if result.duplicate_count:
            parts.append(f"{plural(result.duplicate_count, 'duplicate')} to set aside")
        if result.untouched:
            parts.append(f"{result.untouched} left untouched")
        if result.items:
            parts.append(f"{core.human_size(result.total_bytes)} to move")
        return "  \u00b7  ".join(parts)

    # ---- applying ---------------------------------------------------------

    def start_apply(self) -> None:
        if self.busy or self.rendering or self.folder is None:
            return
        chosen = [row["item"] for row in self.rows if row["include"]]
        if not chosen:
            return
        folder = self.folder
        total = sum(item.size for item in chosen)
        duplicates = sum(1 for item in chosen if item.action == "duplicate")
        organized = len(chosen) - duplicates
        details = []
        if organized:
            folder_kind = "month folders" if self.group_mode == "month" else "type folders"
            details.append(f"{plural(organized, 'file')} filed into {folder_kind}")
        if duplicates:
            details.append(f"{plural(duplicates, 'duplicate')} moved into _Duplicates")
        message = (
            f"Move {plural(len(chosen), 'file')} ({core.human_size(total)}) inside:\n{folder}\n\n"
            + "\n".join(f"\u2022 {line}" for line in details)
            + "\n\nNo files are deleted or overwritten, and you can undo this in one click."
        )
        if not messagebox.askokcancel("Apply changes?", message, icon="question", parent=self.root):
            return
        self._launch_apply(chosen)

    def _launch_apply(self, chosen: list[core.PlanItem]) -> None:
        if self.busy or self.rendering or self.folder is None or not chosen:
            return
        folder = self.folder
        self._set_busy(True)
        self.summary_var.set(f"Moving\u2026 0 of {len(chosen):,}")
        # Non-daemon: even if the window closes, an in-flight move must finish and be journaled.
        threading.Thread(target=self._apply_worker, args=(folder, chosen), daemon=False).start()

    def _apply_worker(self, folder: Path, chosen: list[core.PlanItem]) -> None:
        total = len(chosen)
        last_post = [0.0]

        def progress(done: int, _total: int) -> None:
            now = time.monotonic()
            if done >= total or now - last_post[0] >= 0.08:
                last_post[0] = now
                self._post(self._apply_progress, done, total)

        try:
            result = core.apply_items(folder, chosen, progress=progress)
        except Exception as exc:  # noqa: BLE001
            self._post(self._operation_failed, "Apply failed", str(exc))
        else:
            self._post(self._apply_done, result)

    def _apply_progress(self, done: int, total: int) -> None:
        if self.busy:
            self.summary_var.set(f"Moving\u2026 {done:,} of {total:,}")

    def _apply_done(self, result: core.ApplyResult) -> None:
        self._set_busy(False)
        self._refresh_undo()
        self._sync_buttons()
        lines = [f"Moved {plural(result.moved, 'file')} ({core.human_size(result.bytes_moved)})."]
        if result.moved_duplicates:
            lines.append(f"{plural(result.moved_duplicates, 'duplicate')} set aside in _Duplicates.")
        if result.errors:
            lines.append("")
            lines.append(f"{plural(len(result.errors), 'file')} could not be moved:")
            lines.extend(f"\u2022 {error}" for error in result.errors[:6])
            if len(result.errors) > 6:
                lines.append(f"\u2026and {len(result.errors) - 6} more.")
            messagebox.showwarning("Partly done", "\n".join(lines), parent=self.root)
        else:
            lines.append("")
            lines.append("Nothing was deleted. Use \u201cUndo last run\u201d to put everything back.")
            messagebox.showinfo("All done", "\n".join(lines), parent=self.root)
        if self.folder is not None and self.folder.is_dir():
            self._begin_scan(self.folder)

    # ---- undo -------------------------------------------------------------

    def start_undo(self) -> None:
        if self.busy or self.rendering:
            return
        info = core.undo_info()
        if not info:
            return
        message = (
            f"Restore {plural(info['count'], 'file')} ({core.human_size(info['bytes'])}) to:\n{info['folder']}\n\n"
            "Folders created by that run are removed again if they end up empty. "
            "Files whose original name has been reused are skipped, not overwritten."
        )
        if not messagebox.askokcancel("Undo last run?", message, icon="question", parent=self.root):
            return
        self._set_busy(True)
        self.summary_var.set("Restoring files\u2026")
        threading.Thread(target=self._undo_worker, daemon=False).start()

    def _undo_worker(self) -> None:
        try:
            result = core.undo_last()
        except Exception as exc:  # noqa: BLE001
            self._post(self._operation_failed, "Undo failed", str(exc))
        else:
            self._post(self._undo_done, result)

    def _undo_done(self, result: core.UndoResult) -> None:
        self._set_busy(False)
        self._refresh_undo()
        self._sync_buttons()
        folder_name = Path(result.folder).name if result.folder else "the folder"
        if result.restored and not result.failed:
            messagebox.showinfo(
                "Undone", f"Restored {plural(result.restored, 'file')} to \u201c{folder_name}\u201d.", parent=self.root
            )
        elif result.failed:
            lines = [
                f"Restored {plural(result.restored, 'file')}; {plural(result.failed, 'file')} could not be restored:"
            ]
            lines.extend(f"\u2022 {message}" for message in result.messages[:6])
            lines.append("")
            lines.append("Fix the conflicts above and click Undo again to retry the rest.")
            messagebox.showwarning("Undo partly done", "\n".join(lines), parent=self.root)
        else:
            messagebox.showinfo("Nothing to undo", "There is no earlier run left to undo.", parent=self.root)
        if self.folder is not None and self.folder.is_dir():
            self._begin_scan(self.folder)

    def _operation_failed(self, title: str, message: str) -> None:
        self._set_busy(False)
        self._refresh_undo()
        if self.scan_result is not None:
            self.summary_var.set(self._describe_scan(self.scan_result))
        self._sync_buttons()
        messagebox.showerror(title, message, parent=self.root)

