"""
FrameDoom desktop GUI - the clickable app behind the desktop icon.

Why Tkinter: it ships with Python, adds ZERO extra dependency, and has a tiny
footprint. That keeps FrameDoom true to rule #1 (the tool must not hurt the
performance it measures). A full Qt/Electron shell would be heavier than the
game telemetry we read.

The GUI is a thin shell over the SAME engine the CLI uses (framedoom.core):
  - Tab 1  Live Monitor : background thread polls HardwareMonitor, the UI
                          refreshes on Tk's event loop via .after(), and every
                          few seconds we run analyze() and show the diagnosis.
  - Tab 2  Settings Planner : the goal-based planner. Enter game + GPU + target
                          FPS, get the closest quality-preserving settings.

No terminal needed: double-click the desktop icon -> this window opens.
"""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from collections import deque
from tkinter import ttk

from ..core import HardwareMonitor, analyze, plan
from ..core.planner import GPU_SCORES

# --- palette (dark, easy on the eyes while gaming) -------------------------
BG = "#15171c"
PANEL = "#1e2127"
FG = "#e6e8ee"
MUTED = "#8b90a0"
ACCENT = "#5b8cff"
GOOD = "#49c17a"
WARN = "#e0a94a"
BAD = "#e0564a"

_SEV_COLOR = {"high": BAD, "medium": WARN, "low": MUTED}
_BOTTLENECK_COLOR = {
    "Balanced / healthy": GOOD,
    "VRAM-limited": BAD,
    "GPU-bound": WARN,
    "CPU-bound": WARN,
    "Thermal-throttling": BAD,
}


class FrameDoomApp:
    """Main application window."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("FrameDoom - PC Performance Doctor")
        self.root.geometry("760x620")
        self.root.configure(bg=BG)
        self.root.minsize(680, 560)

        # monitor state
        self._mon: HardwareMonitor | None = None
        self._monitoring = False
        self._thread: threading.Thread | None = None
        self._stop_evt = threading.Event()
        self._sample_q: queue.Queue = queue.Queue()
        self._window: deque = deque(maxlen=8)

        self._build_style()
        self._build_ui()

    # --- styling -----------------------------------------------------------
    def _build_style(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", background=PANEL, foreground=MUTED,
                        padding=(16, 8), font=("Segoe UI", 10, "bold"))
        style.map("TNotebook.Tab",
                  background=[("selected", BG)],
                  foreground=[("selected", FG)])
        style.configure("TFrame", background=BG)
        style.configure("Panel.TFrame", background=PANEL)
        style.configure("TLabel", background=BG, foreground=FG,
                        font=("Segoe UI", 10))
        style.configure("Muted.TLabel", background=BG, foreground=MUTED,
                        font=("Segoe UI", 9))
        style.configure("Head.TLabel", background=BG, foreground=FG,
                        font=("Segoe UI", 15, "bold"))
        style.configure("TButton", font=("Segoe UI", 10, "bold"), padding=8)
        style.configure("Treeview", background=PANEL, fieldbackground=PANEL,
                        foreground=FG, rowheight=24, font=("Consolas", 9))
        style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"))

    # --- layout ------------------------------------------------------------
    def _build_ui(self) -> None:
        header = ttk.Frame(self.root)
        header.pack(fill="x", padx=16, pady=(14, 6))
        ttk.Label(header, text="FrameDoom", style="Head.TLabel").pack(side="left")
        ttk.Label(header, text="  AI performance doctor for gamers",
                  style="Muted.TLabel").pack(side="left", pady=(6, 0))

        nb = ttk.Notebook(self.root)
        nb.pack(fill="both", expand=True, padx=12, pady=8)
        self._build_monitor_tab(nb)
        self._build_planner_tab(nb)

        self.statusbar = ttk.Label(self.root, text="Ready.", style="Muted.TLabel")
        self.statusbar.pack(fill="x", padx=16, pady=(0, 8))

    # --- Tab 1: live monitor ----------------------------------------------
    def _build_monitor_tab(self, nb: ttk.Notebook) -> None:
        tab = ttk.Frame(nb)
        nb.add(tab, text="  Live Monitor  ")

        top = ttk.Frame(tab)
        top.pack(fill="x", padx=12, pady=12)
        self.btn_toggle = ttk.Button(top, text="Start monitoring",
                                     command=self._toggle_monitor)
        self.btn_toggle.pack(side="left")
        self.gpu_label = ttk.Label(top, text="GPU: detecting...",
                                   style="Muted.TLabel")
        self.gpu_label.pack(side="left", padx=14)

        # live metric tiles
        tiles = ttk.Frame(tab)
        tiles.pack(fill="x", padx=12, pady=6)
        self._metric_vars = {}
        for i, (key, title) in enumerate([
            ("cpu", "CPU"), ("gpu", "GPU"), ("vram", "VRAM"), ("temp", "GPU TEMP"),
        ]):
            cell = tk.Frame(tiles, bg=PANEL, padx=14, pady=12)
            cell.grid(row=0, column=i, sticky="nsew", padx=5)
            tiles.columnconfigure(i, weight=1)
            tk.Label(cell, text=title, bg=PANEL, fg=MUTED,
                     font=("Segoe UI", 8, "bold")).pack(anchor="w")
            var = tk.StringVar(value="--")
            tk.Label(cell, textvariable=var, bg=PANEL, fg=FG,
                     font=("Segoe UI", 20, "bold")).pack(anchor="w")
            self._metric_vars[key] = var

        # diagnosis panel
        diag = tk.Frame(tab, bg=PANEL)
        diag.pack(fill="both", expand=True, padx=12, pady=12)
        self.diag_title = tk.Label(diag, text="Press Start to begin.",
                                   bg=PANEL, fg=FG,
                                   font=("Segoe UI", 13, "bold"), anchor="w")
        self.diag_title.pack(fill="x", padx=14, pady=(14, 2))
        self.diag_summary = tk.Label(diag, text="", bg=PANEL, fg=MUTED,
                                     font=("Segoe UI", 10), anchor="w",
                                     justify="left", wraplength=680)
        self.diag_summary.pack(fill="x", padx=14, pady=(0, 8))
        self.diag_fixes = tk.Text(diag, bg=PANEL, fg=FG, bd=0, height=10,
                                  font=("Segoe UI", 10), wrap="word",
                                  highlightthickness=0, padx=14)
        self.diag_fixes.pack(fill="both", expand=True, pady=(0, 12))
        self.diag_fixes.configure(state="disabled")

    # --- Tab 2: planner ----------------------------------------------------
    def _build_planner_tab(self, nb: ttk.Notebook) -> None:
        tab = ttk.Frame(nb)
        nb.add(tab, text="  Settings Planner  ")

        form = ttk.Frame(tab)
        form.pack(fill="x", padx=16, pady=14)

        ttk.Label(form, text="I want to play...").grid(
            row=0, column=0, sticky="w", pady=4)
        self.in_game = ttk.Entry(form, width=26)
        self.in_game.insert(0, "GTA 6")
        self.in_game.grid(row=0, column=1, sticky="w", padx=8)

        ttk.Label(form, text="My GPU").grid(row=0, column=2, sticky="w", padx=(16, 0))
        gpu_values = sorted({k.upper() for k in GPU_SCORES})
        self.in_gpu = ttk.Combobox(form, width=16, values=gpu_values)
        self.in_gpu.set("RTX 5060")
        self.in_gpu.grid(row=0, column=3, sticky="w", padx=8)

        ttk.Label(form, text="Target FPS").grid(row=1, column=0, sticky="w", pady=4)
        self.in_fps = ttk.Spinbox(form, from_=30, to=360, width=8, increment=5)
        self.in_fps.set(60)
        self.in_fps.grid(row=1, column=1, sticky="w", padx=8)

        ttk.Label(form, text="Resolution").grid(
            row=1, column=2, sticky="w", padx=(16, 0))
        self.in_res = ttk.Combobox(form, width=14,
                                   values=["1080p", "1440p", "4k"])
        self.in_res.set("1080p")
        self.in_res.grid(row=1, column=3, sticky="w", padx=8)

        ttk.Label(form, text="Prioritise").grid(row=2, column=0, sticky="w", pady=4)
        self.in_prio = ttk.Combobox(form, width=14, values=["quality", "fps"])
        self.in_prio.set("quality")
        self.in_prio.grid(row=2, column=1, sticky="w", padx=8)

        ttk.Button(form, text="Plan my settings",
                   command=self._run_plan).grid(row=2, column=3, sticky="e", padx=8)

        # recommendation banner
        self.plan_rec = tk.Label(tab, text="", bg=PANEL, fg=FG, anchor="w",
                                 justify="left", wraplength=700,
                                 font=("Segoe UI", 11), padx=14, pady=12)
        self.plan_rec.pack(fill="x", padx=16, pady=6)

        # full options table
        cols = ("preset", "fps", "quality", "vram", "fits")
        self.plan_table = ttk.Treeview(tab, columns=cols, show="headings", height=8)
        for c, w, txt in [
            ("preset", 240, "Preset"), ("fps", 70, "Exp. FPS"),
            ("quality", 70, "Quality"), ("vram", 90, "VRAM need"),
            ("fits", 80, "Fits VRAM"),
        ]:
            self.plan_table.heading(c, text=txt)
            self.plan_table.column(c, width=w,
                                   anchor="center" if c != "preset" else "w")
        self.plan_table.pack(fill="both", expand=True, padx=16, pady=(6, 10))
        self.plan_table.tag_configure("rec", background="#26304a")
        self.plan_table.tag_configure("over", foreground=BAD)

    # --- monitor control ---------------------------------------------------
    def _toggle_monitor(self) -> None:
        if self._monitoring:
            self._stop_monitor()
        else:
            self._start_monitor()

    def _start_monitor(self) -> None:
        self._mon = HardwareMonitor()
        name = getattr(self._mon, "_gpu_name", None)
        self.gpu_label.config(
            text=f"GPU: {name}" if self._mon.has_gpu
            else "GPU: none detected (CPU/RAM only)")
        self._monitoring = True
        self._stop_evt.clear()
        self._window.clear()
        self.btn_toggle.config(text="Stop monitoring")
        self.statusbar.config(text="Monitoring live... readings update every second.")

        self._thread = threading.Thread(target=self._poll_loop, daemon=True)
        self._thread.start()
        self.root.after(200, self._drain_samples)

    def _stop_monitor(self) -> None:
        self._monitoring = False
        self._stop_evt.set()
        self.btn_toggle.config(text="Start monitoring")
        self.statusbar.config(text="Stopped.")
        if self._mon is not None:
            self._mon.close()
            self._mon = None

    def _poll_loop(self) -> None:
        """Runs off the UI thread. Pushes samples onto a queue."""
        while not self._stop_evt.is_set() and self._mon is not None:
            try:
                self._sample_q.put(self._mon.sample())
            except Exception:
                pass
            self._stop_evt.wait(1.0)

    def _drain_samples(self) -> None:
        """Runs on the UI thread: consume queued samples, refresh widgets."""
        if not self._monitoring:
            return
        latest = None
        while True:
            try:
                latest = self._sample_q.get_nowait()
            except queue.Empty:
                break
            self._window.append(latest)

        if latest is not None:
            self._update_tiles(latest)
            if len(self._window) >= self._window.maxlen:
                self._update_diagnosis(analyze(list(self._window)))

        self.root.after(300, self._drain_samples)

    def _update_tiles(self, s) -> None:
        self._metric_vars["cpu"].set(f"{s.cpu_pct:.0f}%")
        self._metric_vars["gpu"].set(
            f"{s.gpu_util_pct:.0f}%" if s.gpu_util_pct is not None else "n/a")
        self._metric_vars["vram"].set(
            f"{s.vram_pct:.0f}%" if s.vram_pct is not None else "n/a")
        self._metric_vars["temp"].set(
            f"{s.gpu_temp_c:.0f}\u00b0C" if s.gpu_temp_c is not None else "n/a")

    def _update_diagnosis(self, d) -> None:
        color = _BOTTLENECK_COLOR.get(d.bottleneck.value, FG)
        self.diag_title.config(
            text=f"{d.bottleneck.value}   ({d.confidence*100:.0f}% confidence)",
            fg=color)
        self.diag_summary.config(text=d.summary)

        self.diag_fixes.configure(state="normal")
        self.diag_fixes.delete("1.0", "end")
        if d.fixes:
            for i, fix in enumerate(d.fixes, 1):
                self.diag_fixes.insert("end", f"{i}. {fix.title}\n",
                                       (f"sev_{fix.severity}",))
                self.diag_fixes.insert("end", f"     why: {fix.reason}\n", ("muted",))
                self.diag_fixes.insert("end", f"     effect: {fix.impact}\n\n",
                                       ("muted",))
        else:
            self.diag_fixes.insert("end", "No action needed. System looks healthy.\n")
        for sev, col in _SEV_COLOR.items():
            self.diag_fixes.tag_configure(f"sev_{sev}", foreground=col,
                                          font=("Segoe UI", 10, "bold"))
        self.diag_fixes.tag_configure("muted", foreground=MUTED)
        self.diag_fixes.configure(state="disabled")

    # --- planner action ----------------------------------------------------
    def _run_plan(self) -> None:
        game = self.in_game.get().strip() or "default"
        gpu = self.in_gpu.get().strip()
        try:
            fps = int(self.in_fps.get())
        except ValueError:
            fps = 60
        res = self.in_res.get().strip() or "1080p"
        prio = self.in_prio.get().strip() or "quality"

        pl = plan(game=game, gpu=gpu, resolution=res,
                  target_fps=fps, prioritize=prio)

        self.plan_rec.config(text=pl.summary)
        for row in self.plan_table.get_children():
            self.plan_table.delete(row)

        rec_name = pl.recommended.preset if pl.recommended else None
        for o in pl.all_options:
            tags = []
            if o.preset == rec_name:
                tags.append("rec")
            if not o.vram_ok:
                tags.append("over")
            self.plan_table.insert(
                "", "end",
                values=(o.preset, f"~{o.expected_fps}", f"{o.quality_score}%",
                        f"{o.vram_needed_gb} GB",
                        "yes" if o.vram_ok else "NO"),
                tags=tuple(tags))
        self.statusbar.config(
            text="Plan ready. Highlighted row = recommended. "
                 "Verify live in the Monitor tab while playing.")

    # --- shutdown ----------------------------------------------------------
    def on_close(self) -> None:
        self._stop_evt.set()
        if self._mon is not None:
            self._mon.close()
        self.root.destroy()


def main() -> int:
    """Entry point for the GUI (desktop icon + `framedoom-gui` console script)."""
    root = tk.Tk()
    app = FrameDoomApp(root)
    root.protocol("WM_DELETE_WINDOW", app.on_close)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
