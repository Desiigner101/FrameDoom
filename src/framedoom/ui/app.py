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
from ..core.fps import FpsReader
from ..core.planner import GPU_SCORES
from ..ml.logger import SessionLogger

# --- palette (modern dark, layered depth, easy on the eyes while gaming) ----
BG = "#0d0f14"          # app background (deepest)
PANEL = "#161922"       # cards / tiles
PANEL_HI = "#1e222d"    # raised elements (headers, hover)
STROKE = "#262b38"      # subtle borders between layers
FG = "#eef1f7"          # primary text
MUTED = "#7d8498"       # secondary text
FAINT = "#4b5264"       # tertiary / track color
ACCENT = "#6c8cff"      # brand accent (indigo)
ACCENT2 = "#b76cff"     # secondary accent (violet) for the gradient feel
GOOD = "#3ddc84"        # healthy / green
WARN = "#f4b740"        # caution / amber
BAD = "#ff5d55"         # critical / red

def _lerp(c1: str, c2: str, t: float) -> str:
    """Blend two #rrggbb colors; t=0 -> c1, t=1 -> c2."""
    a = tuple(int(c1[i:i + 2], 16) for i in (1, 3, 5))
    b = tuple(int(c2[i:i + 2], 16) for i in (1, 3, 5))
    r, g, bl = (round(a[i] + (b[i] - a[i]) * t) for i in range(3))
    return f"#{r:02x}{g:02x}{bl:02x}"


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
        self.root.geometry("820x680")
        self.root.configure(bg=BG)
        self.root.minsize(720, 600)

        # monitor state
        self._mon: HardwareMonitor | None = None
        self._monitoring = False
        self._thread: threading.Thread | None = None
        self._stop_evt = threading.Event()
        self._sample_q: queue.Queue = queue.Queue()
        self._window: deque = deque(maxlen=8)

        # optional live FPS (PresentMon). None until/unless it's available.
        self._fps_reader = None
        self._fps: float | None = None

        # F5 overlay (mini always-on-top HUD) state
        self._overlay: tk.Toplevel | None = None
        self._last_sample = None
        self._last_diag = None

        # ML telemetry logger (local only) - builds the real training dataset
        self._logger = None
        self._log_enabled = True

        self._build_style()
        self._build_ui()

        # F5 toggles the mini diagnostics overlay. bind_all so it fires no
        # matter which FrameDoom widget currently has keyboard focus (the main
        # window, a tab, an entry, or the overlay itself). A guard flag stops a
        # single key press from toggling twice when more than one binding fires.
        self._f5_guard = False
        self.root.bind_all("<F5>", self._on_f5)
        self.root.bind_all("<KeyPress-F5>", self._on_f5)

    # --- styling -----------------------------------------------------------
    def _build_style(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        # Notebook: flat, borderless, pill-ish tabs
        style.configure("TNotebook", background=BG, borderwidth=0,
                        tabmargins=(8, 4, 8, 0))
        style.configure("TNotebook.Tab", background=BG, foreground=MUTED,
                        padding=(22, 11), font=("Segoe UI Semibold", 10),
                        borderwidth=0)
        style.map("TNotebook.Tab",
                  background=[("selected", PANEL_HI)],
                  foreground=[("selected", FG), ("active", FG)],
                  expand=[("selected", (0, 0, 0, 0))])

        style.configure("TFrame", background=BG)
        style.configure("Panel.TFrame", background=PANEL)
        style.configure("TLabel", background=BG, foreground=FG,
                        font=("Segoe UI", 10))
        style.configure("Muted.TLabel", background=BG, foreground=MUTED,
                        font=("Segoe UI", 9))
        style.configure("Head.TLabel", background=BG, foreground=FG,
                        font=("Segoe UI", 20, "bold"))
        style.configure("Sub.TLabel", background=BG, foreground=MUTED,
                        font=("Segoe UI", 9))

        # Accent (primary) button
        style.configure("Accent.TButton", font=("Segoe UI Semibold", 10),
                        padding=(18, 10), background=ACCENT, foreground="#0d0f14",
                        borderwidth=0, focuscolor=ACCENT)
        style.map("Accent.TButton",
                  background=[("active", "#8aa2ff"), ("pressed", "#5577ee")],
                  foreground=[("active", "#0d0f14")])

        # Ghost (secondary) button
        style.configure("Ghost.TButton", font=("Segoe UI", 9),
                        padding=(12, 7), background=PANEL, foreground=MUTED,
                        borderwidth=0, focuscolor=PANEL)
        style.map("Ghost.TButton",
                  background=[("active", PANEL_HI), ("pressed", PANEL_HI)],
                  foreground=[("active", FG)])

        # Default button fallback
        style.configure("TButton", font=("Segoe UI Semibold", 10),
                        padding=(16, 9), background=PANEL_HI, foreground=FG,
                        borderwidth=0)
        style.map("TButton", background=[("active", STROKE)])

        # Inputs
        style.configure("TEntry", fieldbackground=PANEL, foreground=FG,
                        bordercolor=STROKE, insertcolor=FG, padding=6)
        style.configure("TCombobox", fieldbackground=PANEL, background=PANEL,
                        foreground=FG, arrowcolor=MUTED, bordercolor=STROKE,
                        padding=6)
        style.configure("TSpinbox", fieldbackground=PANEL, foreground=FG,
                        arrowcolor=MUTED, bordercolor=STROKE, padding=6)

        # Treeview (planner table)
        style.configure("Treeview", background=PANEL, fieldbackground=PANEL,
                        foreground=FG, rowheight=30, borderwidth=0,
                        font=("Segoe UI", 9))
        style.configure("Treeview.Heading", background=PANEL_HI,
                        foreground=MUTED, borderwidth=0,
                        font=("Segoe UI Semibold", 9), padding=6)
        style.map("Treeview.Heading", background=[("active", PANEL_HI)])
        style.map("Treeview", background=[("selected", "#2a3350")],
                  foreground=[("selected", FG)])

    # --- layout ------------------------------------------------------------
    def _build_ui(self) -> None:
        self._build_header()

        nb = ttk.Notebook(self.root)
        nb.pack(fill="both", expand=True, padx=14, pady=(6, 4))
        self._build_monitor_tab(nb)
        self._build_planner_tab(nb)

        # status bar
        bar = tk.Frame(self.root, bg=PANEL, height=30)
        bar.pack(fill="x", side="bottom")

        # lower-left: version + a clickable "check for updates" link
        from .. import __version__
        self._update_link = tk.Label(
            bar, text=f"v{__version__}  \u00b7  Check for updates",
            bg=PANEL, fg=ACCENT, font=("Segoe UI", 9), cursor="hand2")
        self._update_link.pack(side="left", padx=(16, 0), pady=6)
        self._update_link.bind("<Button-1>", lambda _e: self._open_update_dialog())
        self._update_link.bind(
            "<Enter>", lambda _e: self._update_link.config(fg="#8aa2ff"))
        self._update_link.bind(
            "<Leave>", lambda _e: self._update_link.config(fg=ACCENT))

        tk.Label(bar, text="|", bg=PANEL, fg=STROKE,
                 font=("Segoe UI", 9)).pack(side="left", padx=10, pady=6)

        self._status_dot = tk.Label(bar, text="\u25cf", bg=PANEL, fg=FAINT,
                                    font=("Segoe UI", 9))
        self._status_dot.pack(side="left", padx=(0, 6), pady=6)
        self.statusbar = tk.Label(bar, text="Ready.", bg=PANEL, fg=MUTED,
                                  font=("Segoe UI", 9), anchor="w")
        self.statusbar.pack(side="left", pady=6)

        self._pending_update = None

    def _build_header(self) -> None:
        """A gradient banner with a logo mark - the modern touch."""
        h = 74
        canvas = tk.Canvas(self.root, height=h, highlightthickness=0, bd=0, bg=BG)
        canvas.pack(fill="x")
        self._header_canvas = canvas

        def _paint(_evt=None):
            canvas.delete("all")
            w = canvas.winfo_width() or 820
            # horizontal gradient: BG -> faint indigo glow on the left third
            steps = 120
            glow_w = int(w * 0.55)
            for i in range(steps):
                t = i / steps
                x0 = int(t * glow_w)
                x1 = int((i + 1) / steps * glow_w)
                col = _lerp("#141827", BG, t)
                canvas.create_rectangle(x0, 0, x1, h, outline="", fill=col)
            canvas.create_rectangle(0, 0, w, h, outline="", fill="",
                                    stipple="")
            # accent bar + logo mark
            canvas.create_rectangle(18, 24, 24, 50, outline="", fill=ACCENT)
            canvas.create_rectangle(27, 24, 33, 50, outline="", fill=ACCENT2)
            canvas.create_text(46, 28, anchor="w", text="FrameDoom",
                               fill=FG, font=("Segoe UI", 19, "bold"))
            canvas.create_text(48, 52, anchor="w",
                               text="AI performance doctor for gamers",
                               fill=MUTED, font=("Segoe UI", 9))
            # hairline separator at the bottom
            canvas.create_line(0, h - 1, w, h - 1, fill=STROKE)

        canvas.bind("<Configure>", _paint)
        self.root.after(30, _paint)

    # --- Tab 1: live monitor ----------------------------------------------
    def _build_monitor_tab(self, nb: ttk.Notebook) -> None:
        tab = ttk.Frame(nb)
        nb.add(tab, text="  Live Monitor  ")

        top = ttk.Frame(tab)
        top.pack(fill="x", padx=14, pady=(14, 8))
        self.btn_toggle = ttk.Button(top, text="\u25b6  Start monitoring",
                                     style="Accent.TButton",
                                     command=self._toggle_monitor)
        self.btn_toggle.pack(side="left")
        self.gpu_label = ttk.Label(top, text="GPU: detecting...",
                                   style="Sub.TLabel")
        self.gpu_label.pack(side="left", padx=16, pady=(4, 0))
        ttk.Label(top, text="Press F5 for the mini overlay",
                  style="Sub.TLabel").pack(side="right", pady=(4, 0))

        # live metric cards (label + big % + GB sub-line + mini progress bar)
        tiles = ttk.Frame(tab)
        tiles.pack(fill="x", padx=14, pady=4)
        self._metric_vars = {}
        self._metric_sub = {}
        self._metric_bar = {}      # canvas per tile for the progress fill
        for i, (key, title) in enumerate([
            ("cpu", "CPU"), ("gpu", "GPU"), ("vram", "VRAM"), ("temp", "GPU TEMP"),
        ]):
            card = tk.Frame(tiles, bg=PANEL, highlightthickness=1,
                            highlightbackground=STROKE, highlightcolor=STROKE)
            card.grid(row=0, column=i, sticky="nsew", padx=5, ipady=4)
            tiles.columnconfigure(i, weight=1)
            inner = tk.Frame(card, bg=PANEL, padx=14, pady=12)
            inner.pack(fill="both", expand=True)
            tk.Label(inner, text=title, bg=PANEL, fg=MUTED,
                     font=("Segoe UI Semibold", 8)).pack(anchor="w")
            var = tk.StringVar(value="--")
            tk.Label(inner, textvariable=var, bg=PANEL, fg=FG,
                     font=("Segoe UI", 23, "bold")).pack(anchor="w", pady=(2, 0))
            sub = tk.StringVar(value="")
            tk.Label(inner, textvariable=sub, bg=PANEL, fg=MUTED,
                     font=("Segoe UI", 8)).pack(anchor="w")
            bar = tk.Canvas(inner, height=5, bg=FAINT, highlightthickness=0, bd=0)
            bar.pack(fill="x", pady=(8, 0))
            self._metric_vars[key] = var
            self._metric_sub[key] = sub
            self._metric_bar[key] = bar

        # "Show details" toggle + collapsible advanced panel
        self._details_open = False
        self.btn_details = ttk.Button(tab, text="Show details  \u25be",
                                      style="Ghost.TButton",
                                      command=self._toggle_details)
        self.btn_details.pack(anchor="w", padx=14, pady=(10, 0))

        self.details_panel = tk.Frame(tab, bg=PANEL, highlightthickness=1,
                                      highlightbackground=STROKE,
                                      highlightcolor=STROKE, padx=4, pady=10)
        # not packed yet; _toggle_details shows/hides it
        self._detail_vars = {}
        rows = [
            ("fps", "FPS (live)"),
            ("ram", "System RAM"),
            ("vram_gb", "VRAM (GB)"),
            ("power", "GPU power"),
            ("clock", "GPU clock"),
            ("cpu_mm", "CPU  min/avg/max"),
            ("gpu_mm", "GPU  min/avg/max"),
            ("vram_mm", "VRAM min/avg/max"),
            ("temp_mm", "Temp min/avg/max"),
        ]
        for r, (key, label) in enumerate(rows):
            tk.Label(self.details_panel, text=label, bg=PANEL, fg=MUTED,
                     font=("Segoe UI", 9), anchor="w").grid(
                row=r, column=0, sticky="w", padx=(16, 24), pady=2)
            v = tk.StringVar(value="--")
            tk.Label(self.details_panel, textvariable=v, bg=PANEL, fg=FG,
                     font=("Consolas", 9), anchor="w").grid(
                row=r, column=1, sticky="w", pady=2)
            self._detail_vars[key] = v

        # session accumulators for min/avg/max
        self._acc = {k: [] for k in ("cpu", "gpu", "vram", "temp")}

        # diagnosis panel (bordered card)
        diag = tk.Frame(tab, bg=PANEL, highlightthickness=1,
                        highlightbackground=STROKE, highlightcolor=STROKE)
        diag.pack(fill="both", expand=True, padx=14, pady=(12, 12))
        # a small "DIAGNOSIS" eyebrow label
        tk.Label(diag, text="DIAGNOSIS", bg=PANEL, fg=FAINT,
                 font=("Segoe UI Semibold", 8)).pack(anchor="w", padx=16,
                                                     pady=(14, 0))
        self.diag_title = tk.Label(diag, text="Press Start to begin.",
                                   bg=PANEL, fg=FG,
                                   font=("Segoe UI", 15, "bold"), anchor="w")
        self.diag_title.pack(fill="x", padx=16, pady=(2, 2))
        self.diag_summary = tk.Label(diag, text="", bg=PANEL, fg=MUTED,
                                     font=("Segoe UI", 10), anchor="w",
                                     justify="left", wraplength=720)
        self.diag_summary.pack(fill="x", padx=16, pady=(0, 10))
        self.diag_fixes = tk.Text(diag, bg=PANEL, fg=FG, bd=0, height=9,
                                  font=("Segoe UI", 10), wrap="word",
                                  highlightthickness=0, padx=16)
        self.diag_fixes.pack(fill="both", expand=True, pady=(0, 14))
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

        ttk.Button(form, text="\u2728  Plan my settings", style="Accent.TButton",
                   command=self._run_plan).grid(row=2, column=3, sticky="e",
                                                padx=8, pady=(2, 0))

        # recommendation banner (bordered card with an accent left edge)
        rec_wrap = tk.Frame(tab, bg=ACCENT)
        rec_wrap.pack(fill="x", padx=16, pady=(4, 8))
        self.plan_rec = tk.Label(rec_wrap, text="Enter your game and GPU, then "
                                 "press Plan my settings.", bg=PANEL, fg=FG,
                                 anchor="w", justify="left", wraplength=720,
                                 font=("Segoe UI", 11), padx=16, pady=14)
        self.plan_rec.pack(fill="x", padx=(3, 0))   # 3px accent stripe shows

        # full options table
        cols = ("preset", "fps", "quality", "vram", "fits")
        self.plan_table = ttk.Treeview(tab, columns=cols, show="headings", height=8)
        for c, w, txt in [
            ("preset", 250, "PRESET"), ("fps", 80, "EXP. FPS"),
            ("quality", 80, "QUALITY"), ("vram", 100, "VRAM NEED"),
            ("fits", 90, "FITS VRAM"),
        ]:
            self.plan_table.heading(c, text=txt)
            self.plan_table.column(c, width=w,
                                   anchor="center" if c != "preset" else "w")
        self.plan_table.pack(fill="both", expand=True, padx=16, pady=(4, 12))
        self.plan_table.tag_configure("rec", background="#273354",
                                      foreground=FG)
        self.plan_table.tag_configure("over", foreground=BAD)

    # --- updates dialog (opened from the lower-left link) ------------------
    def _open_update_dialog(self) -> None:
        from .. import __version__

        # if already open, just focus it
        existing = getattr(self, "_update_win", None)
        if existing is not None and tk.Toplevel.winfo_exists(existing):
            existing.lift()
            existing.focus_force()
            return

        win = tk.Toplevel(self.root)
        self._update_win = win
        win.title("FrameDoom - Updates")
        win.configure(bg=BG)
        win.geometry("520x460")
        win.minsize(460, 400)
        win.transient(self.root)

        head = tk.Frame(win, bg=PANEL, highlightthickness=1,
                        highlightbackground=STROKE)
        head.pack(fill="x", padx=14, pady=(14, 8))
        tk.Label(head, text="FrameDoom", bg=PANEL, fg=FG,
                 font=("Segoe UI", 15, "bold")).pack(anchor="w", padx=14,
                                                     pady=(12, 0))
        tk.Label(head, text=f"Version {__version__}", bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 10)).pack(anchor="w", padx=14, pady=(0, 12))

        btns = ttk.Frame(win)
        btns.pack(fill="x", padx=14, pady=4)
        self.btn_check = ttk.Button(btns, text="Check for updates",
                                    style="Accent.TButton",
                                    command=self._check_updates)
        self.btn_check.pack(side="left")
        self.btn_update = ttk.Button(btns, text="Update now",
                                     style="Ghost.TButton",
                                     command=self._do_update)
        self.btn_release = ttk.Button(btns, text="Open release page",
                                      style="Ghost.TButton",
                                      command=self._open_release_page)

        self.update_status = tk.Label(win, text="", bg=BG, fg=MUTED,
                                      font=("Segoe UI", 10), anchor="w",
                                      justify="left", wraplength=480)
        self.update_status.pack(fill="x", padx=14, pady=(8, 2))

        notes_card = tk.Frame(win, bg=PANEL, highlightthickness=1,
                              highlightbackground=STROKE)
        notes_card.pack(fill="both", expand=True, padx=14, pady=(6, 14))
        tk.Label(notes_card, text="WHAT'S NEW", bg=PANEL, fg=FAINT,
                 font=("Segoe UI Semibold", 8)).pack(anchor="w", padx=14,
                                                     pady=(12, 0))
        self.update_notes = tk.Text(notes_card, bg=PANEL, fg=FG, bd=0,
                                    font=("Segoe UI", 10), wrap="word",
                                    highlightthickness=0, padx=14, pady=8,
                                    spacing1=2, spacing3=3, cursor="arrow")
        self.update_notes.pack(fill="both", expand=True, pady=(0, 12))
        # Styling tags so release notes render cleanly instead of showing raw
        # markdown (### , **bold**, - bullets). Applied by _set_notes().
        self.update_notes.tag_configure(
            "intro", foreground=MUTED, font=("Segoe UI", 10), spacing3=8)
        self.update_notes.tag_configure(
            "h", foreground=ACCENT, font=("Segoe UI Semibold", 10),
            spacing1=10, spacing3=4)
        self.update_notes.tag_configure(
            "bullet", foreground=FG, font=("Segoe UI", 10), lmargin1=14,
            lmargin2=26, spacing3=4)
        self.update_notes.tag_configure(
            "strong", foreground=FG, font=("Segoe UI Semibold", 10))
        self.update_notes.tag_configure(
            "link", foreground=ACCENT, font=("Segoe UI", 9), spacing1=10)
        self._set_notes("Press \u201cCheck for updates\u201d to see if a newer "
                        "version is available on GitHub.")

    # --- release-notes rendering -----------------------------------------
    def _render_markdown_notes(self, text: str) -> None:
        """
        Render GitHub release-note markdown into the Text widget with proper
        styling: '## / ###' headers, '**bold**' inline, '- ' bullets, and a
        compact 'Full Changelog' link line. Keeps it readable instead of dumping
        raw markdown syntax at the user.
        """
        import re

        t = self.update_notes
        for raw in text.replace("\r\n", "\n").split("\n"):
            line = raw.rstrip()
            stripped = line.strip()
            if not stripped:
                t.insert("end", "\n")
                continue

            # Headers (## or ###) -> clean section headings, no '#'.
            m = re.match(r"^#{1,6}\s+(.*)$", stripped)
            if m:
                t.insert("end", m.group(1).strip() + "\n", "h")
                continue

            # The 'Full Changelog' footer line -> compact link style.
            if stripped.lower().startswith("**full changelog"):
                clean = stripped.replace("*", "")
                t.insert("end", clean + "\n", "link")
                continue

            # Bullets ('- ' or '* ').
            bullet = re.match(r"^[-*]\s+(.*)$", stripped)
            if bullet:
                t.insert("end", "\u2022  ", "bullet")
                self._insert_inline(bullet.group(1), base_tag="bullet")
                t.insert("end", "\n")
                continue

            # Plain paragraph (first one reads as an intro).
            self._insert_inline(stripped, base_tag="intro")
            t.insert("end", "\n")

    def _insert_inline(self, text: str, base_tag: str) -> None:
        """Insert a line, turning **bold** spans into the 'strong' tag."""
        import re

        t = self.update_notes
        pos = 0
        for m in re.finditer(r"\*\*(.+?)\*\*", text):
            if m.start() > pos:
                t.insert("end", text[pos:m.start()], base_tag)
            t.insert("end", m.group(1), ("strong", base_tag))
            pos = m.end()
        if pos < len(text):
            t.insert("end", text[pos:], base_tag)

    def _set_notes(self, text: str) -> None:
        self.update_notes.configure(state="normal")
        self.update_notes.delete("1.0", "end")
        # If the text looks like markdown (headers/bold/bullets), render it;
        # otherwise insert plain (e.g. simple status messages).
        if any(marker in text for marker in ("##", "**", "\n- ", "\n* ")):
            self._render_markdown_notes(text)
        else:
            self.update_notes.insert("1.0", text, "intro")
        self.update_notes.configure(state="disabled")

    def _check_updates(self) -> None:
        from ..core import updater
        self.btn_check.config(text="Checking...", state="disabled")
        self.update_status.config(text="Contacting GitHub...", fg=MUTED)
        self.root.update_idletasks()

        info = updater.check_for_update()
        self.btn_check.config(text="Check for updates", state="normal")

        if info is None:
            self.update_status.config(
                text="Could not check right now (offline, or no release "
                     "published yet). Try again later.", fg=WARN)
            self.btn_release.pack(side="left", padx=8)
            return

        self._pending_update = info
        if info.is_newer:
            self.update_status.config(
                text=f"Update available:  v{info.version}  "
                     f"(you have v{info.current})", fg=GOOD)
            self._set_notes(info.notes)
            # highlight the lower-left link so it's noticeable
            self._update_link.config(
                text=f"v{info.current}  \u00b7  Update to v{info.version}!",
                fg=GOOD)
            # show the right action buttons
            if updater.is_frozen() and info.asset_url:
                self.btn_update.config(text=f"Update to v{info.version}")
                self.btn_update.pack(side="left", padx=8)
            self.btn_release.pack(side="left", padx=8)
        else:
            self.update_status.config(
                text=f"You're up to date (v{info.current}).", fg=GOOD)
            self._set_notes("You have the latest version. "
                            + (info.notes or ""))
            self.btn_release.pack(side="left", padx=8)

    def _open_release_page(self) -> None:
        import webbrowser

        from ..core import updater
        url = (self._pending_update.page_url if self._pending_update
               else updater.releases_page())
        webbrowser.open(url)

    def _do_update(self) -> None:
        from ..core import updater
        info = self._pending_update
        if not info or not info.asset_url:
            return
        if not updater.is_frozen():
            self.update_status.config(
                text="Updating in place only works in the installed app. "
                     "Use the release page to download.", fg=WARN)
            return
        self.btn_update.config(text="Downloading...", state="disabled")
        self.update_status.config(text="Downloading update...", fg=MUTED)
        self.root.update_idletasks()

        def _prog(frac):
            self.update_status.config(text=f"Downloading update... {frac*100:.0f}%")
            self.root.update_idletasks()

        path = updater.download_update(info, progress=_prog)
        if path is None:
            self.btn_update.config(text=f"Update to v{info.version}",
                                   state="normal")
            self.update_status.config(
                text="Download failed. Try the release page instead.", fg=BAD)
            return

        self.update_status.config(
            text="Update downloaded. Restarting to apply...", fg=GOOD)
        self.root.update_idletasks()
        if updater.apply_update(path):
            self._stop_monitor()
            updater.restart_app()
        else:
            self.update_status.config(
                text="Could not apply the update automatically. Use the "
                     "release page.", fg=BAD)
            self.btn_update.config(text=f"Update to v{info.version}",
                                   state="normal")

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
        for k in self._acc:
            self._acc[k].clear()
        self.btn_toggle.config(text="\u25a0  Stop monitoring")
        self._status_dot.config(fg=GOOD)
        self.statusbar.config(text="Monitoring live - readings update every second.")

        # try to start live FPS (optional; needs PresentMon + admin). If it
        # isn't available we simply run without FPS - the app still works.
        self._fps = None
        try:
            self._fps_reader = FpsReader()
            if not self._fps_reader.start():
                self._fps_reader = None
        except Exception:
            self._fps_reader = None

        # start local telemetry logging (builds the real ML training dataset)
        if self._log_enabled:
            try:
                self._logger = SessionLogger(game="")
            except Exception:
                self._logger = None

        self._thread = threading.Thread(target=self._poll_loop, daemon=True)
        self._thread.start()
        self.root.after(200, self._drain_samples)

    def _stop_monitor(self) -> None:
        self._monitoring = False
        self._stop_evt.set()
        self.btn_toggle.config(text="\u25b6  Start monitoring")
        self._status_dot.config(fg=FAINT)
        self.statusbar.config(text="Stopped.")
        # close the overlay too - it only makes sense while monitoring
        if self._overlay is not None and tk.Toplevel.winfo_exists(self._overlay):
            self._overlay.destroy()
            self._overlay = None
        if self._fps_reader is not None:
            self._fps_reader.stop()
            self._fps_reader = None
        if self._logger is not None:
            rows = self._logger.rows_written
            self._logger.close()
            self._logger = None
            if rows:
                self.statusbar.config(
                    text=f"Stopped. Logged {rows} data points for ML training "
                         "(saved locally).")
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

        # poll live FPS if the reader is running
        if self._fps_reader is not None:
            self._fps = self._fps_reader.fps()

        if latest is not None:
            self._last_sample = latest
            self._update_tiles(latest)
            if len(self._window) >= self._window.maxlen:
                self._update_diagnosis(
                    analyze(list(self._window), fps=self._fps))
            self._refresh_overlay()
            # log this sample to the local ML dataset (once we have a verdict)
            if self._logger is not None and self._last_diag is not None:
                self._logger.game = self.in_game.get().strip()
                self._logger.record(latest, fps=self._fps,
                                    diagnosis=self._last_diag)

        self.root.after(300, self._drain_samples)

    def _toggle_details(self) -> None:
        self._details_open = not self._details_open
        if self._details_open:
            self.details_panel.pack(fill="x", padx=14, pady=(8, 4),
                                    after=self.btn_details)
            self.btn_details.config(text="Hide details  \u25b4")
        else:
            self.details_panel.pack_forget()
            self.btn_details.config(text="Show details  \u25be")

    @staticmethod
    def _bar_color(key: str, pct: float) -> str:
        """Green/amber/red by load. Temp uses GPU-temp thresholds."""
        if key == "temp":
            if pct >= 83:
                return BAD
            if pct >= 75:
                return WARN
            return GOOD
        if pct >= 90:
            return BAD
        if pct >= 75:
            return WARN
        return GOOD

    def _paint_bar(self, key: str, pct: float | None) -> None:
        bar = self._metric_bar[key]
        bar.delete("all")
        w = bar.winfo_width() or 120
        if pct is None:
            return
        # temp bar: scale 30..95C onto 0..100 for the fill width
        frac = pct / 100.0 if key != "temp" else max(0.0, min(1.0, (pct - 30) / 65))
        bar.create_rectangle(0, 0, int(w * frac), 6, outline="",
                             fill=self._bar_color(key, pct))

    def _update_tiles(self, s) -> None:
        # big percentage numbers
        self._metric_vars["cpu"].set(f"{s.cpu_pct:.0f}%")
        self._metric_vars["gpu"].set(
            f"{s.gpu_util_pct:.0f}%" if s.gpu_util_pct is not None else "n/a")
        self._metric_vars["vram"].set(
            f"{s.vram_pct:.0f}%" if s.vram_pct is not None else "n/a")
        self._metric_vars["temp"].set(
            f"{s.gpu_temp_c:.0f}\u00b0C" if s.gpu_temp_c is not None else "n/a")

        # GB / detail sub-lines under each tile
        self._metric_sub["cpu"].set(f"{s.ram_used_gb:.1f}/{s.ram_total_gb:.0f} GB RAM")
        self._metric_sub["gpu"].set(
            f"{s.gpu_clock_mhz:.0f} MHz" if s.gpu_clock_mhz else "")
        self._metric_sub["vram"].set(
            f"{s.vram_used_gb:.1f}/{s.vram_total_gb:.1f} GB"
            if s.vram_used_gb is not None else "")
        self._metric_sub["temp"].set(
            f"{s.gpu_power_w:.0f} W" if s.gpu_power_w else "")

        # mini progress bars (color-coded by load)
        self._paint_bar("cpu", s.cpu_pct)
        self._paint_bar("gpu", s.gpu_util_pct)
        self._paint_bar("vram", s.vram_pct)
        self._paint_bar("temp", s.gpu_temp_c)

        # live FPS + ML data-point counter in the status bar
        logged = self._logger.rows_written if self._logger else 0
        data_note = f"  \u00b7  {logged} ML data points collected" if logged else ""
        if self._fps is not None:
            self.statusbar.config(
                text=f"Monitoring live  -  {self._fps:.0f} FPS (PresentMon)"
                     + data_note)
        elif self._fps_reader is not None:
            self.statusbar.config(
                text="Monitoring live  -  measuring FPS (play the game)..."
                     + data_note)
        elif logged:
            self.statusbar.config(text="Monitoring live" + data_note)

        # accumulate for session min/avg/max
        for key, val in (("cpu", s.cpu_pct), ("gpu", s.gpu_util_pct),
                         ("vram", s.vram_pct), ("temp", s.gpu_temp_c)):
            if val is not None:
                self._acc[key].append(val)

        # advanced details panel
        dv = self._detail_vars
        if self._fps is not None:
            dv["fps"].set(f"{self._fps:.0f} FPS")
        elif self._fps_reader is not None:
            dv["fps"].set("measuring...")
        else:
            dv["fps"].set("n/a (PresentMon off)")
        dv["ram"].set(f"{s.ram_used_gb:.1f} / {s.ram_total_gb:.0f} GB")
        dv["vram_gb"].set(
            f"{s.vram_used_gb:.1f} / {s.vram_total_gb:.1f} GB  ({s.vram_pct:.0f}%)"
            if s.vram_used_gb is not None else "n/a")
        dv["power"].set(f"{s.gpu_power_w:.0f} W" if s.gpu_power_w else "n/a")
        dv["clock"].set(f"{s.gpu_clock_mhz:.0f} MHz" if s.gpu_clock_mhz else "n/a")
        for key, unit in (("cpu", "%"), ("gpu", "%"), ("vram", "%"), ("temp", "\u00b0C")):
            vals = self._acc[key]
            if vals:
                dv[f"{key}_mm"].set(
                    f"{min(vals):.0f}{unit}  /  {sum(vals)/len(vals):.0f}{unit}"
                    f"  /  {max(vals):.0f}{unit}")

    # --- F5 mini overlay (always-on-top HUD) -------------------------------
    def _on_f5(self, _e=None) -> str:
        """Guarded F5 handler: debounce so overlapping bindings toggle once."""
        if self._f5_guard:
            return "break"
        self._f5_guard = True
        self.root.after(120, self._clear_f5_guard)

        # The overlay is only useful while monitoring (it shows live data). If
        # monitoring is off, F5 does nothing but tells the user why.
        overlay_open = (self._overlay is not None
                        and tk.Toplevel.winfo_exists(self._overlay))
        if not self._monitoring and not overlay_open:
            self.statusbar.config(
                text="Start monitoring first, then press F5 for the overlay.")
            return "break"

        self._toggle_overlay()
        return "break"

    def _clear_f5_guard(self) -> None:
        self._f5_guard = False

    def _toggle_overlay(self) -> None:
        if self._overlay is not None and tk.Toplevel.winfo_exists(self._overlay):
            self._overlay.destroy()
            self._overlay = None
            self.statusbar.config(text="Overlay hidden (F5 to show).")
            return
        self._build_overlay()
        self.statusbar.config(text="Overlay shown at top of screen (F5 to hide).")

    def _build_overlay(self) -> None:
        ov = tk.Toplevel(self.root)
        self._overlay = ov
        ov.overrideredirect(True)          # frameless
        ov.attributes("-topmost", True)    # always on top (over the game)
        try:
            ov.attributes("-alpha", 0.92)
        except tk.TclError:
            pass
        ov.configure(bg=BG)
        # F5 also works while the overlay itself has focus
        ov.bind("<F5>", self._on_f5)
        ov.bind("<KeyPress-F5>", self._on_f5)

        frame = tk.Frame(ov, bg=BG, highlightthickness=1,
                         highlightbackground=ACCENT, padx=14, pady=8)
        frame.pack()

        # title / verdict line
        self._ov_verdict = tk.Label(frame, text="FrameDoom", bg=BG, fg=FG,
                                    font=("Segoe UI Semibold", 10))
        self._ov_verdict.grid(row=0, column=0, columnspan=6, sticky="w",
                              pady=(0, 4))

        # metric chips: FPS | CPU | GPU | VRAM | TEMP
        self._ov_vars = {}
        chips = [("fps", "FPS"), ("cpu", "CPU"), ("gpu", "GPU"),
                 ("vram", "VRAM"), ("temp", "TEMP")]
        for i, (key, label) in enumerate(chips):
            cell = tk.Frame(frame, bg=PANEL, padx=10, pady=4)
            cell.grid(row=1, column=i, padx=3)
            tk.Label(cell, text=label, bg=PANEL, fg=MUTED,
                     font=("Segoe UI", 7, "bold")).pack()
            v = tk.StringVar(value="--")
            lbl = tk.Label(cell, textvariable=v, bg=PANEL, fg=FG,
                           font=("Segoe UI", 13, "bold"))
            lbl.pack()
            self._ov_vars[key] = (v, lbl)

        # hint
        tk.Label(frame, text="F5 to hide  \u00b7  drag to move", bg=BG, fg=FAINT,
                 font=("Segoe UI", 7)).grid(row=2, column=0, columnspan=6,
                                            sticky="w", pady=(4, 0))

        # position: top-center of the primary screen
        ov.update_idletasks()
        w = ov.winfo_width()
        sw = ov.winfo_screenwidth()
        ov.geometry(f"+{(sw - w) // 2}+12")

        # make it draggable
        for widget in (frame, self._ov_verdict):
            widget.bind("<Button-1>", self._ov_press)
            widget.bind("<B1-Motion>", self._ov_drag)

        self._refresh_overlay()

    def _ov_press(self, e) -> None:
        self._ov_dx, self._ov_dy = e.x, e.y

    def _ov_drag(self, e) -> None:
        if self._overlay is None:
            return
        x = self._overlay.winfo_x() + e.x - getattr(self, "_ov_dx", 0)
        y = self._overlay.winfo_y() + e.y - getattr(self, "_ov_dy", 0)
        self._overlay.geometry(f"+{x}+{y}")

    def _refresh_overlay(self) -> None:
        ov = self._overlay
        if ov is None or not tk.Toplevel.winfo_exists(ov):
            return
        s = self._last_sample
        d = self._last_diag

        if d is not None:
            color = _BOTTLENECK_COLOR.get(d.bottleneck.value, FG)
            self._ov_verdict.config(text=f"\u25cf  {d.bottleneck.value}",
                                    fg=color)
        elif not self._monitoring:
            self._ov_verdict.config(text="FrameDoom  (not monitoring)", fg=MUTED)

        def setchip(key, text, pct=None, is_temp=False):
            v, lbl = self._ov_vars[key]
            v.set(text)
            if pct is not None:
                lbl.config(fg=self._bar_color("temp" if is_temp else key, pct))
            else:
                lbl.config(fg=FG)

        if self._fps is not None:
            setchip("fps", f"{self._fps:.0f}",
                    pct=(100 if self._fps < 45 else 40))
        else:
            setchip("fps", "--")

        if s is not None:
            setchip("cpu", f"{s.cpu_pct:.0f}%", pct=s.cpu_pct)
            setchip("gpu", f"{s.gpu_util_pct:.0f}%" if s.gpu_util_pct is not None
                    else "n/a", pct=s.gpu_util_pct)
            setchip("vram", f"{s.vram_pct:.0f}%" if s.vram_pct is not None
                    else "n/a", pct=s.vram_pct)
            setchip("temp", f"{s.gpu_temp_c:.0f}\u00b0" if s.gpu_temp_c is not None
                    else "n/a", pct=s.gpu_temp_c, is_temp=True)

    def _update_diagnosis(self, d) -> None:
        self._last_diag = d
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
        if self._overlay is not None and tk.Toplevel.winfo_exists(self._overlay):
            self._overlay.destroy()
        if self._fps_reader is not None:
            self._fps_reader.stop()
        if self._logger is not None:
            self._logger.close()
        if self._mon is not None:
            self._mon.close()
        self.root.destroy()


def _find_icon() -> str | None:
    """Locate the app icon (.ico), from source or a frozen build."""
    import sys
    from pathlib import Path
    names = ("framedoom.ico",)
    roots = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        roots += [Path(meipass), Path(meipass) / "assets"]
    here = Path(__file__).resolve()
    roots += [here.parents[3] / "assets", here.parents[2] / "assets"]
    for r in roots:
        for n in names:
            p = r / n
            if p.is_file():
                return str(p)
    return None


def main() -> int:
    """Entry point for the GUI (desktop icon + `framedoom-gui` console script)."""
    root = tk.Tk()
    icon = _find_icon()
    if icon:
        try:
            root.iconbitmap(icon)
        except Exception:
            pass
    app = FrameDoomApp(root)
    root.protocol("WM_DELETE_WINDOW", app.on_close)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
