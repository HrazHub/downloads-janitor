"""Visual language for the v2 "Aurora" interface.

Two complete palettes (Daylight and Midnight) share the same keys so the whole
window can be rebuilt on a theme switch. Small custom widgets here keep the
Tkinter styling consistent across pages.
"""

from __future__ import annotations

import sys
import tkinter as tk
from pathlib import Path
from tkinter import ttk

FONT = "Segoe UI"
MONO = "Consolas"

PALETTES: dict[str, dict] = {
    "light": {
        "name": "Daylight",
        "tagline": "Crisp, bright and familiar",
        "bg": "#F3F5FB",
        "sidebar": "#0E1528",
        "sidebar_hover": "#18223C",
        "sidebar_active": "#1E2A4A",
        "sidebar_text": "#CBD5E1",
        "sidebar_muted": "#7C8BA5",
        "sidebar_brand": "#FFFFFF",
        "sidebar_accent": "#A5B4FC",
        "card": "#FFFFFF",
        "card_alt": "#F8FAFC",
        "border": "#E2E8F0",
        "text": "#0F172A",
        "muted": "#64748B",
        "subtle": "#94A3B8",
        "accent": "#4F46E5",
        "accent_hover": "#4338CA",
        "accent_soft": "#EEF2FF",
        "accent_text": "#4338CA",
        "accent_fg": "#FFFFFF",
        "success": "#059669",
        "success_hover": "#047857",
        "success_soft": "#ECFDF5",
        "success_text": "#047857",
        "success_fg": "#FFFFFF",
        "warn": "#D97706",
        "warn_soft": "#FFFBEB",
        "warn_text": "#B45309",
        "danger": "#DC2626",
        "danger_soft": "#FEF2F2",
        "danger_text": "#B91C1C",
        "input_bg": "#F8FAFC",
        "row_select": "#EEF2FF",
        "row_alt": "#FAFBFD",
        "disabled_bg": "#E2E8F0",
        "disabled_fg": "#94A3B8",
        "excluded_fg": "#94A3B8",
        "bar_bg": "#E2E8F0",
        "chip_bg": "#F1F5F9",
        "ok_bg": "#ECFDF5",
        "ok_fg": "#047857",
        "info_bg": "#EEF2FF",
        "info_fg": "#4338CA",
        "update_bg": "#EEF2FF",
        "update_border": "#C7D2FE",
        "update_fg": "#3730A3",
        "toggle_knob": "#FFFFFF",
        "gradient": ("#4F46E5", "#9333EA", "#06B6D4"),
        "cat_colors": ("#4F46E5", "#0EA5E9", "#10B981", "#F59E0B", "#EC4899", "#8B5CF6", "#14B8A6", "#F97316"),
    },
    "midnight": {
        "name": "Midnight",
        "tagline": "Low-glare dark workspace",
        "bg": "#080D1A",
        "sidebar": "#050810",
        "sidebar_hover": "#0F172A",
        "sidebar_active": "#1E1B4B",
        "sidebar_text": "#CBD5E1",
        "sidebar_muted": "#64748B",
        "sidebar_brand": "#F8FAFC",
        "sidebar_accent": "#C4B5FD",
        "card": "#0F172A",
        "card_alt": "#131D33",
        "border": "#1E293B",
        "text": "#E2E8F0",
        "muted": "#94A3B8",
        "subtle": "#64748B",
        "accent": "#6366F1",
        "accent_hover": "#818CF8",
        "accent_soft": "#1E1B4B",
        "accent_text": "#A5B4FC",
        "accent_fg": "#FFFFFF",
        "success": "#059669",
        "success_hover": "#10B981",
        "success_soft": "#062C22",
        "success_text": "#6EE7B7",
        "success_fg": "#FFFFFF",
        "warn": "#F59E0B",
        "warn_soft": "#2A1E08",
        "warn_text": "#FCD34D",
        "danger": "#F87171",
        "danger_soft": "#2A1215",
        "danger_text": "#FCA5A5",
        "input_bg": "#0B1425",
        "row_select": "#1E1B4B",
        "row_alt": "#0D1629",
        "disabled_bg": "#1E293B",
        "disabled_fg": "#475569",
        "excluded_fg": "#475569",
        "bar_bg": "#334155",
        "chip_bg": "#1E293B",
        "ok_bg": "#062C22",
        "ok_fg": "#6EE7B7",
        "info_bg": "#1E1B4B",
        "info_fg": "#C7D2FE",
        "update_bg": "#1E1B4B",
        "update_border": "#3730A3",
        "update_fg": "#E0E7FF",
        "toggle_knob": "#F8FAFC",
        "gradient": ("#818CF8", "#C084FC", "#22D3EE"),
        "cat_colors": ("#818CF8", "#38BDF8", "#34D399", "#FBBF24", "#F472B6", "#A78BFA", "#2DD4BF", "#FB923C"),
    },
}


def palette_for(name: str) -> dict:
    return PALETTES.get(name, PALETTES["light"])


def resource_path(relative: str) -> Path:
    """Find a bundled asset both in development and inside a PyInstaller exe."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / relative
    return Path(__file__).resolve().parent.parent / relative


def default_folder() -> Path:
    downloads = Path.home() / "Downloads"
    return downloads if downloads.is_dir() else Path.home()


def _hex_rgb(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


class GradientBar(tk.Canvas):
    """Thin aurora gradient strip used on cards and in the sidebar."""

    def __init__(self, parent: tk.Misc, colors, *, bg: str, height: int = 4, **kw):
        super().__init__(parent, height=height, bg=bg, highlightthickness=0, bd=0, **kw)
        self._colors = tuple(colors) or ("#4F46E5",)
        self.bind("<Configure>", lambda _e: self._redraw())

    def _redraw(self) -> None:
        self.delete("all")
        width = self.winfo_width()
        height = self.winfo_height()
        if width <= 1 or height <= 1:
            return
        stops = [_hex_rgb(color) for color in self._colors]
        if len(stops) == 1:
            self.create_rectangle(0, 0, width, height, fill=self._colors[0], outline="")
            return
        step = 3
        for x in range(0, width, step):
            t = (x / max(1, width - 1)) * (len(stops) - 1)
            index = min(int(t), len(stops) - 2)
            fraction = t - index
            left, right = stops[index], stops[index + 1]
            rgb = [round(left[i] + (right[i] - left[i]) * fraction) for i in range(3)]
            color = "#%02x%02x%02x" % tuple(rgb)
            self.create_rectangle(x, 0, min(width, x + step), height, fill=color, outline="")


class Toggle(tk.Canvas):
    """Small pill switch used on the Settings page."""

    def __init__(self, parent: tk.Misc, value: bool, command, palette: dict):
        super().__init__(
            parent,
            width=48,
            height=26,
            bg=palette["card"],
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self._value = bool(value)
        self._command = command
        self._palette = palette
        self._enabled = True
        self.bind("<Button-1>", self._click)
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        palette = self._palette
        if not self._enabled:
            track = palette["disabled_bg"]
        else:
            track = palette["accent"] if self._value else palette["bar_bg"]
        self.create_oval(2, 3, 22, 23, fill=track, outline=track)
        self.create_oval(26, 3, 46, 23, fill=track, outline=track)
        self.create_rectangle(12, 3, 36, 23, fill=track, outline=track)
        knob_x = 26 if self._value else 3
        knob = palette["toggle_knob"] if self._enabled else palette["disabled_fg"]
        self.create_oval(knob_x, 4, knob_x + 18, 22, fill=knob, outline=knob)

    def _click(self, _event=None) -> None:
        if not self._enabled:
            return
        self._value = not self._value
        self._draw()
        self._command(self._value)

    def set_value(self, value: bool) -> None:
        self._value = bool(value)
        self._draw()

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        self.configure(cursor="hand2" if self._enabled else "arrow")
        self._draw()


def button_colors(kind: str, c: dict) -> tuple[str, str, str, str, str]:
    """(background, foreground, active background, active foreground, border)."""
    if kind == "primary":
        return c["accent"], c["accent_fg"], c["accent_hover"], c["accent_fg"], c["accent"]
    if kind == "success":
        return c["success"], c["success_fg"], c["success_hover"], c["success_fg"], c["success"]
    if kind == "danger":
        return c["card"], c["danger_text"], c["danger_soft"], c["danger_text"], c["border"]
    if kind == "ghost":
        return c["card"], c["accent_text"], c["accent_soft"], c["accent_text"], c["card"]
    if kind == "soft":
        return c["accent_soft"], c["accent_text"], c["accent_soft"], c["accent_text"], c["accent_soft"]
    if kind == "banner_ghost":
        return c["update_bg"], c["update_fg"], c["card"], c["update_fg"], c["update_bg"]
    return c["card"], c["text"], c["card_alt"], c["text"], c["border"]


class FlatButton(tk.Frame):
    """Small theme-aware button: a 1px border frame around a flat label.

    Native ``tk.Button`` ignores border/highlight colours on Windows, so this
    keeps the palette crisp in both Daylight and Midnight and gives us hover
    states without relying on platform chrome. It exposes ``invoke()`` and
    ``cget("state")`` so it behaves like a button for keyboard and tests.
    """

    def __init__(
        self,
        parent: tk.Misc,
        text: str,
        command,
        kind: str = "secondary",
        small: bool = False,
        palette: dict | None = None,
        **kw,
    ) -> None:
        self._text = text
        self._command = command
        self._kind = kind
        self._palette = palette or PALETTES["light"]
        self._small = small
        self._enabled = True
        self._hover = False
        self._focused = False
        self._inset = 1
        self._padx = (10 if small else 16) - self._inset
        self._pady = (4 if small else 8) - self._inset
        border = button_colors(kind, self._palette)[4]
        super().__init__(
            parent,
            bg=border,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
            takefocus=1,
            **kw,
        )
        weight = "bold" if kind in ("primary", "success") else "normal"
        bg, fg, _abg, _afg, _border = button_colors(kind, self._palette)
        self._label = tk.Label(
            self,
            text=text,
            font=(FONT, 9 if small else 10, weight),
            bg=bg,
            fg=fg,
            padx=self._padx,
            pady=self._pady,
            cursor="hand2",
            anchor="center",
        )
        self._label.pack(fill="both", expand=True, padx=self._inset, pady=self._inset)
        for widget in (self, self._label):
            widget.bind("<Button-1>", self._click)
            widget.bind("<Enter>", self._enter)
            widget.bind("<Leave>", self._leave)
        self.bind("<Return>", self._click)
        self.bind("<space>", self._click)
        self.bind("<FocusIn>", self._focus_in)
        self.bind("<FocusOut>", self._focus_out)

    def _draw(self) -> None:
        c = self._palette
        _bg, _fg, abg, afg, border = button_colors(self._kind, c)
        if not self._enabled:
            outer = border if self._kind in ("secondary", "danger") else c["disabled_bg"]
            self.configure(bg=outer, cursor="arrow")
            self._label.configure(bg=c["disabled_bg"], fg=c["disabled_fg"], cursor="arrow")
            return
        if self._hover:
            label_bg, label_fg = abg, afg
        else:
            label_bg, label_fg = _bg, _fg
        outer = c["accent"] if (self._focused and self._kind in ("secondary", "danger")) else border
        self.configure(bg=outer, cursor="hand2")
        self._label.configure(bg=label_bg, fg=label_fg, cursor="hand2", text=self._text)

    def _click(self, _event=None):
        if self._enabled:
            return self._command()
        return None

    def _enter(self, _event=None) -> None:
        if self._enabled:
            self._hover = True
            self._draw()

    def _leave(self, _event=None) -> None:
        self._hover = False
        self._draw()

    def _focus_in(self, _event=None) -> None:
        self._focused = True
        self._draw()

    def _focus_out(self, _event=None) -> None:
        self._focused = False
        self._draw()

    def invoke(self):
        return self._click()

    def set_enabled(self, enabled: bool, text: str | None = None) -> None:
        if text is not None:
            self._text = text
        self._enabled = bool(enabled)
        if not self._enabled:
            self._hover = False
        self._draw()

    def set_active(self, active: bool) -> None:
        self._kind = "primary" if active else "secondary"
        self._hover = False
        self._draw()

    def cget(self, key: str):
        if key == "state":
            return "normal" if self._enabled else "disabled"
        if key == "text":
            return self._text
        if key == "kind":
            return self._kind
        return super().cget(key)

    def configure(self, cnf=None, **kw):
        text = kw.pop("text", None)
        state = kw.pop("state", None)
        if isinstance(cnf, dict):
            text = cnf.pop("text", text)
            state = cnf.pop("state", state)
        if text is not None or state is not None:
            self.set_enabled(self._enabled if state is None else state == "normal", text)
        if cnf or kw:
            return super().configure(cnf, **kw)
        return None

    config = configure


def make_button(
    parent: tk.Misc,
    text: str,
    command,
    kind: str = "secondary",
    small: bool = False,
    *,
    palette: dict | None = None,
    **kw,
) -> FlatButton:
    return FlatButton(parent, text, command, kind, small, palette, **kw)


def set_button_enabled(btn: FlatButton, enabled: bool, text: str | None = None) -> None:
    btn.set_enabled(enabled, text)


def apply_segment_style(btn: FlatButton, active: bool) -> None:
    """Restyle a pill/segment button as selected (primary) or unselected (secondary)."""
    btn.set_active(active)


def apply_ttk_style(root: tk.Misc, c: dict, compact: bool = False) -> None:
    """Configure the ttk Treeview and scrollbar styles for the active palette."""
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    style.configure(
        "Janitor.Treeview",
        background=c["card"],
        fieldbackground=c["card"],
        foreground=c["text"],
        rowheight=30 if compact else 36,
        borderwidth=0,
        font=(FONT, 10),
    )
    style.configure(
        "Janitor.Treeview.Heading",
        background=c["card_alt"],
        foreground=c["muted"],
        font=(FONT, 9, "bold"),
        relief="flat",
        borderwidth=0,
        padding=(8, 8),
    )
    style.map(
        "Janitor.Treeview",
        background=[("selected", c["row_select"])],
        foreground=[("selected", c["text"])],
    )
    style.map("Janitor.Treeview.Heading", background=[("active", c["border"])])
    style.layout("Janitor.Treeview", [("Janitor.Treeview.treearea", {"sticky": "nswe"})])
    style.configure(
        "Janitor.Vertical.TScrollbar",
        troughcolor=c["card"],
        background=c["border"],
        bordercolor=c["card"],
        arrowcolor=c["muted"],
        lightcolor=c["card"],
        darkcolor=c["card"],
        relief="flat",
    )
    style.map("Janitor.Vertical.TScrollbar", background=[("active", c["subtle"])])
    style.configure(
        "Janitor.Horizontal.TScrollbar",
        troughcolor=c["card"],
        background=c["border"],
        bordercolor=c["card"],
        arrowcolor=c["muted"],
        lightcolor=c["card"],
        darkcolor=c["card"],
        relief="flat",
    )
    style.map("Janitor.Horizontal.TScrollbar", background=[("active", c["subtle"])])


def make_scrollbar(parent: tk.Misc, command) -> ttk.Scrollbar:
    return ttk.Scrollbar(parent, orient="vertical", command=command, style="Janitor.Vertical.TScrollbar")


def make_hscrollbar(parent: tk.Misc, command) -> ttk.Scrollbar:
    return ttk.Scrollbar(parent, orient="horizontal", command=command, style="Janitor.Horizontal.TScrollbar")
