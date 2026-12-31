"""Tkinter GUI for battery charge-limit control."""

from __future__ import annotations

import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import messagebox, ttk

from . import __version__, backend
from .backend import BatteryError

APP_NAME = "Battery Health Keeper"
DEVELOPER = "Mihaly Nyilas"
REPO_URL = "https://github.com/dabzse/battery-health-keeper-python"
CONTACT_EMAIL = "dr.dabzse@gmail.com"


def _icon_path() -> Path | None:
    base = Path(sys._MEIPASS) if getattr(sys, "frozen", False) \
        else Path(__file__).resolve().parents[1]
    p = base / "assets" / "icon.png"
    return p if p.exists() else None


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(APP_NAME)
        icon = _icon_path()
        if icon is not None:
            self.iconphoto(True, tk.PhotoImage(file=str(icon)))
        self.resizable(False, False)
        self._supports_threshold = False
        self._supports_behaviour = False

        self._build_widgets()
        self.refresh_status(sync_controls=True)
        # keep status fresh while the window is open
        self.after(5000, self._poll_status)

    # UI

    def _build_widgets(self) -> None:
        pad = {"padx": 12, "pady": 4}

        self.status_var = tk.StringVar(value="reading battery status...")
        tk.Label(
            self,
            textvariable=self.status_var,
            justify="left",
            anchor="w",
            font=("monospace", 10)
        ).pack(fill="x", **pad)

        self.enabled_var = tk.BooleanVar(value=True)
        self.enabled_check = tk.Checkbutton(
            self, text="Allow charging (uncheck to inhibit charging)",
            variable=self.enabled_var)
        self.enabled_check.pack(anchor="w", **pad)

        limit_frame = ttk.LabelFrame(self, text="Max charge %")
        limit_frame.pack(fill="x", **pad)

        self.slider = tk.Scale(
            limit_frame, from_=backend.MIN_LIMIT, to=backend.MAX_LIMIT,
            orient="horizontal", showvalue=False,
            command=self._slider_changed)
        self.slider.pack(fill="x", padx=8, pady=(8, 0))

        entry_row = tk.Frame(limit_frame)
        entry_row.pack(fill="x", padx=8, pady=8)
        tk.Label(
            entry_row,
            text="Limit:"
        ).pack(side="left")
        self.entry_var = tk.StringVar(value=str(backend.DEFAULT_LIMIT))
        self.entry = tk.Entry(
            entry_row,
            textvariable=self.entry_var,
            width=5,
            justify="center"
        )
        self.entry.pack(side="left", padx=6)
        self.entry.bind("<Return>", lambda _e: self._entry_changed())
        self.entry.bind("<FocusOut>", lambda _e: self._entry_changed())
        tk.Label(
            entry_row,
            text=f"({backend.MIN_LIMIT}-{backend.MAX_LIMIT}, default {backend.DEFAULT_LIMIT})"
        ).pack(side="left", padx=6)

        btn_row = tk.Frame(self)
        btn_row.pack(fill="x", padx=12, pady=(4, 12))
        tk.Button(
            btn_row,
            text="About",
            command=self._show_about,
            width=12
        ).pack(side="left")
        self.apply_btn = tk.Button(
            btn_row,
            text="Apply",
            command=self._apply,
            width=12
        )
        self.apply_btn.pack(side="right")
        self.apply_btn.config(state="disabled")

    # helpers

    def _slider_changed(self, value: str) -> None:
        pct = int(float(value))
        self.entry_var.set(str(pct))

    def _entry_changed(self) -> None:
        try:
            pct = int(self.entry_var.get())
        except ValueError:
            return
        pct = max(backend.MIN_LIMIT, min(backend.MAX_LIMIT, pct))
        self.slider.set(pct)
        self.entry_var.set(str(pct))

    @staticmethod
    def _format_status(st: backend.BatteryStatus) -> str:
        cap = st.capacity if st.capacity is not None else "?"
        lines = [f"Battery {st.name}: {cap}% — {st.status or 'unknown'}"]
        if st.cycle_count is not None:
            lines.append(f"Cycles: {st.cycle_count}")
        if st.ac_online is not None:
            ac = "connected" if st.ac_online else "disconnected"
            lines.append(f"AC power: {ac}")
        if not st.supports_limit:
            lines.append("(charge limit not supported by this battery driver)")
        return "\n".join(lines)

    def _set_controls_state(self, threshold: bool, behaviour: bool) -> None:
        self._supports_threshold = threshold
        self._supports_behaviour = behaviour
        thresh_state = "normal" if threshold else "disabled"
        self.slider.config(state=thresh_state)
        self.entry.config(state=thresh_state)
        self.enabled_check.config(state="normal" if behaviour else "disabled")
        self.apply_btn.config(state="normal" if (threshold or behaviour) else "disabled")

    def _sync_controls(self, st: backend.BatteryStatus) -> None:
        if st.limit is not None:
            self.slider.set(st.limit)
            self.entry_var.set(str(st.limit))
        if self._supports_behaviour:
            self.enabled_var.set(st.limit_enabled)

    def refresh_status(self, sync_controls: bool = True) -> None:
        """Read sysfs and update widgets. Safe to call from main thread."""
        try:
            st = backend.status()
        except BatteryError as e:
            self.status_var.set(f"error: {e}")
            self._set_controls_state(threshold=False, behaviour=False)
            return

        self.status_var.set(self._format_status(st))
        self._set_controls_state(
            threshold=bool(st.threshold_attrs),
            behaviour=bool(st.behaviour_attrs),
        )
        if sync_controls:
            self._sync_controls(st)

    def _poll_status(self) -> None:
        self.refresh_status(sync_controls=False)
        self.after(5000, self._poll_status)

    def _show_about(self) -> None:
        dlg = tk.Toplevel(self)
        dlg.title("About")
        dlg.resizable(False, False)
        dlg.transient(self)

        rows = [
            ("Name", f"{APP_NAME} v{__version__}"),
            ("Developer", DEVELOPER),
            ("Repo", REPO_URL),
            ("Contact", CONTACT_EMAIL),
        ]
        for i, (label, value) in enumerate(rows):
            tk.Label(
                dlg,
                text=label + ":",
                anchor="e",
                font=("TkDefaultFont", 10, "bold")
            ).grid(
                row=i, column=0, padx=(14, 6), pady=6, sticky="e")
            is_link = label in ("Repo", "Contact")
            val_label = tk.Label(
                dlg,
                text=value,
                anchor="w",
                fg="#0550ae" if is_link else "black",
                cursor="hand2" if is_link else "",
                font=("TkDefaultFont", 10, "underline" if is_link else "normal")
            )
            val_label.grid(row=i, column=1, padx=(0, 14), pady=6, sticky="w")
            if is_link:
                url = REPO_URL if label == "Repo" else f"mailto:{CONTACT_EMAIL}"
                val_label.bind("<Button-1>", lambda _e, u=url: webbrowser.open(u))

        tk.Button(
            dlg,
            text="Close",
            command=dlg.destroy
        ).grid(
            row=len(rows), column=0, columnspan=2, pady=(4, 12))

    def _apply(self) -> None:
        limit_pct: int | None = None
        if self._supports_threshold:
            try:
                limit_pct = int(self.entry_var.get())
            except ValueError:
                messagebox.showerror(
                    "Invalid value",
                    f"Enter a number between {backend.MIN_LIMIT} and {backend.MAX_LIMIT}."
                )
                return
        enabled: bool | None = self.enabled_var.get() if self._supports_behaviour else None
        if limit_pct is None and enabled is None:
            return
        self.apply_btn.config(state="disabled", text="Applying...")

        def worker() -> None:
            try:
                backend.apply(limit_pct, enabled)  # single pkexec prompt
            except BatteryError as e:
                self.after(0, lambda err=str(e): messagebox.showerror("Error", err))
            finally:
                self.after(0, self._done_apply)

        threading.Thread(target=worker, daemon=True).start()

    def _done_apply(self) -> None:
        self.apply_btn.config(text="Apply")
        self.refresh_status(sync_controls=True)


def main() -> int:
    app = App()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
