"""History page: saved runs, their moves, and one-click undo of the latest run."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import ttk

from . import core
from .ui_theme import FONT, GradientBar, make_button, make_scrollbar
from .ui_view import history_when, plural


class HistoryMixin:
    def _build_history_page(self, parent: tk.Frame) -> tk.Frame:
        c = self.c
        page = tk.Frame(parent, bg=c["bg"])
        wrap = tk.Frame(page, bg=c["bg"])
        wrap.pack(fill="both", expand=True, padx=26, pady=(22, 18))

        self._page_header(
            wrap,
            "Activity history",
            "Every applied run is journaled on this PC. Inspect what moved, then undo the latest run in one click.",
            badge_text=f"\u25cf  Last {core.MAX_JOURNAL_RUNS} runs kept",
            badge_kind="info",
        )

        main = tk.Frame(wrap, bg=c["bg"])
        main.pack(fill="both", expand=True, pady=(14, 0))
        main.rowconfigure(0, weight=1)
        main.columnconfigure(0, weight=1)
        main.columnconfigure(1, weight=0, minsize=270)

        table_card = tk.Frame(main, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        table_card.grid(row=0, column=0, sticky="nsew")
        GradientBar(table_card, c["gradient"], bg=c["card"], height=4).pack(fill="x")

        top = tk.Frame(table_card, bg=c["card"])
        top.pack(fill="x", padx=16, pady=(12, 8))
        left = tk.Frame(top, bg=c["card"])
        left.pack(side="left", fill="x", expand=True)
        tk.Label(left, text="Saved runs", font=(FONT, 11, "bold"), bg=c["card"], fg=c["text"]).pack(anchor="w")
        self.history_count_label = tk.Label(left, text="", font=(FONT, 9), bg=c["card"], fg=c["muted"])
        self.history_count_label.pack(anchor="w", pady=(2, 0))
        self.history_undo_btn = make_button(top, "Undo latest run", self.start_undo, "secondary", palette=c)
        self.history_undo_btn.pack(side="right")

        body = tk.Frame(table_card, bg=c["card"])
        body.pack(fill="both", expand=True, padx=1, pady=(0, 1))
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=1)
        self.history_tree = ttk.Treeview(
            body,
            columns=("when", "folder", "files", "size", "state"),
            show="headings",
            style="Janitor.Treeview",
            selectmode="browse",
        )
        headings = (
            ("when", "When", 112, False, "w"),
            ("folder", "Folder", 80, True, "w"),
            ("files", "Files", 42, False, "e"),
            ("size", "Size", 58, False, "e"),
            ("state", "Status", 68, False, "w"),
        )
        for column, text, width, stretch, anchor in headings:
            self.history_tree.heading(column, text=text, anchor=anchor)
            self.history_tree.column(column, width=width, minwidth=width if not stretch else 90, stretch=stretch, anchor=anchor)
        self.history_tree.tag_configure("latest", foreground=c["accent_text"])
        self.history_tree.tag_configure("earlier", foreground=c["muted"])
        self.history_tree.grid(row=0, column=0, sticky="nsew")
        scroll = make_scrollbar(body, self.history_tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.history_tree.configure(yscrollcommand=scroll.set)
        self.history_tree.bind("<<TreeviewSelect>>", self._on_history_select)

        self.history_empty = tk.Label(
            body,
            text="No runs recorded yet.\nApply a plan and it will show up here, ready to undo.",
            font=(FONT, 10),
            bg=c["card"],
            fg=c["muted"],
            justify="center",
        )

        side = tk.Frame(main, bg=c["bg"], width=270)
        side.grid(row=0, column=1, sticky="ns", padx=(14, 0))
        side.pack_propagate(False)
        detail_card = tk.Frame(side, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        detail_card.pack(fill="both", expand=True)
        inner = tk.Frame(detail_card, bg=c["card"])
        inner.pack(fill="both", expand=True, padx=16, pady=14)
        tk.Label(inner, text="RUN DETAILS", font=(FONT, 8, "bold"), bg=c["card"], fg=c["muted"]).pack(anchor="w")
        self.history_detail_title = tk.Label(
            inner,
            text="No run selected",
            font=(FONT, 12, "bold"),
            bg=c["card"],
            fg=c["text"],
            anchor="w",
            justify="left",
            wraplength=240,
        )
        self.history_detail_title.pack(anchor="w", pady=(4, 0))
        self.history_detail_sub = tk.Label(
            inner,
            text="",
            font=(FONT, 9),
            bg=c["card"],
            fg=c["muted"],
            anchor="w",
            justify="left",
            wraplength=240,
        )
        self.history_detail_sub.pack(anchor="w", pady=(3, 0))
        divider = tk.Frame(inner, bg=c["border"], height=1)
        divider.pack(fill="x", pady=(10, 8))
        text_frame = tk.Frame(inner, bg=c["card"])
        text_frame.pack(fill="both", expand=True)
        text_frame.rowconfigure(0, weight=1)
        text_frame.columnconfigure(0, weight=1)
        self.history_detail = tk.Text(
            text_frame,
            wrap="word",
            bg=c["card"],
            fg=c["text"],
            relief="flat",
            bd=0,
            highlightthickness=0,
            font=(FONT, 9),
            cursor="arrow",
            selectbackground=c["row_select"],
            selectforeground=c["text"],
            insertwidth=0,
            undo=False,
            state="disabled",
        )
        self.history_detail.grid(row=0, column=0, sticky="nsew")
        detail_scroll = make_scrollbar(text_frame, self.history_detail.yview)
        detail_scroll.grid(row=0, column=1, sticky="ns")
        self.history_detail.configure(yscrollcommand=detail_scroll.set)
        self.history_detail.tag_configure("src", font=(FONT, 9, "bold"), foreground=c["text"])
        self.history_detail.tag_configure("dest", foreground=c["accent_text"])
        self.history_detail.tag_configure("note", foreground=c["muted"], font=(FONT, 8))
        self.history_detail.tag_configure("move", foreground=c["success_text"])
        self.history_detail.tag_configure("dup", foreground=c["warn_text"])
        self.history_detail.tag_configure("empty", foreground=c["muted"], font=(FONT, 9))
        return page

    def _refresh_history(self) -> None:
        tree = getattr(self, "history_tree", None)
        if tree is None:
            return
        c = self.c
        runs = core.history()
        self._history_runs = runs
        self._history_by_iid = {}
        tree.delete(*tree.get_children())
        if not runs:
            self.history_count_label.config(text="Nothing applied yet")
            self.history_tree.tag_configure("latest", foreground=c["accent_text"])
            self.history_empty.place(relx=0.5, rely=0.52, anchor="center")
            self.history_empty.lift()
            self._show_history_detail(None)
            return
        self.history_empty.place_forget()
        self.history_count_label.config(
            text=f"{plural(len(runs), 'saved run')}  \u00b7  newest first  \u00b7  {plural(sum(r['count'] for r in runs), 'move')} recorded"
        )
        for index, run in enumerate(runs):
            iid = f"h{index}"
            self._history_by_iid[iid] = run
            folder = Path(run["folder"]) if run["folder"] else Path("")
            name = folder.name or run["folder"] or "Unknown folder"
            state = "Latest" if index == 0 else "Earlier"
            tree.insert(
                "",
                "end",
                iid=iid,
                values=(
                    history_when(run["ts"]),
                    name,
                    f"{run['count']:,}",
                    core.human_size(run["bytes"]),
                    state,
                ),
                tags=("latest",) if index == 0 else ("earlier",),
            )
        first = "h0"
        tree.selection_set(first)
        tree.focus(first)
        tree.see(first)
        self._show_history_detail(self._history_by_iid[first])

    def _on_history_select(self, _event=None) -> None:
        tree = getattr(self, "history_tree", None)
        if tree is None:
            return
        selection = tree.selection()
        if not selection:
            return
        run = getattr(self, "_history_by_iid", {}).get(selection[0])
        if run is not None:
            self._show_history_detail(run)

    def _show_history_detail(self, run: dict | None) -> None:
        text = getattr(self, "history_detail", None)
        if text is None:
            return
        c = self.c
        if run is None:
            self.history_detail_title.config(text="No run selected")
            self.history_detail_sub.config(text="")
            text.configure(state="normal")
            text.delete("1.0", "end")
            text.insert("end", "Apply a plan from the Organize page and its moves will be listed here.\n", ("empty",))
            text.configure(state="disabled")
            return
        folder = Path(run["folder"]) if run["folder"] else Path("")
        title = folder.name or run["folder"] or "Unknown folder"
        self.history_detail_title.config(text=title)
        self.history_detail_sub.config(
            text=f"{history_when(run['ts'])}  \u00b7  {plural(run['count'], 'move')}  \u00b7  {core.human_size(run['bytes'])}\n{run['folder']}"
        )
        text.configure(state="normal")
        text.delete("1.0", "end")
        if not run["moves"]:
            text.insert("end", "No individual moves were recorded for this run.\n", ("empty",))
        for index, move in enumerate(run["moves"], start=1):
            duplicate = move["action"] == "duplicate"
            text.insert("end", f"{index:>2}. {move['src']}\n", ("src",))
            text.insert("end", f"     \u2192  {move['dst']}\n", ("dest",))
            label = "set aside" if duplicate else "organized"
            text.insert(
                "end",
                f"     {core.human_size(move['size'])}  \u00b7  {label}\n",
                ("dup" if duplicate else "move",),
            )
            text.insert("end", "\n", ("note",))
        text.configure(state="disabled")
        text.yview_moveto(0.0)
