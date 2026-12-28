"""
FrameDoom - live FPS reader via Intel PresentMon (optional).

Why this exists: a performance doctor that can't see FPS is diagnosing blind.
CPU/GPU/VRAM counters tell you WHAT is loaded, but only the frame rate tells you
whether the game is actually struggling. PresentMon (the same frame-timing tool
MSI Afterburner / CapFrameX / VODKA use) gives us that, read-only, per-frame.

Design rules (consistent with the rest of FrameDoom):
  - OPTIONAL: if PresentMon isn't present, or admin is denied, or the GPU/driver
    path isn't supported, this returns None and the app works exactly as before.
    FPS *augments* the diagnosis; it never blocks it.
  - LIGHTWEIGHT: PresentMon reads ETW events the OS already emits. We stream its
    CSV on a background thread and keep only a short rolling window.

CRITICAL - the companion-present filter:
  Frame-pacing tech (e.g. VODKA) presents frames in PAIRS: a real frame followed
  by a near-instant "companion" present (< ~5 ms apart). Counting every present
  DOUBLES the apparent FPS (we measured 57 FPS when the game was really ~28).
  So we drop sub-threshold gaps and compute FPS from the real-frame cadence.
  This was validated live: filtered FPS matched VODKA's overlay to within 1 FPS.
"""

from __future__ import annotations

import csv
import subprocess
import threading
import time
from collections import deque
from pathlib import Path

# Presents closer together than this are companion/interpolated frames, not
# distinct displayed frames. Validated against VODKA frame pacing.
COMPANION_MS = 5.0

# Rolling window of recent real-frame times (ms) used to compute live FPS.
_WINDOW = 180  # ~a few seconds of frames


def _find_presentmon() -> Path | None:
    """
    Locate the bundled PresentMon console exe. Looks in a few sane spots so it
    works both from source (.tools/presentmon/) and from a frozen build (next
    to the exe). Returns None if not found - caller falls back cleanly.
    """
    import sys

    here = Path(__file__).resolve()
    candidates = [
        here.parents[3] / ".tools" / "presentmon",   # dev: repo/.tools/presentmon
        here.parents[2] / "presentmon",               # packaged alongside pkg
        Path.cwd() / "presentmon",
    ]
    # frozen build (PyInstaller unpacks bundled data to sys._MEIPASS)
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.insert(0, Path(meipass) / "presentmon")
        candidates.insert(1, Path(sys.executable).resolve().parent / "presentmon")
    for d in candidates:
        if d.is_dir():
            for exe in d.glob("PresentMon*.exe"):
                return exe
    return None


class FpsReader:
    """
    Streams PresentMon and exposes a live FPS estimate.

    Usage:
        r = FpsReader(process_name="vodka.exe")
        if r.start():            # False if PresentMon unavailable
            ...
            fps = r.fps()        # None until frames arrive
            r.stop()
    """

    def __init__(self, process_name: str = "", exe: Path | None = None) -> None:
        self.process_name = process_name
        self._exe = exe or _find_presentmon()
        self._proc: subprocess.Popen | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._frames: deque = deque(maxlen=_WINDOW)   # (timestamp, ms_between)
        self._lock = threading.Lock()
        self._available = self._exe is not None

    @property
    def available(self) -> bool:
        return self._available

    def start(self) -> bool:
        """Launch PresentMon streaming to stdout. Returns False if unavailable."""
        if not self._available or self._exe is None:
            return False
        args = [str(self._exe), "--output_stdout", "--no_console_stats",
                "--stop_existing_session", "--terminate_on_proc_exit"]
        if self.process_name:
            args += ["--process_name", self.process_name]
        try:
            # PresentMon needs elevation for ETW; if we're not elevated the
            # process will error out and _reader_loop simply gets no rows.
            self._proc = subprocess.Popen(
                args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, bufsize=1,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception:
            self._available = False
            return False
        self._stop.clear()
        self._thread = threading.Thread(target=self._reader_loop, daemon=True)
        self._thread.start()
        return True

    def _reader_loop(self) -> None:
        if self._proc is None or self._proc.stdout is None:
            return
        reader = csv.reader(self._proc.stdout)
        header = None
        idx = None
        for row in reader:
            if self._stop.is_set():
                break
            if not row:
                continue
            if header is None:
                header = row
                # column that holds ms between presents
                for name in ("MsBetweenPresents", "msBetweenPresents"):
                    if name in header:
                        idx = header.index(name)
                        break
                continue
            if idx is None or idx >= len(row):
                continue
            raw = row[idx]
            try:
                ms = float(raw)
            except ValueError:
                continue
            if ms <= 0:
                continue
            with self._lock:
                self._frames.append((time.time(), ms))

    def fps(self, max_age_s: float = 4.0) -> float | None:
        """
        Current FPS from recent REAL frames (companion presents filtered out).
        Returns None if we have no fresh data.

        We report the MEDIAN frame time, not the mean. Games stream assets and
        hitch: a single 300 ms stutter in the window would drag a mean-based FPS
        far below what the player actually feels (this is exactly why an earlier
        build showed 9 FPS when the real rate was ~26). The median is the
        "typical frame" and matches what frame counters like VODKA display.
        A light trim of the slowest tail removes the worst one-off hitches so
        the number is steady instead of jumping on every stutter.
        """
        now = time.time()
        with self._lock:
            recent = [(t, ms) for (t, ms) in self._frames if now - t <= max_age_s]
        # keep only real-frame gaps (drop sub-threshold companion presents from
        # frame generation / DLSS, which would otherwise double the FPS)
        real = sorted(ms for (_t, ms) in recent if ms >= COMPANION_MS)
        if len(real) < 5:
            return None
        # trim the slowest 10% (one-off stutters) before taking the median, so a
        # rare hitch doesn't distort the steady-state reading.
        trim = int(len(real) * 0.10)
        core = real[:len(real) - trim] if trim else real
        n = len(core)
        mid = n // 2
        median_ms = core[mid] if n % 2 else (core[mid - 1] + core[mid]) / 2.0
        if median_ms <= 0:
            return None
        return round(1000.0 / median_ms, 1)

    def stop(self) -> None:
        self._stop.set()
        if self._proc is not None:
            try:
                self._proc.terminate()
            except Exception:
                pass
            self._proc = None
