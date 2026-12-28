"""Settings page: themes, startup behaviour, data folder and about/shortcuts."""

from __future__ import annotations

import os
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

from . import APP_NAME, __version__, core, prefs, updater
from .ui_theme import (
    FONT,
    MONO,
    GradientBar,
    PALETTES,
    Toggle,
    apply_ttk_style,
    make_button,
    make_scrollbar,
    palette_for,
)
from .ui_view import plural


class SettingsMixin:
    # ---- building blocks --------------------------------------------------

    def _register_wrap(self, label: tk.Label, extra: int = 62) -> tk.Label:
        self._wrap_labels.append((label, extra))
        return label

    def _resize_settings_wraps(self, width: int) -> None:
        for label, extra in getattr(self, "_wrap_labels", []):
            try:
                label.config(wraplength=max(120, int(width / 2) - extra))
            except tk.TclError:
                pass

    def _settings_card(self, parent: tk.Misc, title: str, subtitle: str = "") -> tk.Frame:
        c = self.c
        card = tk.Frame(parent, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        head = tk.Frame(card, bg=c["card"])
        head.pack(fill="x", padx=16, pady=(14, 4))
        tk.Label(head, text=title, font=(FONT, 11, "bold"), bg=c["card"], fg=c["text"]).pack(anchor="w")
        if subtitle:
            label = tk.Label(
                head,
                text=subtitle,
                font=(FONT, 9),
                bg=c["card"],
                fg=c["muted"],
                anchor="w",
                justify="left",
                wraplength=430,
            )
            label.pack(anchor="w", pady=(2, 0))
            self._register_wrap(label)
        return card

    def _setting_row(self, parent: tk.Misc, title: str, desc: str, key: str, value: bool) -> Toggle:
        c = self.c
        row = tk.Frame(parent, bg=c["card"])
        row.pack(fill="x", padx=16, pady=(6, 10))
        left = tk.Frame(row, bg=c["card"])
        left.pack(side="left", fill="x", expand=True)
        tk.Label(left, text=title, font=(FONT, 10, "bold"), bg=c["card"], fg=c["text"], anchor="w").pack(anchor="w")
        desc_label = tk.Label(
            left,
            text=desc,
            font=(FONT, 9),
            bg=c["card"],
            fg=c["muted"],
            anchor="w",
            justify="left",
            wraplength=320,
        )
        desc_label.pack(anchor="w", pady=(2, 0))
        self._register_wrap(desc_label, 124)
        toggle = Toggle(row, bool(value), lambda v, k=key: self._on_toggle(k, v), c)
        toggle.pack(side="right", padx=(10, 0), anchor="n", pady=(2, 0))
        return toggle

    def _divider(self, parent: tk.Misc) -> None:
        tk.Frame(parent, bg=self.c["border"], height=1).pack(fill="x", padx=16, pady=(2, 8))

    def _draw_theme_preview(self, canvas: tk.Canvas, pal: dict) -> None:
        canvas.delete("all")
        width = canvas.winfo_width()
        height = canvas.winfo_height()
        if width <= 1 or height <= 1:
            width, height = 200, 58
        canvas.create_rectangle(0, 0, width, height, fill=pal["bg"], outline="")
        side_w = int(width * 0.23)
        canvas.create_rectangle(0, 0, side_w, height, fill=pal["sidebar"], outline="")
        canvas.create_oval(6, 7, 17, 18, fill=pal["accent"], outline="")
        canvas.create_rectangle(5, 26, side_w - 6, 32, fill=pal["sidebar_active"], outline="")
        canvas.create_rectangle(5, 37, side_w - 12, 40, fill=pal["sidebar_muted"], outline="")
        x0 = side_w + 8
        canvas.create_rectangle(x0, 8, width - 8, height - 8, fill=pal["card"], outline=pal["border"])
        canvas.create_rectangle(x0 + 8, 16, x0 + 8 + int((width - x0) * 0.42), 20, fill=pal["text"], outline="")
        canvas.create_rectangle(x0 + 8, 26, x0 + 34, 44, fill=pal["accent"], outline="")
        bar_x = x0 + 42
        canvas.create_rectangle(bar_x, 26, width - 14, 30, fill=pal["border"], outline="")
        canvas.create_rectangle(bar_x, 36, width - 22, 40, fill=pal["border"], outline="")
        canvas.create_rectangle(bar_x, 45, width - 30, 48, fill=pal["accent"], outline="")

    def _theme_tile(self, parent: tk.Misc, key: str, selected: bool) -> tk.Frame:
        c = self.c
        pal = palette_for(key)
        frame = tk.Frame(
            parent,
            bg=c["card_alt"],
            highlightbackground=c["accent"] if selected else c["border"],
            highlightthickness=2 if selected else 1,
            cursor="hand2",
        )
        preview = tk.Canvas(frame, height=58, bg=pal["bg"], highlightthickness=0, bd=0, cursor="hand2")
        preview.pack(fill="x", padx=10, pady=(10, 8))
        preview.bind("<Configure>", lambda _e, cv=preview, p=pal: self._draw_theme_preview(cv, p))
        title_row = tk.Frame(frame, bg=c["card_alt"], cursor="hand2")
        title_row.pack(fill="x", padx=10)
        title = tk.Label(
            title_row,
            text=pal["name"],
            font=(FONT, 10, "bold"),
            bg=c["card_alt"],
            fg=c["accent_text"] if selected else c["text"],
            cursor="hand2",
        )
        title.pack(side="left")
        mark = tk.Label(
            title_row,
            text="\u25cf Selected" if selected else "",
            font=(FONT, 8, "bold"),
            bg=c["card_alt"],
            fg=c["accent_text"],
            cursor="hand2",
        )
        mark.pack(side="right")
        desc = tk.Label(
            frame,
            text=pal["tagline"],
            font=(FONT, 8),
            bg=c["card_alt"],
            fg=c["muted"],
            anchor="w",
            cursor="hand2",
        )
        desc.pack(fill="x", padx=10, pady=(2, 10))

        def choose(_event=None):
            self._request_theme(key)

        for widget in (frame, preview, title_row, title, mark, desc):
            widget.bind("<Button-1>", choose)
        return frame

    def _shortcut_row(self, parent: tk.Misc, keys: str, description: str) -> None:
        c = self.c
        row = tk.Frame(parent, bg=c["card"])
        row.pack(fill="x", padx=16, pady=4)
        tk.Label(
            row,
            text=keys,
            font=(MONO, 8, "bold"),
            bg=c["chip_bg"],
            fg=c["text"],
            padx=7,
            pady=3,
        ).pack(side="left")
        desc_label = tk.Label(row, text=description, font=(FONT, 9), bg=c["card"], fg=c["muted"], anchor="w", justify="left")
        desc_label.pack(side="left", padx=(10, 0), fill="x", expand=True)
        self._register_wrap(desc_label, 190)

    # ---- page builder -----------------------------------------------------

    def _build_settings_page(self, parent: tk.Frame) -> tk.Frame:
        c = self.c
        page = tk.Frame(parent, bg=c["bg"])
        wrap = tk.Frame(page, bg=c["bg"])
        wrap.pack(fill="both", expand=True, padx=26, pady=(22, 18))

        self._page_header(
            wrap,
            "Settings",
            "Tune how Downloads Janitor looks and behaves. Everything is stored locally in your app data folder.",
            badge_text="\u25cf  Saved on this PC",
            badge_kind="info",
        )

        self._wrap_labels: list[tuple[tk.Label, int]] = []
        host = tk.Frame(wrap, bg=c["bg"])
        host.pack(fill="both", expand=True, pady=(14, 0))
        host.rowconfigure(0, weight=1)
        host.columnconfigure(0, weight=1)
        canvas = tk.Canvas(host, bg=c["bg"], highlightthickness=0, bd=0)
        canvas.grid(row=0, column=0, sticky="nsew")
        vbar = make_scrollbar(host, canvas.yview)
        vbar.grid(row=0, column=1, sticky="ns")
        canvas.configure(yscrollcommand=vbar.set)
        inner = tk.Frame(canvas, bg=c["bg"])
        window_id = canvas.create_window((0, 0), window=inner, anchor="nw")
        inner.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: (canvas.itemconfigure(window_id, width=e.width), self._resize_settings_wraps(e.width)))
        self._settings_canvas = canvas
        self._settings_inner = inner

        body = tk.Frame(inner, bg=c["bg"])
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=1, uniform="settings")
        body.columnconfigure(1, weight=1, uniform="settings")
        left = tk.Frame(body, bg=c["bg"])
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
        right = tk.Frame(body, bg=c["bg"])
        right.grid(row=0, column=1, sticky="nsew", padx=(7, 0))

        # Appearance ---------------------------------------------------------
        appearance = self._settings_card(left, "Appearance", "Pick the palette that suits your desk. Changes apply immediately.")
        appearance.pack(fill="x")
        tiles = tk.Frame(appearance, bg=c["card"])
        tiles.pack(fill="x", padx=16, pady=(8, 4))
        tiles.columnconfigure(0, weight=1, uniform="theme")
        tiles.columnconfigure(1, weight=1, uniform="theme")
        for index, key in enumerate(("light", "midnight")):
            tile = self._theme_tile(tiles, key, selected=self.theme_name == key)
            tile.grid(row=0, column=index, sticky="ew", padx=(0 if index == 0 else 5, 0 if index == 1 else 5))
        self._divider(appearance)
        self._setting_row(
            appearance,
            "Compact table rows",
            "Fit more files on screen with slimmer rows in the plan table.",
            "compact_rows",
            self.settings.get("compact_rows", False),
        )

        # Behavior -----------------------------------------------------------
        behavior = self._settings_card(left, "Behavior", "Startup and folder memory. All toggles are optional.")
        behavior.pack(fill="x", pady=(14, 0))
        self._setting_row(
            behavior,
            "Check for updates on startup",
            "One quiet GitHub Releases check when the window opens. Offline is always fine.",
            "check_updates_on_startup",
            self.settings.get("check_updates_on_startup", True),
        )
        self._divider(behavior)
        self._setting_row(
            behavior,
            "Remember my last folder",
            "Open with the folder you scanned last already filled into Organize.",
            "remember_last_folder",
            self.settings.get("remember_last_folder", True),
        )
        self._divider(behavior)
        self._setting_row(
            behavior,
            "Auto-scan that folder on launch",
            "Scan the remembered folder straight away when the app opens (requires Remember to be on).",
            "auto_scan_last_folder",
            self.settings.get("auto_scan_last_folder", False),
        )

        # Data ---------------------------------------------------------------
        data_card = self._settings_card(left, "App data", "Journal, settings and hidden last-run version live here.")
        data_card.pack(fill="x", pady=(14, 0))
        data_inner = tk.Frame(data_card, bg=c["card"])
        data_inner.pack(fill="x", padx=16, pady=(6, 14))
        data_path = tk.Label(
            data_inner,
            text=str(core.data_dir()),
            font=(MONO, 8),
            bg=c["card_alt"],
            fg=c["text"],
            anchor="w",
            justify="left",
            padx=8,
            pady=6,
            wraplength=390,
        )
        data_path.pack(fill="x")
        self._register_wrap(data_path, 114)
        buttons = tk.Frame(data_inner, bg=c["card"])
        buttons.pack(fill="x", pady=(10, 0))
        make_button(buttons, "Open data folder", self._open_data_folder, "secondary", small=True, palette=c).pack(
            side="left"
        )
        make_button(buttons, "Open update cache", self._open_updates_folder, "ghost", small=True, palette=c).pack(
            side="left", padx=(6, 0)
        )

        # About --------------------------------------------------------------
        about = self._settings_card(right, "About Downloads Janitor")
        about.pack(fill="x")
        about_top = tk.Frame(about, bg=c["card"])
        about_top.pack(fill="x", padx=16, pady=(8, 4))
        logo = tk.Canvas(about_top, width=44, height=44, bg=c["card"], highlightthickness=0, bd=0)
        logo.pack(side="left")
        logo.create_oval(2, 2, 42, 42, fill=c["accent"], outline=c["accent"])
        logo.create_text(22, 22, text="DJ", fill=c["accent_fg"], font=(FONT, 13, "bold"))
        blurb = tk.Frame(about_top, bg=c["card"])
        blurb.pack(side="left", padx=(10, 0))
        tk.Label(blurb, text=f"Version {__version__}  \u00b7  Aurora", font=(FONT, 11, "bold"), bg=c["card"], fg=c["text"]).pack(
            anchor="w"
        )
        tk.Label(blurb, text="Single portable .exe \u00b7 no installer", font=(FONT, 9), bg=c["card"], fg=c["muted"]).pack(
            anchor="w", pady=(1, 0)
        )
        for line in (
            "Moves only \u2014 there is no delete button anywhere.",
            "Never overwrites a file; clashes get a (1) suffix.",
            "100% offline for your files and undo journal.",
        ):
            row = tk.Frame(about, bg=c["card"])
            row.pack(fill="x", padx=16, pady=2)
            tk.Label(row, text="\u2713", font=(FONT, 9, "bold"), bg=c["card"], fg=c["success_text"]).pack(side="left")
            line_label = tk.Label(
                row, text=line, font=(FONT, 9), bg=c["card"], fg=c["muted"], anchor="w", justify="left", wraplength=360
            )
            line_label.pack(side="left", padx=(6, 0))
            self._register_wrap(line_label, 100)
        self.settings_update_note = tk.Label(
            about,
            text="",
            font=(FONT, 9),
            bg=c["card"],
            fg=c["muted"],
            anchor="w",
            justify="left",
            wraplength=390,
        )
        self.settings_update_note.pack(fill="x", padx=16, pady=(10, 4))
        self._register_wrap(self.settings_update_note, 94)
        about_buttons = tk.Frame(about, bg=c["card"])
        about_buttons.pack(fill="x", padx=16, pady=(4, 14))
        make_button(about_buttons, "Check for updates", lambda: self.check_updates(silent=False), "secondary", small=True, palette=c).pack(
            side="left"
        )
        make_button(about_buttons, "Changelog  (F1)", lambda: self.show_changelog(), "ghost", small=True, palette=c).pack(
            side="left", padx=(6, 0)
        )

        # Shortcuts ----------------------------------------------------------
        shortcuts = self._settings_card(right, "Keyboard shortcuts", "Everything important is one keystroke away.")
        shortcuts.pack(fill="x", pady=(14, 0))
        for keys, description in (
            ("F5", "Scan the folder in the path box"),
            ("Ctrl+F", "Jump to the plan search box"),
            ("Ctrl+A", "Select all rows (when the table is focused)"),
            ("Ctrl+Enter", "Apply the selected moves"),
            ("Space", "Toggle selected rows in the table"),
            ("Alt+1 \u2026 Alt+4", "Jump to Organize, Duplicates, History, Settings"),
            ("F1", "Open the in-app changelog"),
        ):
            self._shortcut_row(shortcuts, keys, description)
        tk.Frame(shortcuts, bg=c["card"], height=8).pack()
        tk.Frame(inner, bg=c["bg"], height=8).pack()
        return page

    # ---- settings callbacks / theme rebuild --------------------------------

    def _on_toggle(self, key: str, value: bool) -> None:
        self.settings[key] = bool(value)
        prefs.set_setting(key, bool(value))
        if key == "remember_last_folder" and value:
            prefs.set_setting("last_folder", self.path_var.get().strip().strip('"'))
        if key == "compact_rows":
            apply_ttk_style(self.root, self.c, compact=bool(value))

    def _open_data_folder(self) -> None:
        folder = core.data_dir()
        try:
            folder.mkdir(parents=True, exist_ok=True)
            os.startfile(str(folder))  # type: ignore[attr-defined]
        except OSError as exc:
            messagebox.showerror("Couldn't open data folder", str(exc), parent=self.root)

    def _open_updates_folder(self) -> None:
        folder = updater.updates_dir()
        try:
            folder.mkdir(parents=True, exist_ok=True)
            os.startfile(str(folder))  # type: ignore[attr-defined]
        except OSError as exc:
            messagebox.showerror("Couldn't open update cache", str(exc), parent=self.root)

    def _request_theme(self, theme: str) -> None:
        if theme not in PALETTES or theme == self.theme_name:
            return
        if self.busy or self.updating:
            messagebox.showinfo("Still working", "Finish the current scan or move before switching themes.", parent=self.root)
            return
        self.settings["theme"] = theme
        prefs.set_setting("theme", theme)
        self.theme_name = theme
        pending = getattr(self, "_pending_theme_job", None)
        if pending is not None:
            try:
                self.root.after_cancel(pending)
            except Exception:
                pass
        self._pending_theme_job = self.root.after(20, lambda: self._rebuild_ui("settings"))

    def _rebuild_ui(self, page: str | None = None) -> None:
        self._pending_theme_job = None
        if self._in_maintenance():
            return
        c = palette_for(self.theme_name)
        self.c = c
        path = self.path_var.get() if hasattr(self, "path_var") else str(self.initial_folder)
        search = self.filter_var.get() if hasattr(self, "filter_var") else ""
        group = self.group_mode
        kind = self.kind_filter
        if getattr(self, "_filter_job", None) is not None:
            try:
                self.root.after_cancel(self._filter_job)
            except Exception:
                pass
            self._filter_job = None
        self._cancel_render()
        win = self._changelog_win
        self._changelog_win = None
        self._changelog_text = None
        if win is not None:
            try:
                win.destroy()
            except Exception:
                pass
        for child in list(self.root.winfo_children()):
            child.destroy()
        self.root.configure(bg=c["bg"])
        self.group_mode = group
        self.filter_text = search.strip().lower()
        self.kind_filter = kind
        self._displayed = set()
        self._view = []
        self.rendering = False
        self._render_job = None
        self._restore_ui = {"path": path, "search": search}
        self._apply_theme_styles()
        self._build_ui()
        self._restore_ui = None
        if self.scan_result is not None:
            self.summary_var.set(self._describe_scan(self.scan_result))
        target = page if page in self._pages else "organize"
        self._show_page(target)
        self._apply_saved_update_banner()
        if self.rows and self.scan_result is not None:
            self._render_view(reset_scroll=False)
        else:
            self._update_empty_message()
        self._refresh_undo()
        self._sync_buttons()

