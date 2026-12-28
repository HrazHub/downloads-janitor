"""Full-window maintenance screen shown while a big update is being prepared.

The screen replaces the Aurora workspace whenever the remote switch
(``maintenance.json``) says ``active: true``. It still lets users refresh the
notice, read the changelog, check for updates and install a newer release, and
it returns to the normal workspace automatically once the switch turns off.
"""

from __future__ import annotations

import threading
import time
import tkinter as tk

from . import __version__, maintenance
from .ui_theme import FONT, GradientBar, make_button, set_button_enabled

ACTIVE_INTERVAL_MS = 30_000
IDLE_INTERVAL_MS = 300_000


class MaintenanceMixin:
    def _in_maintenance(self) -> bool:
        return getattr(self, "_maint_frame", None) is not None

    # ---- screen -----------------------------------------------------------

    def _build_maintenance_frame(self) -> None:
        c = self.c
        frame = tk.Frame(self.root, bg=c["bg"])
        self._maint_frame = frame
        GradientBar(frame, c["gradient"], bg=c["bg"], height=6).pack(fill="x")

        center = tk.Frame(frame, bg=c["bg"])
        center.pack(fill="both", expand=True)

        card = tk.Frame(center, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        card.pack(pady=(16, 12), expand=True)
        GradientBar(card, c["gradient"], bg=c["card"], height=4).pack(fill="x")

        body = tk.Frame(card, bg=c["card"])
        body.pack(padx=44, pady=(24, 22))

        brand = tk.Frame(body, bg=c["card"])
        brand.pack()
        logo = tk.Canvas(brand, width=44, height=44, bg=c["card"], highlightthickness=0, bd=0)
        logo.pack(side="left")
        logo.create_oval(1, 1, 43, 43, fill=c["accent"], outline=c["accent"])
        logo.create_text(22, 22, text="DJ", fill=c["accent_fg"], font=(FONT, 13, "bold"))
        blurb = tk.Frame(brand, bg=c["card"])
        blurb.pack(side="left", padx=(12, 0))
        tk.Label(blurb, text="Downloads Janitor", font=(FONT, 11, "bold"), bg=c["card"], fg=c["text"]).pack(
            anchor="w"
        )
        tk.Label(
            blurb,
            text=f"Maintenance notice  \u00b7  v{__version__}",
            font=(FONT, 9),
            bg=c["card"],
            fg=c["muted"],
        ).pack(anchor="w", pady=(1, 0))

        tk.Label(
            body,
            text="\u25cf   UNDER MAINTENANCE",
            font=(FONT, 9, "bold"),
            bg=c["warn_soft"],
            fg=c["warn_text"],
            padx=12,
            pady=5,
        ).pack(pady=(18, 0))

        self._maint_headline_var = tk.StringVar(value=maintenance.DEFAULTS["headline"])
        tk.Label(
            body,
            textvariable=self._maint_headline_var,
            font=(FONT, 24, "bold"),
            bg=c["card"],
            fg=c["text"],
            justify="center",
            wraplength=560,
        ).pack(pady=(14, 0))

        self._maint_message_var = tk.StringVar(value=maintenance.DEFAULTS["message"])
        tk.Label(
            body,
            textvariable=self._maint_message_var,
            font=(FONT, 11),
            bg=c["card"],
            fg=c["muted"],
            justify="center",
            wraplength=560,
        ).pack(pady=(10, 0))

        eta = tk.Frame(body, bg=c["card_alt"], highlightbackground=c["border"], highlightthickness=1)
        eta.pack(pady=(16, 0), ipadx=16, ipady=8)
        tk.Label(
            eta,
            text="EXPECTED RETURN",
            font=(FONT, 8, "bold"),
            bg=c["card_alt"],
            fg=c["muted"],
        ).pack(side="left", padx=(0, 10))
        self._maint_eta_var = tk.StringVar(value=maintenance.DEFAULTS["eta"])
        tk.Label(
            eta,
            textvariable=self._maint_eta_var,
            font=(FONT, 10, "bold"),
            bg=c["card_alt"],
            fg=c["accent_text"],
        ).pack(side="left")

        tk.Frame(body, bg=c["border"], height=1).pack(fill="x", pady=(20, 12))

        self._maint_status_var = tk.StringVar(value="")
        self._maint_bottom = tk.Frame(body, bg=c["card"])
        self._maint_bottom.pack(fill="x")
        tk.Label(
            self._maint_bottom,
            textvariable=self._maint_status_var,
            font=(FONT, 9),
            bg=c["card"],
            fg=c["muted"],
        ).pack()

        actions = tk.Frame(self._maint_bottom, bg=c["card"])
        actions.pack(pady=(10, 0))
        self._maint_check_btn = make_button(
            actions, "Check status now", self._maintenance_manual_check, "secondary", small=True, palette=c
        )
        self._maint_check_btn.pack(side="left", padx=4)
        self._maint_updates_btn = make_button(
            actions, "Check for updates", self._maintenance_check_updates, "ghost", small=True, palette=c
        )
        self._maint_updates_btn.pack(side="left", padx=4)
        self._maint_changelog_btn = make_button(
            actions, "Changelog  \u00b7  F1", lambda: self.show_changelog(), "ghost", small=True, palette=c
        )
        self._maint_changelog_btn.pack(side="left", padx=4)

        # Update offer: hidden until an update is actually available.
        panel = tk.Frame(body, bg=c["update_bg"], highlightbackground=c["update_border"], highlightthickness=1)
        self._maint_update_panel = panel
        inner = tk.Frame(panel, bg=c["update_bg"])
        inner.pack(fill="x", padx=14, pady=10)
        self._maint_update_var = tk.StringVar(value="")
        tk.Label(
            inner,
            textvariable=self._maint_update_var,
            font=(FONT, 9, "bold"),
            bg=c["update_bg"],
            fg=c["update_fg"],
            justify="left",
            wraplength=470,
        ).pack(side="left", fill="x", expand=True)
        self._maint_install_btn = make_button(
            inner, "Install update", self.start_update, "primary", small=True, palette=c
        )
        self._maint_install_btn.pack(side="right")
        self._maint_notes_btn = make_button(
            inner, "What's new", self.show_update_notes, "banner_ghost", small=True, palette=c
        )
        self._maint_notes_btn.pack(side="right", padx=(0, 6))

        self._maint_meta_var = tk.StringVar(value="")
        tk.Label(
            center,
            textvariable=self._maint_meta_var,
            font=(FONT, 9),
            bg=c["bg"],
            fg=c["muted"],
        ).pack(side="bottom", pady=(0, 18))

    def _fill_maintenance(self, status: dict) -> None:
        self._maint_headline_var.set(status.get("headline") or maintenance.DEFAULTS["headline"])
        self._maint_message_var.set(status.get("message") or maintenance.DEFAULTS["message"])
        self._maint_eta_var.set(status.get("eta") or maintenance.DEFAULTS["eta"])
        meta = f"v{__version__}  \u00b7  Your files, settings and undo history are untouched."
        updated = status.get("updated") or ""
        if updated:
            meta += f"  \u00b7  Notice updated {updated}"
        self._maint_meta_var.set(meta)

    def _set_maintenance_checked_now(self) -> None:
        clock = time.strftime("%H:%M")
        self._maint_status_var.set(f"Status checked at {clock}  \u00b7  rechecks automatically")

    # ---- entering / leaving ------------------------------------------------

    def _enter_maintenance(self, status: dict, fresh: bool = False) -> None:
        status = maintenance.parse_status(status)
        if status.get("active") is not True:
            return
        if self.busy or self.updating:
            self._pending_maintenance = status
            return
        self._pending_maintenance = None
        self._maint_status = dict(status)
        if self._maint_frame is None:
            shell = getattr(self, "_shell", None)
            if shell is not None:
                shell.pack_forget()
            self._build_maintenance_frame()
            self._maint_frame.pack(fill="both", expand=True)
            self.root.title(f"Downloads Janitor v{__version__} \u2014 Under maintenance")
            self._fill_maintenance(status)
            if fresh:
                self._set_maintenance_checked_now()
            elif maintenance.check_enabled():
                self._maint_status_var.set("Showing the last notice  \u00b7  refreshing live status\u2026")
            else:
                self._maint_status_var.set("Showing the latest notice")
            self._sync_maintenance_update()
        else:
            self._fill_maintenance(status)
            if fresh:
                self._set_maintenance_checked_now()
            self._sync_maintenance_update()

    def _exit_maintenance(self) -> None:
        frame = getattr(self, "_maint_frame", None)
        if frame is None:
            return
        try:
            frame.destroy()
        except tk.TclError:
            pass
        self._maint_frame = None
        self._maint_status = None
        self._maint_update_panel = None
        shell = getattr(self, "_shell", None)
        if shell is not None:
            shell.pack(fill="both", expand=True)
        self.root.title(f"Downloads Janitor v{__version__}")
        self._apply_saved_update_banner()
        self._style_update_link()
        self._sync_buttons()

    def _maybe_enter_pending_maintenance(self) -> None:
        pending = getattr(self, "_pending_maintenance", None)
        if pending and not self.busy and not self.updating:
            self._pending_maintenance = None
            self._enter_maintenance(pending, fresh=True)
            if self._in_maintenance():
                self._sync_maintenance_controls()

    # ---- update integration ------------------------------------------------

    def _sync_maintenance_controls(self) -> None:
        if not self._in_maintenance():
            return
        idle = not self.updating and not self._maintenance_checking
        set_button_enabled(
            self._maint_check_btn,
            idle,
            "Checking\u2026" if self._maintenance_checking else "Check status now",
        )
        set_button_enabled(self._maint_updates_btn, idle)
        set_button_enabled(self._maint_changelog_btn, not self.updating)

    def _sync_maintenance_update(self) -> None:
        if not self._in_maintenance():
            return
        panel = getattr(self, "_maint_update_panel", None)
        if panel is None:
            return
        if self.update_info is None:
            panel.pack_forget()
        else:
            if self.updating:
                text = self._link_text or "Downloading update\u2026"
            else:
                text = (
                    f"Downloads Janitor v{self.update_info.version} is ready to install "
                    "\u2014 update now and skip the wait."
                )
            self._maint_update_var.set(text)
            idle = not self.updating
            set_button_enabled(self._maint_install_btn, idle)
            set_button_enabled(self._maint_notes_btn, idle)
            if not panel.winfo_ismapped():
                panel.pack(fill="x", pady=(0, 14), before=self._maint_bottom)
        self._sync_maintenance_controls()

    # ---- status checking ---------------------------------------------------

    def _maintenance_manual_check(self) -> None:
        if self._maintenance_checking:
            return
        self._maint_status_var.set("Checking status\u2026")
        self._start_maintenance_check(silent=False)

    def _maintenance_check_updates(self) -> None:
        self.check_updates(silent=False)

    def _start_maintenance_check(self, silent: bool = True) -> None:
        if self._maintenance_checking or not maintenance.check_enabled():
            return
        self._maintenance_checking = True
        if self._in_maintenance():
            self._sync_maintenance_controls()
        threading.Thread(target=self._maintenance_worker, args=(silent,), daemon=True).start()

    def _maintenance_worker(self, silent: bool) -> None:
        try:
            status = maintenance.fetch_status()
        except Exception as exc:  # noqa: BLE001 - MaintenanceError or anything unexpected
            self._post(self._maintenance_done, None, str(exc), silent)
        else:
            self._post(self._maintenance_done, status, None, silent)

    def _maintenance_done(self, status, error: str | None, silent: bool) -> None:
        self._maintenance_checking = False
        if error:
            if self._in_maintenance():
                self._maint_status_var.set("Couldn't refresh the notice \u2014 retrying automatically")
                self._sync_maintenance_controls()
            self._schedule_maintenance(ACTIVE_INTERVAL_MS if self._in_maintenance() else IDLE_INTERVAL_MS)
            return
        maintenance.save_cached(status)
        if status.get("active") is True:
            self._enter_maintenance(status, fresh=True)
            if self._in_maintenance():
                self._sync_maintenance_controls()
            self._schedule_maintenance(ACTIVE_INTERVAL_MS)
        else:
            if self._in_maintenance():
                self._exit_maintenance()
            self._schedule_maintenance(IDLE_INTERVAL_MS)

    def _schedule_maintenance(self, interval_ms: int) -> None:
        if not maintenance.check_enabled():
            return
        job = getattr(self, "_maintenance_job", None)
        if job is not None:
            try:
                self.root.after_cancel(job)
            except Exception:
                pass
        self._maintenance_job = self.root.after(interval_ms, self._maintenance_tick)

    def _maintenance_tick(self) -> None:
        self._maintenance_job = None
        self._start_maintenance_check(silent=True)
