"""Tkinter desktop UI for Downloads Janitor."""

from __future__ import annotations

import ctypes
import os
import queue
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import APP_NAME, __version__, core, updater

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
        self.folder: Path | None = None
        self._undo_count = 0
        self._events: "queue.Queue[tuple]" = queue.Queue()
        self.update_info: updater.UpdateInfo | None = None
        self.updating = False
        self._link_text: str | None = None

        self._setup_window()
        self._build_ui()
        self._refresh_undo()
        self._sync_buttons()
        self.root.after(50, self._drain_events)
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
            text="Sort a folder by file type, set aside exact duplicates, and undo the whole run in one click.",
            font=(FONT, 10),
            bg=BG,
            fg=MUTED,
        ).pack(anchor="w", pady=(2, 0))
        side = tk.Frame(header, bg=BG)
        side.pack(side="right", anchor="n", pady=(4, 0))
        tk.Label(side, text="100% offline", font=(FONT, 9, "bold"), bg="#E7F6EE", fg="#047857", padx=10, pady=4).pack(
            anchor="e"
        )
        self.update_link = tk.Label(side, text="", font=(FONT, 9), bg=BG, fg=MUTED, cursor="hand2")
        self.update_link.pack(anchor="e", pady=(7, 0))
        self.update_link.bind("<Button-1>", lambda _e: self.on_update_link())
        self.update_link.bind("<Enter>", lambda _e: self.update_link.config(fg=ACCENT_HOVER))
        self.update_link.bind("<Leave>", lambda _e: self._style_update_link())
        self._style_update_link()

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

        self.summary_var = tk.StringVar(
            value="Pick a folder and hit Scan. Nothing moves until you click Apply."
        )
        tk.Label(
            inner,
            textvariable=self.summary_var,
            font=(FONT, 9),
            bg=CARD,
            fg=MUTED,
            anchor="w",
            justify="left",
        ).grid(row=1, column=0, columnspan=4, sticky="w", pady=(10, 0))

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

        body = tk.Frame(card, bg=CARD)
        body.grid(row=1, column=0, columnspan=2, sticky="nsew")
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=1)

        self.tree = ttk.Treeview(body, columns=COLUMNS, show="headings", style="Janitor.Treeview", selectmode="extended")
        for column in COLUMNS:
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
        self._show_empty("Choose a folder and click Scan to preview what would move.")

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
        idle = not self.busy
        selected = sum(1 for row in self.rows if row["include"])
        set_button_enabled(self.scan_btn, idle)
        set_button_enabled(self.browse_btn, idle)
        set_button_enabled(self.open_btn, idle)
        set_button_enabled(self.all_btn, idle and bool(self.rows))
        set_button_enabled(self.none_btn, idle and bool(self.rows))
        if selected:
            set_button_enabled(self.apply_btn, idle, f"Apply {_plural(selected, 'move')}")
        else:
            set_button_enabled(self.apply_btn, False, "Apply moves")
        undo_text = f"Undo last run ({self._undo_count})" if self._undo_count else "Undo last run"
        set_button_enabled(self.undo_btn, idle and self._undo_count > 0, undo_text)
        self.sel_label.config(text=f"{selected} of {len(self.rows)} selected" if self.rows else "")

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

    # ---- tree rows -------------------------------------------------------

    def _row_values(self, row: dict) -> tuple[str, ...]:
        item: core.PlanItem = row["item"]
        try:
            destination = str(item.dst.relative_to(self.folder)) if self.folder else str(item.dst)
        except ValueError:
            destination = str(item.dst)
        action = "Duplicate" if item.action == "duplicate" else "Move"
        return (
            CHECK_ON if row["include"] else CHECK_OFF,
            action,
            item.src.name,
            item.category,
            destination,
            core.human_size(item.size),
        )

    def _row_tags(self, row: dict) -> tuple[str, ...]:
        if not row["include"]:
            return ("excluded",)
        return ("duplicate",) if row["item"].action == "duplicate" else ("organize",)

    def _populate_tree(self) -> None:
        self.tree.delete(*self.tree.get_children())
        for index, row in enumerate(self.rows):
            iid = str(index)
            row["iid"] = iid
            self.tree.insert("", "end", iid=iid, values=self._row_values(row), tags=self._row_tags(row))
        if self.rows:
            self._hide_empty()
        self._sync_buttons()

    def _toggle(self, iid: str) -> None:
        if self.busy:
            return
        try:
            row = self.rows[int(iid)]
        except (ValueError, IndexError):
            return
        row["include"] = not row["include"]
        self.tree.set(iid, "include", CHECK_ON if row["include"] else CHECK_OFF)
        self.tree.item(iid, tags=self._row_tags(row))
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
        if self.busy or not self.rows:
            return
        for row in self.rows:
            if row["include"] != include:
                row["include"] = include
                iid = row["iid"]
                self.tree.set(iid, "include", CHECK_ON if include else CHECK_OFF)
                self.tree.item(iid, tags=self._row_tags(row))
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
        self.path_var.set(str(folder))
        self._set_busy(True)
        self.summary_var.set("Scanning\u2026")
        self._show_empty("Scanning\u2026")
        threading.Thread(target=self._scan_worker, args=(folder,), daemon=True).start()

    def _scan_worker(self, folder: Path) -> None:
        try:
            result = core.scan_folder(folder)
        except Exception as exc:  # noqa: BLE001
            self._post(self._scan_failed, str(exc))
        else:
            self._post(self._scan_done, result)

    def _scan_done(self, result: core.ScanResult) -> None:
        self.folder = result.folder
        self.rows = [{"item": item, "include": True, "iid": ""} for item in result.items]
        self._populate_tree()
        self.summary_var.set(self._describe_scan(result))
        if not self.rows:
            if result.scanned == 0:
                self._show_empty("This folder is empty \u2014 nothing to tidy.")
            elif result.untouched:
                self._show_empty(f"Nothing to tidy here \u2014 the {_plural(result.untouched, 'unmatched file')} will stay where they are.")
            else:
                self._show_empty("Nothing to tidy here \u2014 this folder is already clean.")
        self._set_busy(False)
        self._refresh_undo()

    def _scan_failed(self, message: str) -> None:
        self.rows = []
        self._populate_tree()
        self._set_busy(False)
        self.summary_var.set("The scan failed.")
        self._show_empty("The scan failed \u2014 see the message for details.")
        messagebox.showerror("Scan failed", message, parent=self.root)

    @staticmethod
    def _describe_scan(result: core.ScanResult) -> str:
        parts = [f"{_plural(result.scanned, 'file')} scanned"]
        if result.organize_count:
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
        if self.busy or self.folder is None:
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
            details.append(f"{_plural(organized, 'file')} filed into type folders")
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
        # Non-daemon thread: even if the window is closed, an in-flight move must finish and be journaled.
        threading.Thread(target=self._apply_worker, args=(folder, chosen), daemon=False).start()

    def _apply_worker(self, folder: Path, chosen: list[core.PlanItem]) -> None:
        try:
            result = core.apply_items(folder, chosen)
        except Exception as exc:  # noqa: BLE001
            self._post(self._operation_failed, "Apply failed", str(exc))
        else:
            self._post(self._apply_done, result)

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
        if self.busy:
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
        messagebox.showerror(title, message, parent=self.root)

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
