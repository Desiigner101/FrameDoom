"""
FrameDoom ML - session telemetry logger (the real-data foundation).

This is what turns FrameDoom's ML from "trained on synthetic data" into "trained
on REAL gameplay". Every monitored second, we append one labeled row to a local
CSV: the hardware counters, the measured FPS, and the rule verdict (used as a
weak label). Over many sessions this builds a genuine dataset we can train on -
FPS prediction, a learned bottleneck classifier, and SHAP explanations.

Why weak labels from the rules: we don't have a human labeling every frame, so
the rule verdict is a cheap "weak label". A model trained on enough real rows
learns the true boundaries (where load actually hurts FPS), which can differ
from the hand-set thresholds. That's real learning from data, not circular.

Privacy + footprint:
  - Everything is LOCAL (user's app-data dir). Nothing is uploaded.
  - CSV append is a few bytes/sec. Zero measurable impact on the game.
  - Users can disable logging or wipe the file at any time.
"""

from __future__ import annotations

import csv
import os
from datetime import datetime, timezone
from pathlib import Path

# the columns we persist (superset of the model FEATURES, for future use)
LOG_COLUMNS = [
    "ts_iso", "game", "cpu_pct", "ram_used_gb", "ram_total_gb",
    "gpu_util_pct", "vram_used_gb", "vram_total_gb", "vram_pct",
    "gpu_temp_c", "gpu_power_w", "gpu_clock_mhz", "fps",
    "verdict", "confidence",
]


def default_log_path() -> Path:
    """Local, per-user telemetry file. Created on first write."""
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    root = Path(base) / "FrameDoom" if base else Path.home() / ".framedoom"
    return root / "telemetry" / "sessions.csv"


class SessionLogger:
    """
    Appends labeled telemetry rows to a CSV. Safe + optional: any failure is
    swallowed so logging never interrupts monitoring.

    Usage:
        log = SessionLogger(game="GTA 6")
        log.record(sample, fps=58.0, diagnosis=diag)
        ...
        log.close()
    """

    def __init__(self, path: Path | None = None, game: str = "",
                 enabled: bool = True) -> None:
        self.path = path or default_log_path()
        self.game = game
        self.enabled = enabled
        self._fh = None
        self._writer = None
        self._rows_written = 0

    def _ensure_open(self) -> bool:
        if not self.enabled:
            return False
        if self._writer is not None:
            return True
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new_file = not self.path.exists() or self.path.stat().st_size == 0
            self._fh = open(self.path, "a", newline="", encoding="utf-8")
            self._writer = csv.DictWriter(self._fh, fieldnames=LOG_COLUMNS)
            if new_file:
                self._writer.writeheader()
            return True
        except Exception:
            self.enabled = False
            return False

    def record(self, sample, fps: float | None = None,
               diagnosis=None) -> None:
        """Append one row from a Sample (+ optional fps and Diagnosis). Safe."""
        if not self._ensure_open():
            return
        try:
            row = {
                "ts_iso": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "game": self.game,
                "cpu_pct": _num(sample.cpu_pct),
                "ram_used_gb": _num(sample.ram_used_gb),
                "ram_total_gb": _num(sample.ram_total_gb),
                "gpu_util_pct": _num(sample.gpu_util_pct),
                "vram_used_gb": _num(sample.vram_used_gb),
                "vram_total_gb": _num(sample.vram_total_gb),
                "vram_pct": _num(sample.vram_pct),
                "gpu_temp_c": _num(sample.gpu_temp_c),
                "gpu_power_w": _num(sample.gpu_power_w),
                "gpu_clock_mhz": _num(sample.gpu_clock_mhz),
                "fps": _num(fps),
                "verdict": diagnosis.bottleneck.value if diagnosis else "",
                "confidence": _num(diagnosis.confidence) if diagnosis else "",
            }
            self._writer.writerow(row)
            self._fh.flush()
            self._rows_written += 1
        except Exception:
            # never let logging break monitoring
            pass

    @property
    def rows_written(self) -> int:
        return self._rows_written

    def close(self) -> None:
        if self._fh is not None:
            try:
                self._fh.close()
            except Exception:
                pass
            self._fh = None
            self._writer = None


def _num(v):
    """Round floats for a compact CSV; pass through None as empty."""
    if v is None:
        return ""
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return v
