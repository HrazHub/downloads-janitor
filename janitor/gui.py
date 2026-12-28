"""Tkinter desktop UI for Downloads Janitor — v2 "Aurora" workspace.

The window is split into a dark navigation sidebar and a bright content area
with four pages: Organize, Duplicates, History and Settings. The heavy lifting
still lives in :mod:`janitor.core`; the page logic is kept in small mixin
modules so each part stays easy to test.
"""

from __future__ import annotations

import ctypes
import os
import queue
import sys
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox

from . import APP_NAME, __version__, changelog, core, maintenance, prefs, updater
from .ui_duplicates import DuplicatesMixin
from .ui_history import HistoryMixin
from .ui_maintenance import MaintenanceMixin
from .ui_organize import OrganizeMixin
from .ui_settings import SettingsMixin
from .ui_theme import (
    FONT,
    MONO,
    GradientBar,
    PALETTES,
    Toggle,
    apply_segment_style,
    apply_ttk_style,
    default_folder,
    make_button,
    make_scrollbar,
    palette_for,
    resource_path,
    set_button_enabled,
)
from .ui_view import (
    CHECK_OFF,
    CHECK_ON,
    DEFAULT_EMPTY_TEXT,
    ago,
    plan_breakdown,
    plural,
    row_tags,
    row_values,
    view_rows,
)

__all__ = [
    "JanitorApp",
    "main",
    "view_rows",
    "row_values",
    "row_tags",
    "plan_breakdown",
]


class JanitorApp(MaintenanceMixin, SettingsMixin, HistoryMixin, DuplicatesMixin, OrganizeMixin):
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.settings = prefs.load_settings()
        self.theme_name = self.settings.get("theme", "light")
        if self.theme_name not in PALETTES:
            self.theme_name = "light"
        self.c = palette_for(self.theme_name)
        self.initial_folder = self._compute_initial_folder()
        self.group_mode = self.settings.get("last_group_by", "type")
        if self.group_mode not in ("type", "month"):
            self.group_mode = "type"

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

        self.rendering = False
        self._render_job: str | None = None
        self._render_generation = 0
        self.filter_text = ""
        self._filter_job: str | None = None
        self._suspend_filter = False
        self.sort_column: str | None = None
        self.sort_reverse = False
        self.kind_filter = "all"
        self._scan_empty_text = DEFAULT_EMPTY_TEXT
        self._scan_serial = 0

        self._changelog_win: tk.Toplevel | None = None
        self._changelog_text: tk.Text | None = None
        self._link_serial = 0
        self.page = "organize"
        self._nav_items: dict[str, tk.Label] = {}
        self._pages: dict[str, tk.Frame] = {}
        self._restore_ui: dict | None = None
        self._pending_theme_job: str | None = None
        self._history_runs: list[dict] = []
        self._history_by_iid: dict[str, dict] = {}
        self._maint_frame: tk.Frame | None = None
        self._maint_status: dict | None = None
        self._pending_maintenance: dict | None = None
        self._maintenance_job: str | None = None
        self._maintenance_checking = False
        self._maint_update_panel: tk.Frame | None = None

        self._setup_window()
        self._build_ui()
        self._show_page("organize")
        if self.rows and self.scan_result is not None:
            self._render_view(reset_scroll=False)
        self._refresh_undo()
        self._sync_buttons()

        # Show the cached notice immediately on restart, then refresh it live.
        cached = maintenance.load_cached() if maintenance.check_enabled() else None
        if cached:
            self._enter_maintenance(cached, fresh=False)

        self.root.after(50, self._drain_events)
        self.root.after(250, self._maybe_show_whats_new)

        if self.settings.get("auto_scan_last_folder") and self.settings.get("remember_last_folder", True):
            last_folder = self.settings.get("last_folder", "")
            if last_folder:
                self.root.after(450, lambda path=last_folder: self._auto_scan_if_idle(path))
        if maintenance.check_enabled():
            self.root.after(120, lambda: self._start_maintenance_check(silent=True))
        if self.settings.get("check_updates_on_startup", True):
            self.root.after(1200, lambda: self.check_updates(silent=True))

    def _auto_scan_if_idle(self, path: str, attempt: int = 0) -> None:
        """Auto-scan the remembered folder, but never while maintenance is active."""
        if self._in_maintenance():
            return
        if maintenance.check_enabled() and self._maintenance_checking and attempt < 25:
            self.root.after(200, lambda: self._auto_scan_if_idle(path, attempt + 1))
            return
        self._auto_scan(path)

    def _compute_initial_folder(self) -> Path:
        last = str(self.settings.get("last_folder", "") or "")
        if self.settings.get("remember_last_folder", True) and last:
            try:
                return core.validate_folder(last)
            except ValueError:
                pass
        return default_folder()

    # ---- window ---------------------------------------------------------

    def _setup_window(self) -> None:
        root = self.root
        root.title(f"Downloads Janitor v{__version__}")
        root.configure(bg=self.c["bg"])
        screen_w, screen_h = root.winfo_screenwidth(), root.winfo_screenheight()
        width = max(1040, min(1240, screen_w - 100))
        height = max(680, min(800, screen_h - 100))
        x = max(0, (screen_w - width) // 2)
        y = max(0, (screen_h - height) // 2 - 24)
        root.geometry(f"{width}x{height}+{x}+{y}")
        root.minsize(1040, 680)
        try:
            icon = resource_path("assets/janitor.ico")
            if icon.exists():
                root.iconbitmap(default=str(icon))
        except tk.TclError:
            pass
        root.protocol("WM_DELETE_WINDOW", self._on_close)
        root.report_callback_exception = self._report_callback_exception  # type: ignore[method-assign]
        self._apply_theme_styles()

    def _apply_theme_styles(self) -> None:
        apply_ttk_style(self.root, self.c, compact=bool(self.settings.get("compact_rows", False)))

    # ---- shell layout -----------------------------------------------------

    def _build_ui(self) -> None:
        self._nav_items = {}
        self._pages = {}
        restore = self._restore_ui or {}
        path_value = restore.get("path") or str(self.initial_folder)
        self.path_var = tk.StringVar(value=path_value)
        self.filter_var = tk.StringVar(value=restore.get("search", ""))
        self._suspend_filter = False

        shell = tk.Frame(self.root, bg=self.c["bg"])
        shell.pack(fill="both", expand=True)
        self._shell = shell
        sidebar = self._build_sidebar(shell)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)

        content = tk.Frame(shell, bg=self.c["bg"])
        content.pack(side="left", fill="both", expand=True)
        self.content = content
        self._build_update_bar(content)
        self.pages_host = tk.Frame(content, bg=self.c["bg"])
        self.pages_host.pack(fill="both", expand=True)

        self._pages["organize"] = self._build_organize_page(self.pages_host)
        self._pages["duplicates"] = self._build_duplicates_page(self.pages_host)
        self._pages["history"] = self._build_history_page(self.pages_host)
        self._pages["settings"] = self._build_settings_page(self.pages_host)

        self._bind_shortcuts()
        self._update_group_hint()
        self._style_group_buttons()
        self._style_kind_buttons()
        self._update_kind_labels()
        self._update_plan_ui()
        self._style_update_link()
        self._apply_saved_update_banner()

    def _bind_shortcuts(self) -> None:
        root = self.root
        root.bind("<F5>", lambda _e: self._shortcut_scan())
        root.bind("<F1>", self._on_f1)
        root.bind("<Control-f>", lambda _e: self._shortcut_filter())
        root.bind("<Control-F>", lambda _e: self._shortcut_filter())
        root.bind("<Control-Return>", lambda _e: self._shortcut_apply())
        root.bind_all("<MouseWheel>", self._on_mousewheel)
        for number, key in enumerate(("organize", "duplicates", "history", "settings"), start=1):
            root.bind(f"<Alt-Key-{number}>", lambda _e, k=key: self._on_nav_key(k))

    def _on_mousewheel(self, event) -> None:
        if self.page != "settings":
            return
        canvas = getattr(self, "_settings_canvas", None)
        if canvas is None:
            return
        try:
            if not canvas.winfo_exists():
                return
            widget = self.root.winfo_containing(event.x_root, event.y_root)
        except Exception:
            return
        node = widget
        while node is not None and node is not canvas:
            node = getattr(node, "master", None)
        if node is not canvas:
            return
        delta = int(-event.delta / 120) if event.delta else 0
        if delta:
            canvas.yview_scroll(delta, "units")

    def _shortcut_scan(self) -> str:
        if not self._in_maintenance():
            self.start_scan()
        return "break"

    def _shortcut_apply(self) -> str:
        if not self._in_maintenance() and self.page == "organize":
            self.start_apply()
        return "break"

    def _shortcut_filter(self) -> str:
        if not self._in_maintenance():
            self.focus_filter()
        return "break"

    def _on_nav_key(self, key: str) -> str:
        if not self._in_maintenance():
            self._show_page(key)
        return "break"

    def _page_header(self, parent: tk.Misc, title: str, subtitle: str, badge_text: str = "", badge_kind: str = "ok") -> tk.Frame:
        c = self.c
        header = tk.Frame(parent, bg=c["bg"])
        header.pack(fill="x")
        left = tk.Frame(header, bg=c["bg"])
        left.pack(side="left", fill="x", expand=True)
        tk.Label(left, text=title, font=(FONT, 19, "bold"), bg=c["bg"], fg=c["text"]).pack(anchor="w")
        tk.Label(
            left,
            text=subtitle,
            font=(FONT, 10),
            bg=c["bg"],
            fg=c["muted"],
            anchor="w",
            justify="left",
            wraplength=640,
        ).pack(anchor="w", pady=(3, 0))
        if badge_text:
            tk.Label(
                header,
                text=badge_text,
                font=(FONT, 9, "bold"),
                bg=c[f"{badge_kind}_bg"],
                fg=c[f"{badge_kind}_fg"],
                padx=10,
                pady=4,
            ).pack(side="right", anchor="n", pady=(2, 0))
        return header

    def _build_sidebar(self, parent: tk.Misc) -> tk.Frame:
        c = self.c
        side = tk.Frame(parent, bg=c["sidebar"], width=222)
        brand = tk.Frame(side, bg=c["sidebar"])
        brand.pack(fill="x", padx=18, pady=(22, 12))
        logo = tk.Canvas(brand, width=38, height=38, bg=c["sidebar"], highlightthickness=0, bd=0)
        logo.pack(side="left")
        logo.create_oval(1, 1, 37, 37, fill=c["accent"], outline=c["accent"])
        logo.create_text(19, 19, text="DJ", fill=c["accent_fg"], font=(FONT, 12, "bold"))
        blurb = tk.Frame(brand, bg=c["sidebar"])
        blurb.pack(side="left", padx=(10, 0))
        tk.Label(blurb, text="Downloads Janitor", font=(FONT, 10, "bold"), bg=c["sidebar"], fg=c["sidebar_brand"]).pack(
            anchor="w"
        )
        tk.Label(blurb, text=f"v{__version__}  \u00b7  Aurora", font=(FONT, 8), bg=c["sidebar"], fg=c["sidebar_muted"]).pack(
            anchor="w", pady=(1, 0)
        )
        GradientBar(side, c["gradient"], bg=c["sidebar"], height=3).pack(fill="x", padx=18, pady=(0, 14))
        tk.Label(side, text="WORKSPACE", font=(FONT, 8, "bold"), bg=c["sidebar"], fg=c["sidebar_muted"]).pack(
            anchor="w", padx=24, pady=(0, 6)
        )
        for key, glyph, label in (
            ("organize", "\u25a6", "Organize"),
            ("duplicates", "\u29c9", "Duplicates"),
            ("history", "\u25f7", "History"),
            ("settings", "\u2699", "Settings"),
        ):
            item = tk.Label(
                side,
                text=f"  {glyph}   {label}",
                font=(FONT, 10),
                bg=c["sidebar"],
                fg=c["sidebar_text"],
                anchor="w",
                padx=10,
                pady=10,
                cursor="hand2",
            )
            item.pack(fill="x", padx=12, pady=2)
            item.bind("<Button-1>", lambda _e, k=key: self._on_nav_key(k))
            item.bind("<Enter>", lambda _e, k=key: self._nav_hover(k, True))
            item.bind("<Leave>", lambda _e, k=key: self._nav_hover(k, False))
            self._nav_items[key] = item
        tk.Frame(side, bg=c["sidebar"]).pack(fill="both", expand=True)

        tk.Frame(side, bg=c["sidebar_hover"], height=1).pack(fill="x", padx=18, pady=(8, 8))
        self.update_link = tk.Label(
            side,
            text="",
            font=(FONT, 9),
            bg=c["sidebar"],
            fg=c["sidebar_muted"],
            cursor="hand2",
            anchor="w",
            padx=20,
            pady=4,
        )
        self.update_link.pack(fill="x")
        self.update_link.bind("<Button-1>", lambda _e: self.on_update_link())
        self.update_link.bind("<Enter>", lambda _e: self.update_link.config(fg=c["sidebar_brand"]))
        self.update_link.bind("<Leave>", lambda _e: self._style_update_link())
        self.changelog_link = tk.Label(
            side,
            text="Changelog   \u00b7   F1",
            font=(FONT, 9),
            bg=c["sidebar"],
            fg=c["sidebar_text"],
            cursor="hand2",
            anchor="w",
            padx=20,
            pady=4,
        )
        self.changelog_link.pack(fill="x")
        self.changelog_link.bind("<Button-1>", lambda _e: self.show_changelog())
        self.changelog_link.bind("<Enter>", lambda _e: self.changelog_link.config(fg=c["sidebar_brand"]))
        self.changelog_link.bind("<Leave>", lambda _e: self.changelog_link.config(fg=c["sidebar_text"]))
        footer = tk.Frame(side, bg=c["sidebar"])
        footer.pack(fill="x", padx=18, pady=(12, 16))
        badge = tk.Frame(footer, bg=c["sidebar_hover"])
        badge.pack(fill="x")
        tk.Label(
            badge,
            text="\u25cf  100% offline  \u00b7  moves only",
            font=(FONT, 8),
            bg=c["sidebar_hover"],
            fg=c["sidebar_text"],
            padx=8,
            pady=6,
        ).pack(fill="x")
        return side

    def _show_page(self, key: str) -> None:
        if key not in self._pages:
            return
        for name, page in self._pages.items():
            page.pack_forget()
        self._pages[key].pack(fill="both", expand=True)
        self.page = key
        self._style_nav()
        if key == "history":
            self._refresh_history()
        elif key == "duplicates":
            self._refresh_duplicates_page()
            self._sync_buttons()

    def _style_nav(self) -> None:
        c = self.c
        for key, item in self._nav_items.items():
            active = key == self.page
            item.config(
                bg=c["sidebar_active"] if active else c["sidebar"],
                fg=c["sidebar_brand"] if active else c["sidebar_text"],
                font=(FONT, 10, "bold" if active else "normal"),
            )

    def _nav_hover(self, key: str, hovering: bool) -> None:
        if key == self.page:
            return
        item = self._nav_items.get(key)
        if item is None:
            return
        c = self.c
        item.config(bg=c["sidebar_hover"] if hovering else c["sidebar"])

    # ---- update banner ----------------------------------------------------

    def _build_update_bar(self, parent: tk.Misc) -> None:
        c = self.c
        bar = tk.Frame(parent, bg=c["update_bg"], highlightbackground=c["update_border"], highlightthickness=1)
        inner = tk.Frame(bar, bg=c["update_bg"])
        inner.pack(fill="x", padx=14, pady=8)
        self.update_text = tk.Label(
            inner, text="", font=(FONT, 10, "bold"), bg=c["update_bg"], fg=c["update_fg"], anchor="w"
        )
        self.update_text.pack(side="left", fill="x", expand=True)
        self.update_later_btn = make_button(inner, "Later", self.dismiss_update, "banner_ghost", small=True, palette=c)
        self.update_later_btn.pack(side="right")
        self.update_notes_btn = make_button(
            inner, "What's new", self.show_update_notes, "banner_ghost", small=True, palette=c
        )
        self.update_notes_btn.pack(side="right", padx=(0, 4))
        self.update_install_btn = make_button(
            inner, "Install update", self.start_update, "primary", small=True, palette=c
        )
        self.update_install_btn.pack(side="right", padx=(0, 8))
        self.update_bar = bar

    def _show_update_bar(self) -> None:
        if self.update_info is None:
            self.update_bar.pack_forget()
            return
        self.update_text.config(
            text=f"Update available \u2014 Downloads Janitor v{self.update_info.version} is ready to install."
        )
        if not self.update_bar.winfo_ismapped():
            self.update_bar.pack(fill="x", padx=26, pady=(18, 0), before=self.pages_host)

    def _apply_saved_update_banner(self) -> None:
        if self.update_info is not None:
            self._show_update_bar()
        else:
            self.update_bar.pack_forget()

    # ---- small UI helpers -------------------------------------------------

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
            pass

    def _report_callback_exception(self, exc_type, exc_value, exc_tb) -> None:
        try:
            messagebox.showerror("Unexpected error", f"{exc_type.__name__}: {exc_value}", parent=self.root)
        except Exception:
            pass

    def _on_close(self) -> None:
        if self.updating:
            messagebox.showinfo(
                "Update in progress", "The update is still being downloaded. Hold on a moment.", parent=self.root
            )
            return
        if self.busy:
            messagebox.showinfo("Still working", "Hold on \u2014 a scan or move is still running.", parent=self.root)
            return
        self.root.destroy()

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        self._sync_buttons()

    def _set_enabled(self, attr: str, enabled: bool, text: str | None = None) -> None:
        btn = getattr(self, attr, None)
        if btn is not None:
            set_button_enabled(btn, enabled, text)

    def _sync_buttons(self) -> None:
        idle = not self.busy and not self.rendering
        selected = sum(1 for row in self.rows if row["include"])
        dups_selected = sum(1 for row in self.rows if row["include"] and row.get("kind") == "duplicate")
        self._set_enabled("scan_btn", not self.busy)
        self._set_enabled("browse_btn", not self.busy)
        self._set_enabled("open_btn", not self.busy)
        self._set_enabled("all_btn", idle and bool(self.rows))
        self._set_enabled("none_btn", idle and bool(self.rows))
        if selected:
            self._set_enabled("apply_btn", idle, f"Apply {plural(selected, 'move')}")
        else:
            self._set_enabled("apply_btn", False, "Apply moves")
        undo_text = f"Undo last run ({self._undo_count})" if self._undo_count else "Undo last run"
        self._set_enabled("undo_btn", idle and self._undo_count > 0, undo_text)
        self._set_enabled("history_undo_btn", idle and self._undo_count > 0, "Undo latest run")
        if dups_selected:
            self._set_enabled("dup_apply_btn", idle, f"Set aside {plural(dups_selected, 'duplicate')}")
        else:
            self._set_enabled("dup_apply_btn", False, "Set aside duplicates")
        for btn in getattr(self, "group_buttons", {}).values():
            set_button_enabled(btn, idle)
        for btn in getattr(self, "kind_buttons", {}).values():
            set_button_enabled(btn, idle)
        if hasattr(self, "filter_entry"):
            self.filter_entry.config(state="normal" if not self.busy else "disabled")
        self._update_sel_label(selected)
        if hasattr(self, "_pending_maintenance"):
            self._maybe_enter_pending_maintenance()

    def _update_sel_label(self, selected: int) -> None:
        if not self.rows:
            text = ""
        elif self.filter_text or self.kind_filter != "all":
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
                text=f"Undo available: {plural(info['count'], 'move')} in \u201c{name}\u201d \u00b7 {ago(info['ts'])}"
            )
        else:
            self._undo_count = 0
            self.undo_label.config(text="No undo history yet \u2014 applied runs show up here.")
        self._refresh_history()

    # ---- changelog --------------------------------------------------------

    def _on_f1(self, _event=None) -> str:
        self.show_changelog()
        return "break"

    def _maybe_show_whats_new(self, attempt: int = 0) -> None:
        """Open the changelog on the first launch after the app was updated."""
        # Give the first maintenance check a moment to decide whether the
        # screen is active, so What's new never pops over the maintenance gate.
        if maintenance.check_enabled() and self._maintenance_checking and attempt < 30:
            self.root.after(150, lambda: self._maybe_show_whats_new(attempt + 1))
            return
        try:
            previous = prefs.take_upgrade(__version__)
        except Exception:  # noqa: BLE001 - never block startup over UI state
            previous = None
        if previous and not self._in_maintenance():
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

        c = self.c
        top = tk.Toplevel(self.root)
        top.withdraw()
        top.title(win_title)
        top.configure(bg=c["bg"])
        top.minsize(560, 420)
        try:
            top.transient(self.root)
        except tk.TclError:
            pass

        GradientBar(top, c["gradient"], bg=c["bg"], height=4).pack(fill="x")
        header = tk.Frame(top, bg=c["bg"])
        header.pack(fill="x", padx=22, pady=(16, 10))
        tk.Label(header, text=heading, font=(FONT, 17, "bold"), bg=c["bg"], fg=c["text"]).pack(anchor="w")
        tk.Label(header, text=subtitle, font=(FONT, 10), bg=c["bg"], fg=c["muted"]).pack(anchor="w", pady=(2, 0))

        card = tk.Frame(top, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        card.pack(fill="both", expand=True, padx=22, pady=(0, 12))
        card.rowconfigure(0, weight=1)
        card.columnconfigure(0, weight=1)
        text = tk.Text(
            card,
            wrap="word",
            bg=c["card"],
            fg=c["text"],
            relief="flat",
            bd=0,
            highlightthickness=0,
            padx=20,
            pady=14,
            font=(FONT, 10),
            cursor="arrow",
            selectbackground=c["row_select"],
            selectforeground=c["text"],
            insertwidth=0,
            undo=False,
        )
        scroll = make_scrollbar(card, text.yview)
        text.configure(yscrollcommand=scroll.set)
        text.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns", padx=(0, 4), pady=4)
        self._fill_changelog(text)

        footer = tk.Frame(top, bg=c["bg"])
        footer.pack(fill="x", padx=22, pady=(0, 16))
        tk.Label(footer, text=f"You're running v{__version__}", font=(FONT, 9), bg=c["bg"], fg=c["muted"]).pack(
            side="left"
        )
        close_btn = make_button(footer, "Close", top.destroy, "secondary", palette=c)
        close_btn.pack(side="right")

        top.protocol("WM_DELETE_WINDOW", top.destroy)
        top.bind("<Escape>", lambda _e: top.destroy())
        top.bind("<Destroy>", self._on_changelog_destroy)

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

    def _configure_changelog_tags(self, text: tk.Text) -> None:
        c = self.c
        text.tag_configure("body", font=(FONT, 10), foreground=c["text"], spacing1=1, spacing3=3)
        text.tag_configure("intro", font=(FONT, 10), foreground=c["muted"], spacing1=1, spacing3=8)
        text.tag_configure("version", font=(FONT, 14, "bold"), foreground=c["text"], spacing1=16, spacing3=5)
        text.tag_configure("version_current", font=(FONT, 14, "bold"), foreground=c["accent_text"], spacing1=16, spacing3=5)
        text.tag_configure("section", font=(FONT, 10, "bold"), foreground=c["accent_text"], spacing1=10, spacing3=2)
        text.tag_configure("bullet", font=(FONT, 10), foreground=c["text"], lmargin1=8, lmargin2=26, spacing1=2, spacing3=2)
        text.tag_configure("bullet_marker", foreground=c["muted"])
        text.tag_configure("bold", font=(FONT, 10, "bold"))
        text.tag_configure("bold_code", font=(MONO, 9, "bold"), background=c["card_alt"], foreground=c["text"])
        text.tag_configure("italic", font=(FONT, 10, "italic"))
        text.tag_configure("code", font=(MONO, 9), background=c["card_alt"], foreground=c["text"])
        text.tag_configure("link", foreground=c["accent_text"], underline=True)

    def _insert_changelog_spans(self, text: tk.Text, line: str, base: tuple[str, ...]) -> None:
        c = self.c
        for style, content, url in changelog.inline_spans(line):
            if style == "plain":
                tags = base
            elif style == "link":
                self._link_serial += 1
                link_tag = f"link{self._link_serial}"
                text.tag_configure(link_tag, foreground=c["accent_text"], underline=True)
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

    # ---- updates ----------------------------------------------------------

    def _style_update_link(self) -> None:
        c = self.c
        if self.updating:
            self.update_link.config(
                text=self._link_text or "Downloading update\u2026", fg=c["sidebar_accent"], font=(FONT, 9, "bold")
            )
        elif self.update_info is not None:
            self.update_link.config(
                text=f"v{__version__} \u2192 v{self.update_info.version} available",
                fg=c["sidebar_accent"],
                font=(FONT, 9, "bold"),
            )
        else:
            self.update_link.config(text=f"v{__version__} \u00b7 Check for updates", fg=c["sidebar_muted"], font=(FONT, 9))
        note = getattr(self, "settings_update_note", None)
        if note is not None:
            if self.updating:
                text = "Downloading the update\u2026"
            elif self.update_info is not None:
                text = f"Version {self.update_info.version} is ready \u2014 use the update banner at the top of the window."
            else:
                text = (
                    f"You're running v{__version__}. Updates are checked only when you open the app or press Check for updates."
                )
            note.config(text=text)
        self._sync_maintenance_update()

    def _sync_update_buttons(self) -> None:
        idle = not self.updating
        self._set_enabled("update_install_btn", idle)
        self._set_enabled("update_notes_btn", idle)
        self._set_enabled("update_later_btn", idle)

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
            self.update_link.config(text=f"v{__version__} \u00b7 Checking\u2026", fg=self.c["sidebar_accent"])
        import threading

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
            self._show_update_bar()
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
        import threading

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
        self._maybe_enter_pending_maintenance()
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

