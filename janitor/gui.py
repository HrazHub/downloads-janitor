"""Tkinter desktop UI for Downloads Janitor."""

from __future__ import annotations

import ctypes
import os
import queue
import sys
import threading
import time
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import APP_NAME, __version__, changelog, core, prefs, updater

# --------------------------------------------------------------------------
# Look & feel
# --------------------------------------------------------------------------

BG = "#F3F5F9"
CARD = "#FFFFFF"
SOFT = "#F9FAFB"
BORDER = "#E5E7EB"
TEXT = "#111827"
MUTED = "#6B7280"
ACCENT = "#2563EB"
ACCENT_HOVER = "#1D4ED8"
SUCCESS = "#059669"
SUCCESS_HOVER = "#047857"
DISABLED_BG = "#E5E7EB"
DISABLED_FG = "#9CA3AF"
ROW_SELECT = "#EAF1FE"
WARN = "#B45309"
EXCLUDED_FG = "#9CA3AF"
FONT = "Segoe UI"

CHECK_ON = "\u2611"   # ☑
CHECK_OFF = "\u2610"  # ☐

KIND_COLORS = {
    # kind: (background, foreground, active background, active foreground)
    "primary": (ACCENT, "#FFFFFF", ACCENT_HOVER, "#FFFFFF"),
    "success": (SUCCESS, "#FFFFFF", SUCCESS_HOVER, "#FFFFFF"),
    "secondary": ("#FFFFFF", TEXT, "#F3F4F6", TEXT),
    "ghost": (CARD, ACCENT, "#EEF4FF", ACCENT_HOVER),
    "banner_ghost": ("#EEF4FF", "#1E40AF", "#DBEAFE", "#1E40AF"),
}

COLUMNS = ("include", "action", "name", "category", "destination", "size")
HEADINGS = {
    "include": "Include",
    "action": "Action",
    "name": "File",
    "category": "Category",
    "destination": "Destination",
    "size": "Size",
}
WIDTHS = {"include": 64, "action": 90, "name": 250, "category": 104, "destination": 250, "size": 88}
STRETCH = {"include": False, "action": False, "name": True, "category": False, "destination": True, "size": False}
ANCHORS = {"include": "center", "action": "w", "name": "w", "category": "w", "destination": "w", "size": "e"}

DEFAULT_EMPTY_TEXT = "Choose a folder and click Scan to preview what would move."
RENDER_CHUNK = 200  # rows inserted per UI tick; keeps big folders responsive
SORTABLE_COLUMNS = ("action", "name", "category", "destination", "size")
SORT_ARROWS = {False: " \u25b2", True: " \u25bc"}  # ▲ ascending, ▼ descending

_SORT_KEYS = {
    "action": lambda row: row["action"],
    "name": lambda row: row["name"].lower(),
    "category": lambda row: (row["category"].lower(), row["name"].lower()),
    "destination": lambda row: row["dest"].lower(),
    "size": lambda row: row["size"],
}


# --------------------------------------------------------------------------
# Pure view helpers (unit-testable without Tk)
# --------------------------------------------------------------------------


def view_rows(
    rows: list[dict],
    filter_text: str = "",
    sort_column: str | None = None,
    sort_reverse: bool = False,
) -> list[dict]:
    """Return the rows to display: filtered, then sorted.

    `filter_text` is split on whitespace; every token must appear somewhere in
    the row's searchable text (file name, category, destination, action),
    case-insensitively. Sorting is stable, so ties keep the plan's order
    (category, then file name).
    """
    tokens = [token for token in (filter_text or "").lower().split() if token]
    selected = [row for row in rows if all(token in row["haystack"] for token in tokens)] if tokens else list(rows)
    key = _SORT_KEYS.get(sort_column or "")
    if key is not None:
        selected.sort(key=key, reverse=sort_reverse)
    return selected


def row_values(row: dict) -> tuple[str, ...]:
    """The six cell strings for one row, ready for Treeview.insert/set."""
    return (
        CHECK_ON if row["include"] else CHECK_OFF,
        row["action"],
        row["name"],
        row["category"],
        row["dest"],
        row["size_text"],
    )


def row_tags(row: dict) -> tuple[str, ...]:
    if not row["include"]:
        return ("excluded",)
    return ("duplicate",) if row["action"] == "Duplicate" else ("organize",)


# --------------------------------------------------------------------------
# Small widget helpers
# --------------------------------------------------------------------------


def resource_path(relative: str) -> Path:
    """Find a bundled asset both in development and inside a PyInstaller exe."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / relative
    return Path(__file__).resolve().parent.parent / relative


def default_folder() -> Path:
    downloads = Path.home() / "Downloads"
    return downloads if downloads.is_dir() else Path.home()


def _ago(timestamp: float) -> str:
    delta = max(0.0, time.time() - timestamp)
    if delta < 60:
        return "just now"
    if delta < 3600:
        return f"{int(delta // 60)} min ago"
    if delta < 86400:
        return f"{int(delta // 3600)} h ago"
    return time.strftime("%d %b", time.localtime(timestamp))


def _plural(count: int, word: str, plural: str | None = None) -> str:
    return f"{count} {word if count == 1 else (plural or word + 's')}"


def make_button(parent: tk.Misc, text: str, command, kind: str = "secondary", small: bool = False, **kw) -> tk.Button:
    bg, fg, abg, afg = KIND_COLORS[kind]
    if "font" not in kw:
        weight = "bold" if kind in ("primary", "success") else "normal"
        kw["font"] = (FONT, 9 if small else 10, weight)
    btn = tk.Button(
        parent,
        text=text,
        command=command,
        bg=bg,
        fg=fg,
        activebackground=abg,
        activeforeground=afg,
        disabledforeground=DISABLED_FG,
        relief="flat",
        bd=0,
        padx=8 if small else 14,
        pady=3 if small else 7,
        cursor="hand2",
        highlightthickness=1 if kind == "secondary" else 0,
        highlightbackground=BORDER,
        takefocus=1,
        **kw,
    )
    btn._kind = kind  # type: ignore[attr-defined]
    return btn


def set_button_enabled(btn: tk.Button, enabled: bool, text: str | None = None) -> None:
    if text is not None:
        btn.config(text=text)
    kind = getattr(btn, "_kind", "secondary")
    if enabled:
        bg, fg, _, _ = KIND_COLORS[kind]
        btn.config(state="normal", bg=bg, fg=fg, cursor="hand2")
    else:
        btn.config(state="disabled", bg=DISABLED_BG, fg=DISABLED_FG, cursor="arrow")


# --------------------------------------------------------------------------
# Application
# --------------------------------------------------------------------------


class JanitorApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.busy = False
        self.rows: list[dict] = []
        self._row_by_iid: dict[str, dict] = {}
        self._displayed: set[str] = set()
        self._view: list[dict] = []
        self.folder: Path | None = None
        self.scan_result: core.ScanResult | None = None
        self._undo_count = 0
        self._events: "queue.Queue[tuple]" = queue.Queue()
        self.update_info: updater.UpdateInfo | None = None
        self.updating = False
        self._link_text: str | None = None

        # View state (filter / sort / chunked rendering)
        self.rendering = False
        self._render_job: str | None = None
        self._render_generation = 0
        self.filter_text = ""
        self._filter_job: str | None = None
        self._suspend_filter = False
        self.sort_column: str | None = None
        self.sort_reverse = False
        self._scan_empty_text = DEFAULT_EMPTY_TEXT
        self._scan_serial = 0

        # Changelog window (one at a time) and link tags inside it
        self._changelog_win: tk.Toplevel | None = None
        self._changelog_text: tk.Text | None = None
        self._link_serial = 0

        self._setup_window()
        self._build_ui()
        self._refresh_undo()
        self._sync_buttons()
        self.root.after(50, self._drain_events)
        self.root.after(250, self._maybe_show_whats_new)
        self.root.after(1200, lambda: self.check_updates(silent=True))

    # ---- window ---------------------------------------------------------

    def _setup_window(self) -> None:
        root = self.root
        root.title("Downloads Janitor")
        root.configure(bg=BG)
        width, height = 1060, 700
        screen_w, screen_h = root.winfo_screenwidth(), root.winfo_screenheight()
        x = max(0, (screen_w - width) // 2)
        y = max(0, (screen_h - height) // 2 - 24)
        root.geometry(f"{width}x{height}+{x}+{y}")
        root.minsize(880, 560)
        try:
            icon = resource_path("assets/janitor.ico")
            if icon.exists():
                root.iconbitmap(default=str(icon))
        except tk.TclError:
            pass
        root.protocol("WM_DELETE_WINDOW", self._on_close)
        root.report_callback_exception = self._report_callback_exception  # type: ignore[method-assign]

        style = ttk.Style(root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(
            "Janitor.Treeview",
            background=CARD,
            fieldbackground=CARD,
            foreground=TEXT,
            rowheight=32,
            borderwidth=0,
            font=(FONT, 10),
        )
        style.configure(
            "Janitor.Treeview.Heading",
            background=SOFT,
            foreground=MUTED,
            font=(FONT, 9, "bold"),
            relief="flat",
            borderwidth=0,
            padding=(8, 8),
        )
        style.map(
            "Janitor.Treeview",
            background=[("selected", ROW_SELECT)],
            foreground=[("selected", TEXT)],
        )
        style.map("Janitor.Treeview.Heading", background=[("active", "#F3F4F6")])
        style.layout("Janitor.Treeview", [("Janitor.Treeview.treearea", {"sticky": "nswe"})])

    # ---- layout ---------------------------------------------------------

    def _build_ui(self) -> None:
        root = self.root

        # Header -----------------------------------------------------------
        header = tk.Frame(root, bg=BG)
        header.pack(fill="x", padx=22, pady=(18, 10))
        titles = tk.Frame(header, bg=BG)
        titles.pack(side="left", fill="x", expand=True)
        tk.Label(titles, text="Downloads Janitor", font=(FONT, 19, "bold"), bg=BG, fg=TEXT).pack(anchor="w")
        tk.Label(
            titles,
            text="Sort a folder by type or month, set aside exact duplicates, and undo the whole run in one click.",
            font=(FONT, 10),
            bg=BG,
            fg=MUTED,
        ).pack(anchor="w", pady=(2, 0))
        side = tk.Frame(header, bg=BG)
        side.pack(side="right", anchor="n", pady=(4, 0))
        tk.Label(side, text="100% offline", font=(FONT, 9, "bold"), bg="#E7F6EE", fg="#047857", padx=10, pady=4).pack(
            anchor="e"
        )
        links = tk.Frame(side, bg=BG)
        links.pack(anchor="e", pady=(7, 0))
        self.update_link = tk.Label(links, text="", font=(FONT, 9), bg=BG, fg=MUTED, cursor="hand2")
        self.update_link.pack(side="right")
        self.update_link.bind("<Button-1>", lambda _e: self.on_update_link())
        self.update_link.bind("<Enter>", lambda _e: self.update_link.config(fg=ACCENT_HOVER))
        self.update_link.bind("<Leave>", lambda _e: self._style_update_link())
        self._style_update_link()
        self.changelog_link = tk.Label(links, text="Changelog", font=(FONT, 9), bg=BG, fg=MUTED, cursor="hand2")
        self.changelog_link.pack(side="right", padx=(0, 12))
        self.changelog_link.bind("<Button-1>", lambda _e: self.show_changelog())
        self.changelog_link.bind("<Enter>", lambda _e: self.changelog_link.config(fg=ACCENT_HOVER))
        self.changelog_link.bind("<Leave>", lambda _e: self.changelog_link.config(fg=MUTED))

        # Controls card ----------------------------------------------------
        self.controls_card = controls = tk.Frame(root, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        controls.pack(fill="x", padx=22, pady=(0, 12))
        inner = tk.Frame(controls, bg=CARD)
        inner.pack(fill="x", padx=16, pady=14)
        inner.columnconfigure(1, weight=1)

        tk.Label(inner, text="Folder", font=(FONT, 10, "bold"), bg=CARD, fg=TEXT).grid(row=0, column=0, sticky="w", padx=(0, 10))
        self.path_var = tk.StringVar(value=str(default_folder()))
        self.entry = tk.Entry(
            inner,
            textvariable=self.path_var,
            font=(FONT, 10),
            bg=SOFT,
            fg=TEXT,
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER,
            highlightcolor=ACCENT,
            insertbackground=TEXT,
        )
        self.entry.grid(row=0, column=1, sticky="ew", ipady=7, ipadx=6)
        self.entry.bind("<Return>", lambda _e: self.start_scan())

        self.browse_btn = make_button(inner, "Browse\u2026", self.browse, "secondary")
        self.browse_btn.grid(row=0, column=2, padx=(10, 0))
        self.scan_btn = make_button(inner, "Scan folder", self.start_scan, "primary")
        self.scan_btn.grid(row=0, column=3, padx=(8, 0))

        bottom = tk.Frame(inner, bg=CARD)
        bottom.grid(row=1, column=0, columnspan=4, sticky="ew", pady=(8, 0))
        self.month_var = tk.BooleanVar(value=False)
        self.month_check = tk.Checkbutton(
            bottom,
            text="Group by month",
            variable=self.month_var,
            command=self._on_group_toggle,
            font=(FONT, 9),
            bg=CARD,
            fg=MUTED,
            activebackground=CARD,
            activeforeground=TEXT,
            selectcolor=CARD,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
            takefocus=1,
        )
        self.month_check.pack(side="right")
        self.summary_var = tk.StringVar(
            value="Pick a folder and hit Scan. Nothing moves until you click Apply."
        )
        tk.Label(
            bottom,
            textvariable=self.summary_var,
            font=(FONT, 9),
            bg=CARD,
            fg=MUTED,
            anchor="w",
            justify="left",
        ).pack(side="left", fill="x", expand=True)

        # Update banner (stays hidden until a newer release is found) --------
        self.update_bar = tk.Frame(root, bg="#EEF4FF", highlightbackground="#BFDBFE", highlightthickness=1)
        bar_inner = tk.Frame(self.update_bar, bg="#EEF4FF")
        bar_inner.pack(fill="x", padx=14, pady=8)
        self.update_text = tk.Label(bar_inner, text="", font=(FONT, 10, "bold"), bg="#EEF4FF", fg="#1E40AF", anchor="w")
        self.update_text.pack(side="left", fill="x", expand=True)
        self.update_later_btn = make_button(bar_inner, "Later", self.dismiss_update, "banner_ghost", small=True)
        self.update_later_btn.pack(side="right")
        self.update_notes_btn = make_button(bar_inner, "What's new", self.show_update_notes, "banner_ghost", small=True)
        self.update_notes_btn.pack(side="right", padx=(0, 4))
        self.update_install_btn = make_button(bar_inner, "Install update", self.start_update, "primary", small=True)
        self.update_install_btn.pack(side="right", padx=(0, 8))

        # Tree card ---------------------------------------------------------
        card = tk.Frame(root, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        card.pack(fill="both", expand=True, padx=22, pady=(0, 12))
        card.rowconfigure(1, weight=1)
        card.columnconfigure(0, weight=1)

        toolbar = tk.Frame(card, bg=CARD)
        toolbar.grid(row=0, column=0, columnspan=2, sticky="ew", padx=16, pady=(12, 8))
        tk.Label(toolbar, text="Planned changes", font=(FONT, 10, "bold"), bg=CARD, fg=TEXT).pack(side="left")
        self.sel_label = tk.Label(toolbar, text="", font=(FONT, 9), bg=CARD, fg=MUTED)
        self.sel_label.pack(side="left", padx=(10, 0))
        self.none_btn = make_button(toolbar, "Select none", self.select_none, "ghost", small=True)
        self.none_btn.pack(side="right")
        self.all_btn = make_button(toolbar, "Select all", self.select_all, "ghost", small=True)
        self.all_btn.pack(side="right", padx=(0, 4))

        self.filter_box = tk.Frame(toolbar, bg=SOFT, highlightbackground=BORDER, highlightthickness=1)
        self.filter_box.pack(side="right", padx=(0, 12))
        tk.Label(self.filter_box, text="Filter", font=(FONT, 9, "bold"), bg=SOFT, fg=MUTED, padx=6).pack(side="left")
        self.filter_var = tk.StringVar()
        self.filter_entry = tk.Entry(
            self.filter_box,
            textvariable=self.filter_var,
            font=(FONT, 9),
            bg=SOFT,
            fg=TEXT,
            relief="flat",
            width=18,
            highlightthickness=0,
            insertbackground=TEXT,
        )
        self.filter_entry.pack(side="left", ipady=4)
        self.filter_clear = tk.Label(
            self.filter_box, text="\u2715", font=(FONT, 9, "bold"), bg=SOFT, fg=MUTED, cursor="hand2", padx=6
        )
        self.filter_clear.bind("<Button-1>", lambda _e: self.clear_filter())
        self.filter_clear.bind("<Enter>", lambda _e: self.filter_clear.config(fg=TEXT))
        self.filter_clear.bind("<Leave>", lambda _e: self.filter_clear.config(fg=MUTED))
        self.filter_var.trace_add("write", lambda *_: self._on_filter_changed())
        self.filter_entry.bind("<Return>", lambda _e: self._apply_filter_now())
        self.filter_entry.bind("<Escape>", lambda _e: self.clear_filter())

        body = tk.Frame(card, bg=CARD)
        body.grid(row=1, column=0, columnspan=2, sticky="nsew")
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=1)

        self.tree = ttk.Treeview(body, columns=COLUMNS, show="headings", style="Janitor.Treeview", selectmode="extended")
        for column in COLUMNS:
            if column in SORTABLE_COLUMNS:
                self.tree.heading(
                    column,
                    text=HEADINGS[column],
                    anchor=ANCHORS[column],
                    command=lambda c=column: self._on_heading_click(c),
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
        self.tree.tag_configure("organize", foreground=TEXT)
        self.tree.tag_configure("duplicate", foreground=WARN)
        self.tree.tag_configure("excluded", foreground=EXCLUDED_FG)
        self.tree.grid(row=0, column=0, sticky="nsew")

        scroll = ttk.Scrollbar(body, orient="vertical", command=self.tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scroll.set)

        self.tree.bind("<Button-1>", self._on_click)
        self.tree.bind("<Double-1>", self._on_double_click)
        self.tree.bind("<space>", self._on_space)
        self.tree.bind("<Control-a>", self._on_ctrl_a)

        self.empty_label = tk.Label(body, text="", font=(FONT, 10), bg=CARD, fg=MUTED, justify="center")
        self._show_empty(DEFAULT_EMPTY_TEXT)

        # Footer -------------------------------------------------------------
        footer = tk.Frame(root, bg=BG)
        footer.pack(fill="x", padx=22, pady=(0, 16))
        self.undo_label = tk.Label(footer, text="", font=(FONT, 9), bg=BG, fg=MUTED, anchor="w")
        self.undo_label.pack(side="left", fill="x", expand=True)

        self.apply_btn = make_button(footer, "Apply moves", self.start_apply, "success")
        self.apply_btn.pack(side="right")
        self.open_btn = make_button(footer, "Open folder", self.open_folder, "secondary")
        self.open_btn.pack(side="right", padx=(0, 8))
        self.undo_btn = make_button(footer, "Undo last run", self.start_undo, "secondary")
        self.undo_btn.pack(side="right", padx=(0, 8))

        root.bind("<F5>", lambda _e: self.start_scan())
        root.bind("<F1>", self._on_f1)
        root.bind("<Control-f>", lambda _e: self.focus_filter())
        root.bind("<Control-F>", lambda _e: self.focus_filter())

    # ---- small UI helpers ------------------------------------------------

    def _show_empty(self, text: str) -> None:
        self.empty_label.config(text=text)
        self.empty_label.place(relx=0.5, rely=0.52, anchor="center")
        self.empty_label.lift()

    def _hide_empty(self) -> None:
        self.empty_label.place_forget()

    def _post(self, callback, *args) -> None:
        """Hand a background result back to the UI thread (safe to call from workers)."""
        self._events.put((callback, args))

    def _drain_events(self) -> None:
        try:
            while True:
                callback, args = self._events.get_nowait()
                callback(*args)
        except queue.Empty:
            pass
        try:
            self.root.after(50, self._drain_events)
        except tk.TclError:
            pass  # window is closing

    def _report_callback_exception(self, exc_type, exc_value, exc_tb) -> None:
        try:
            messagebox.showerror("Unexpected error", f"{exc_type.__name__}: {exc_value}", parent=self.root)
        except Exception:
            pass

    def _on_close(self) -> None:
        if self.updating:
            messagebox.showinfo("Update in progress", "The update is still being downloaded. Hold on a moment.", parent=self.root)
            return
        if self.busy:
            messagebox.showinfo("Still working", "Hold on \u2014 a scan or move is still running.", parent=self.root)
            return
        self.root.destroy()

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        self._sync_buttons()

    def _sync_buttons(self) -> None:
        idle = not self.busy and not self.rendering
        selected = sum(1 for row in self.rows if row["include"])
        set_button_enabled(self.scan_btn, not self.busy)
        set_button_enabled(self.browse_btn, not self.busy)
        set_button_enabled(self.open_btn, not self.busy)
        set_button_enabled(self.all_btn, idle and bool(self.rows))
        set_button_enabled(self.none_btn, idle and bool(self.rows))
        if selected:
            set_button_enabled(self.apply_btn, idle, f"Apply {_plural(selected, 'move')}")
        else:
            set_button_enabled(self.apply_btn, False, "Apply moves")
        undo_text = f"Undo last run ({self._undo_count})" if self._undo_count else "Undo last run"
        set_button_enabled(self.undo_btn, idle and self._undo_count > 0, undo_text)
        self.month_check.config(state="normal" if idle else "disabled")
        self.filter_entry.config(state="normal" if not self.busy else "disabled")
        self._update_sel_label(selected)

    def _update_sel_label(self, selected: int) -> None:
        if not self.rows:
            text = ""
        elif self.filter_text:
            text = f"Showing {len(self._view):,} of {len(self.rows):,}  \u00b7  {selected:,} selected"
        else:
            text = f"{selected:,} of {len(self.rows):,} selected"
        self.sel_label.config(text=text)

    def _refresh_undo(self) -> None:
        info = core.undo_info()
        if info and info["count"] > 0:
            self._undo_count = info["count"]
            folder = Path(info["folder"])
            name = folder.name or str(folder)
            self.undo_label.config(
                text=f"Undo available: {_plural(info['count'], 'move')} in \u201c{name}\u201d \u00b7 {_ago(info['ts'])}"
            )
        else:
            self._undo_count = 0
            self.undo_label.config(text="No undo history yet \u2014 applied runs show up here.")
        self._sync_buttons()

    # ---- filter / sort -----------------------------------------------------

    def focus_filter(self) -> str:
        if not self.busy:
            self.filter_entry.focus_set()
            self.filter_entry.select_range(0, "end")
            self.filter_entry.icursor("end")
        return "break"

    def clear_filter(self) -> str:
        if self._filter_job is not None:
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
        if self._filter_job is not None:
            try:
                self.root.after_cancel(self._filter_job)
            except Exception:
                pass
        # Debounce so typing in a large plan doesn't re-filter on every key press.
        self._filter_job = self.root.after(140, self._apply_filter_now)

    def _apply_filter_now(self) -> None:
        if self._filter_job is not None:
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
                # Third click on the same column: back to the plan's natural order.
                self.sort_column = None
                self.sort_reverse = False
            else:
                self.sort_reverse = True
        else:
            self.sort_column = column
            self.sort_reverse = column == "size"  # biggest files first on the first click
        self._update_headings()
        self._render_view(reset_scroll=True)

    def _reset_view_state(self) -> None:
        if self._filter_job is not None:
            try:
                self.root.after_cancel(self._filter_job)
            except Exception:
                pass
            self._filter_job = None
        self._suspend_filter = True
        self.filter_var.set("")
        self._suspend_filter = False
        self.filter_text = ""
        self.filter_clear.pack_forget()
        self.sort_column = None
        self.sort_reverse = False
        self._update_headings()

    # ---- tree rows -------------------------------------------------------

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
                    "action": action,
                    "name": name,
                    "category": item.category,
                    "dest": destination,
                    "size": item.size,
                    "size_text": core.human_size(item.size),
                    "haystack": f"{name} {item.category} {destination} {action}".lower(),
                }
            )
        return rows

    def _cancel_render(self) -> None:
        self._render_generation += 1
        if self._render_job is not None:
            try:
                self.root.after_cancel(self._render_job)
            except Exception:
                pass
            self._render_job = None
        self.rendering = False

    def _update_empty_message(self) -> None:
        if not self.rows:
            self._show_empty(self._scan_empty_text)
        elif not self._view and self.filter_text:
            self._show_empty(
                f"No files match \u201c{self.filter_var.get().strip()}\u201d.\nPress Esc in the filter box to clear it."
            )
        else:
            self._hide_empty()

    def _render_view(self, reset_scroll: bool = False) -> None:
        """Rebuild the visible rows (filter + sort), inserting them in small UI-friendly chunks."""
        self._cancel_render()
        generation = self._render_generation
        self.tree.delete(*self.tree.get_children())
        self._displayed = set()
        self._view = view_rows(self.rows, self.filter_text, self.sort_column, self.sort_reverse)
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
            self._sync_buttons()

    # ---- actions ---------------------------------------------------------

    def browse(self) -> None:
        if self.busy:
            return
        current = Path(self.path_var.get().strip().strip('"') or str(default_folder()))
        initial = current if current.is_dir() else Path.home()
        chosen = filedialog.askdirectory(parent=self.root, initialdir=str(initial), title="Choose a folder to tidy", mustexist=True)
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

    def _on_group_toggle(self) -> None:
        if self.busy or self.rendering:
            return
        # Re-plan the current folder with the new grouping so the preview stays truthful.
        if self.folder is not None and self.folder.is_dir():
            self._begin_scan(self.folder)

    # ---- scanning ----------------------------------------------------------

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
        group_by = "month" if self.month_var.get() else "type"
        self.path_var.set(str(folder))
        self._set_busy(True)
        self.summary_var.set("Scanning\u2026")
        self._show_empty("Scanning\u2026")
        threading.Thread(target=self._scan_worker, args=(folder, group_by, serial), daemon=True).start()

    def _scan_worker(self, folder: Path, group_by: str, serial: int) -> None:
        last_post = [0.0]

        def progress(stage: str, done: int, total: int) -> None:
            now = time.monotonic()
            # Throttle UI updates so hashing thousands of candidates can't flood the queue.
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
            line = f"Scanning\u2026 checking for duplicate content ({done:,}/{total:,})"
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
        self._render_view(reset_scroll=True)
        self._set_busy(False)
        self._refresh_undo()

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
        messagebox.showerror("Scan failed", message, parent=self.root)

    @staticmethod
    def _empty_text_for(result: core.ScanResult) -> str:
        if result.scanned == 0:
            return "This folder is empty \u2014 nothing to tidy."
        if result.untouched:
            return f"Nothing to tidy here \u2014 the {_plural(result.untouched, 'unmatched file')} will stay where they are."
        return "Nothing to tidy here \u2014 this folder is already clean."

    @staticmethod
    def _describe_scan(result: core.ScanResult) -> str:
        parts = [f"{_plural(result.scanned, 'file')} scanned"]
        if result.organize_count:
            if result.group_by == "month":
                parts.append(f"{result.organize_count} to file by month")
            else:
                parts.append(f"{result.organize_count} to organize")
        if result.duplicate_count:
            parts.append(f"{_plural(result.duplicate_count, 'duplicate')} to set aside")
        if result.untouched:
            parts.append(f"{result.untouched} left untouched")
        if result.items:
            parts.append(f"{core.human_size(result.total_bytes)} to move")
        return "  \u00b7  ".join(parts)

    # ---- applying ----------------------------------------------------------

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
            folder_kind = "month folders" if self.scan_result and self.scan_result.group_by == "month" else "type folders"
            details.append(f"{_plural(organized, 'file')} filed into {folder_kind}")
        if duplicates:
            details.append(f"{_plural(duplicates, 'duplicate')} moved into _Duplicates")
        message = (
            f"Move {_plural(len(chosen), 'file')} ({core.human_size(total)}) inside:\n{folder}\n\n"
            + "\n".join(f"\u2022 {line}" for line in details)
            + "\n\nNo files are deleted or overwritten, and you can undo this in one click."
        )
        if not messagebox.askokcancel("Apply changes?", message, icon="question", parent=self.root):
            return

        self._set_busy(True)
        self.summary_var.set(f"Moving\u2026 0 of {len(chosen):,}")
        # Non-daemon thread: even if the window is closed, an in-flight move must finish and be journaled.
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
        lines = [f"Moved {_plural(result.moved, 'file')} ({core.human_size(result.bytes_moved)})."]
        if result.moved_duplicates:
            lines.append(f"{_plural(result.moved_duplicates, 'duplicate')} set aside in _Duplicates.")
        if result.errors:
            lines.append("")
            lines.append(f"{_plural(len(result.errors), 'file')} could not be moved:")
            lines.extend(f"\u2022 {error}" for error in result.errors[:6])
            if len(result.errors) > 6:
                lines.append(f"\u2026and {len(result.errors) - 6} more.")
            messagebox.showwarning("Partly done", "\n".join(lines), parent=self.root)
        else:
            lines.append("")
            lines.append("Nothing was deleted. Use \u201cUndo last run\u201d to put everything back.")
            messagebox.showinfo("All done", "\n".join(lines), parent=self.root)
        # Refresh the preview so what's left on screen matches the folder.
        if self.folder is not None and self.folder.is_dir():
            self._begin_scan(self.folder)

    # ---- undo ---------------------------------------------------------------

    def start_undo(self) -> None:
        if self.busy or self.rendering:
            return
        info = core.undo_info()
        if not info:
            return
        message = (
            f"Restore {_plural(info['count'], 'file')} ({core.human_size(info['bytes'])}) to:\n{info['folder']}\n\n"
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
        folder_name = Path(result.folder).name if result.folder else "the folder"
        if result.restored and not result.failed:
            messagebox.showinfo("Undone", f"Restored {_plural(result.restored, 'file')} to \u201c{folder_name}\u201d.", parent=self.root)
        elif result.failed:
            lines = [f"Restored {_plural(result.restored, 'file')}; {_plural(result.failed, 'file')} could not be restored:"]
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
        messagebox.showerror(title, message, parent=self.root)

    # ---- changelog ---------------------------------------------------------

    def _on_f1(self, _event=None) -> str:
        self.show_changelog()
        return "break"

    def _maybe_show_whats_new(self) -> None:
        """Open the changelog on the first launch after the app was updated."""
        try:
            previous = prefs.take_upgrade(__version__)
        except Exception:  # noqa: BLE001 - never block startup over UI state
            previous = None
        if previous:
            self.show_changelog(upgraded_from=previous)

    def show_changelog(self, upgraded_from: str | None = None) -> tk.Toplevel | None:
        """Open (or focus) the scrollable in-app changelog window."""
        win = self._changelog_win
        if win is not None:
            try:
                if win.winfo_exists():
                    win.deiconify()
                    win.lift()
                    win.focus_force()
                    return win
            except tk.TclError:
                pass
            self._changelog_win = None

        if upgraded_from:
            heading = "What's new"
            subtitle = f"Updated from v{upgraded_from} to v{__version__} \u2014 everything that changed, newest first."
            win_title = "What's new \u2014 Downloads Janitor"
        else:
            heading = "Changelog"
            subtitle = f"Downloads Janitor v{__version__} \u2014 release history, newest first."
            win_title = "Changelog \u2014 Downloads Janitor"

        top = tk.Toplevel(self.root)
        top.withdraw()
        top.title(win_title)
        top.configure(bg=BG)
        top.minsize(560, 420)
        try:
            top.transient(self.root)
        except tk.TclError:
            pass

        header = tk.Frame(top, bg=BG)
        header.pack(fill="x", padx=22, pady=(18, 10))
        tk.Label(header, text=heading, font=(FONT, 17, "bold"), bg=BG, fg=TEXT).pack(anchor="w")
        tk.Label(header, text=subtitle, font=(FONT, 10), bg=BG, fg=MUTED).pack(anchor="w", pady=(2, 0))

        card = tk.Frame(top, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        card.pack(fill="both", expand=True, padx=22, pady=(0, 12))
        card.rowconfigure(0, weight=1)
        card.columnconfigure(0, weight=1)

        text = tk.Text(
            card,
            wrap="word",
            bg=CARD,
            fg=TEXT,
            relief="flat",
            bd=0,
            highlightthickness=0,
            padx=20,
            pady=14,
            font=(FONT, 10),
            cursor="arrow",
            selectbackground=ROW_SELECT,
            selectforeground=TEXT,
            insertwidth=0,
            undo=False,
        )
        scroll = ttk.Scrollbar(card, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        text.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns", padx=(0, 4), pady=4)
        self._fill_changelog(text)

        footer = tk.Frame(top, bg=BG)
        footer.pack(fill="x", padx=22, pady=(0, 16))
        tk.Label(footer, text=f"You're running v{__version__}", font=(FONT, 9), bg=BG, fg=MUTED).pack(side="left")
        close_btn = make_button(footer, "Close", top.destroy, "secondary")
        close_btn.pack(side="right")

        top.protocol("WM_DELETE_WINDOW", top.destroy)
        top.bind("<Escape>", lambda _e: top.destroy())
        top.bind("<Destroy>", self._on_changelog_destroy)

        # Center the window over the main window.
        self.root.update_idletasks()
        rx, ry = self.root.winfo_rootx(), self.root.winfo_rooty()
        rw, rh = self.root.winfo_width(), self.root.winfo_height()
        width = max(620, min(820, rw - 160))
        height = max(460, min(700, rh - 40))
        x = rx + max(0, (rw - width) // 2)
        y = ry + max(0, (rh - height) // 2)
        top.geometry(f"{width}x{height}+{x}+{y}")
        top.deiconify()
        top.lift()
        close_btn.focus_set()
        self._changelog_win = top
        self._changelog_text = text
        return top

    def _on_changelog_destroy(self, event) -> None:
        if event.widget is self._changelog_win:
            self._changelog_win = None
            self._changelog_text = None

    @staticmethod
    def _configure_changelog_tags(text: tk.Text) -> None:
        text.tag_configure("body", font=(FONT, 10), foreground=TEXT, spacing1=1, spacing3=3)
        text.tag_configure("intro", font=(FONT, 10), foreground=MUTED, spacing1=1, spacing3=8)
        text.tag_configure("version", font=(FONT, 14, "bold"), foreground=TEXT, spacing1=16, spacing3=5)
        text.tag_configure("version_current", font=(FONT, 14, "bold"), foreground=ACCENT, spacing1=16, spacing3=5)
        text.tag_configure("section", font=(FONT, 10, "bold"), foreground="#1E40AF", spacing1=10, spacing3=2)
        text.tag_configure("bullet", font=(FONT, 10), foreground=TEXT, lmargin1=8, lmargin2=26, spacing1=2, spacing3=2)
        text.tag_configure("bullet_marker", foreground=MUTED)
        text.tag_configure("bold", font=(FONT, 10, "bold"))
        text.tag_configure("bold_code", font=("Consolas", 9, "bold"), background="#EEF2F7", foreground="#0F172A")
        text.tag_configure("italic", font=(FONT, 10, "italic"))
        text.tag_configure("code", font=("Consolas", 9), background="#EEF2F7", foreground="#0F172A")
        text.tag_configure("link", foreground=ACCENT, underline=True)

    def _insert_changelog_spans(self, text: tk.Text, line: str, base: tuple[str, ...]) -> None:
        for style, content, url in changelog.inline_spans(line):
            if style == "plain":
                tags = base
            elif style == "link":
                self._link_serial += 1
                link_tag = f"link{self._link_serial}"
                text.tag_configure(link_tag, foreground=ACCENT, underline=True)
                text.tag_bind(link_tag, "<Button-1>", lambda _e, target=url: webbrowser.open(target))
                tags = (*base, "link", link_tag)
            else:
                tags = (*base, style)
            text.insert("end", content, tags)
        text.insert("end", "\n", base)

    def _fill_changelog(self, text: tk.Text) -> None:
        self._configure_changelog_tags(text)
        text.configure(state="normal")
        text.delete("1.0", "end")
        raw = changelog.load_changelog()
        if not raw.strip():
            text.insert("end", "The changelog couldn't be loaded from this build.\n", ("intro",))
            text.insert("end", "\n")
            self._insert_changelog_spans(
                text,
                "Release notes are on the [GitHub releases page](https://github.com/HrazHub/downloads-janitor/releases).",
                ("body",),
            )
        else:
            for kind, content in changelog.classify_lines(raw, __version__):
                if kind == "blank":
                    text.insert("end", "\n", ("body",))
                elif kind in ("version", "version_current"):
                    text.insert("end", content + "\n", (kind,))
                elif kind == "section":
                    text.insert("end", content + "\n", ("section",))
                elif kind == "bullet":
                    text.insert("end", "\u2022  ", ("bullet", "bullet_marker"))
                    self._insert_changelog_spans(text, content, ("bullet",))
                elif kind == "intro":
                    self._insert_changelog_spans(text, content, ("intro",))
                else:
                    self._insert_changelog_spans(text, content, ("body",))
        text.configure(state="disabled")
        text.yview_moveto(0.0)

    # ---- updates -----------------------------------------------------------

    def _style_update_link(self) -> None:
        if self.updating:
            self.update_link.config(text=self._link_text or "Downloading update\u2026", fg=ACCENT, font=(FONT, 9, "bold"))
        elif self.update_info is not None:
            self.update_link.config(
                text=f"v{__version__} \u2192 v{self.update_info.version} available", fg=ACCENT, font=(FONT, 9, "bold")
            )
        else:
            self.update_link.config(text=f"v{__version__} \u00b7 Check for updates", fg=MUTED, font=(FONT, 9))

    def _sync_update_buttons(self) -> None:
        idle = not self.updating
        set_button_enabled(self.update_install_btn, idle)
        set_button_enabled(self.update_notes_btn, idle)
        set_button_enabled(self.update_later_btn, idle)

    def on_update_link(self) -> None:
        if self.updating:
            return
        if self.update_info is not None:
            self.start_update()
        else:
            self.check_updates(silent=False)

    def check_updates(self, silent: bool = True) -> None:
        if self.updating:
            return
        if not silent:
            self.update_link.config(text=f"v{__version__} \u00b7 Checking\u2026", fg=ACCENT)
        threading.Thread(target=self._check_worker, args=(silent,), daemon=True).start()

    def _check_worker(self, silent: bool) -> None:
        try:
            info = updater.check_for_update(current=__version__)
        except Exception as exc:  # noqa: BLE001 - UpdateError or anything unexpected
            self._post(self._check_done, silent, None, str(exc))
        else:
            self._post(self._check_done, silent, info, None)

    def _check_done(self, silent: bool, info, error: str | None) -> None:
        if self.updating:
            return
        if error:
            self._style_update_link()
            if not silent:
                messagebox.showerror("Couldn't check for updates", error, parent=self.root)
            return
        if info is not None:
            self.update_info = info
            self.update_text.config(text=f"Update available \u2014 Downloads Janitor v{info.version} is ready to install.")
            if not self.update_bar.winfo_ismapped():
                self.update_bar.pack(fill="x", padx=22, pady=(0, 12), before=self.controls_card)
            self._style_update_link()
            if not silent:
                self.start_update()
        else:
            self._style_update_link()
            if not silent:
                messagebox.showinfo(
                    "You're up to date", f"Downloads Janitor v{__version__} is the latest version.", parent=self.root
                )

    def dismiss_update(self) -> None:
        self.update_bar.pack_forget()

    def show_update_notes(self) -> None:
        if self.update_info is None:
            return
        notes = self.update_info.notes or "No release notes were provided for this version."
        messagebox.showinfo(f"What's new in v{self.update_info.version}", notes, parent=self.root)

    def start_update(self) -> None:
        if self.updating or self.update_info is None:
            return
        if self.busy:
            messagebox.showinfo("Still working", "Let the current scan or move finish first.", parent=self.root)
            return
        info = self.update_info
        if not updater.is_frozen():
            messagebox.showinfo(
                "Update available",
                f"Downloads Janitor v{info.version} is available on GitHub.\n\n"
                "This is a source checkout, so it can't replace itself. "
                "Run the packaged DownloadsJanitor.exe to install updates automatically.",
                parent=self.root,
            )
            return
        notes = info.notes.strip()
        if len(notes) > 1500:
            notes = notes[:1500].rstrip() + "\u2026"
        size_text = f"The download is about {core.human_size(info.size)}. " if info.size else ""
        message = (
            f"Download and install Downloads Janitor v{info.version}?\n\n"
            + (f"What's new:\n{notes}\n\n" if notes else "")
            + size_text
            + "The app will close, replace itself and restart. Your files and undo history are untouched."
        )
        if not messagebox.askokcancel("Install update", message, icon="question", parent=self.root):
            return

        self.updating = True
        self._link_text = "Starting download\u2026"
        self._style_update_link()
        self._sync_update_buttons()
        # Non-daemon: the download and helper hand-off must not be cut short by closing the window.
        threading.Thread(target=self._update_worker, args=(info,), daemon=False).start()

    def _update_worker(self, info: updater.UpdateInfo) -> None:
        def progress(done: int, total: int) -> None:
            percent = min(100, int(done * 100 / total)) if total else 0
            self._post(self._download_progress, percent)

        try:
            path = updater.download_update(info, progress=progress)
            if not updater.is_frozen():
                raise updater.UpdateError("Updates can only be installed by the packaged DownloadsJanitor.exe.")
            updater.install_update(path, Path(sys.executable))
        except Exception as exc:  # noqa: BLE001
            self._post(self._update_failed, str(exc))
        else:
            self._post(self._update_ready)

    def _download_progress(self, percent: int) -> None:
        if self.updating:
            self._link_text = f"Downloading update\u2026 {percent}%"
            self._style_update_link()

    def _update_ready(self) -> None:
        # The helper script is now waiting for this process to exit; closing the window lets it swap the exe.
        self.updating = False
        self._link_text = None
        self.root.destroy()

    def _update_failed(self, message: str) -> None:
        self.updating = False
        self._link_text = None
        self._style_update_link()
        self._sync_update_buttons()
        messagebox.showerror(
            "Update failed",
            f"{message}\n\nYou can keep using this version, or download the new one from the releases page.",
            parent=self.root,
        )


def main() -> None:
    if os.name == "nt":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"{APP_NAME}.{__version__}")
        except Exception:
            pass
    try:
        updater.cleanup_stale_files(updater.current_executable())
    except Exception:
        pass
    root = tk.Tk()
    JanitorApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
