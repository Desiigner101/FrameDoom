"""
FrameDoom web UI - the Python<->JS bridge (v0.2.0 modern UI).

pywebview exposes an instance of `Api` to the HTML/JS frontend. Every method here
is callable from JavaScript as `window.pywebview.api.<method>(...)` and returns
JSON-serialisable data. This is the ONLY new surface the web UI needs: it reuses
the entire existing engine (HardwareMonitor, analyze, plan, FpsReader,
SessionLogger, the ML trainer) with zero duplicated logic. The view changed; the
brains did not.

Threading: monitoring runs on a background thread that polls the hardware,
analyses a rolling window, logs telemetry, and caches the latest snapshot. The
frontend polls `get_state()` on a timer to paint the UI. Keeping the heavy work
off the JS side keeps the window smooth.
"""

from __future__ import annotations

import threading
import time
from collections import deque

from .. import __version__
from ..core import HardwareMonitor, analyze, plan
from ..core.fps import FpsReader
from ..core.planner import GAME_PROFILES, GPU_SCORES
from ..ml.logger import SessionLogger

WINDOW_SIZE = 6          # samples averaged per diagnosis
POLL_INTERVAL = 1.0      # seconds between hardware reads


def _bottleneck_kind(value: str) -> str:
    """Map a verdict string to a short kind the CSS themes on (good/warn/bad)."""
    v = (value or "").lower()
    if "balanced" in v or "healthy" in v:
        return "good"
    if "thermal" in v:
        return "bad"
    if "vram" in v:
        return "bad"
    if "gpu-bound" in v or "cpu-bound" in v:
        return "warn"
    return "muted"


class Api:
    """The object pywebview exposes to JavaScript."""

    def __init__(self) -> None:
        self._mon: HardwareMonitor | None = None
        self._fps_reader: FpsReader | None = None
        self._logger: SessionLogger | None = None
        self._samples: deque = deque(maxlen=WINDOW_SIZE)
        self._win = None  # pywebview window handle (set by WindowApi.attach)
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._monitoring = False
        self._game = ""

        # cached latest snapshot the frontend reads
        self._latest: dict = {"monitoring": False}
        # session FPS stats
        self._fps_min: float | None = None
        self._fps_max: float | None = None
        self._fps_sum = 0.0
        self._fps_n = 0

    # --- meta -------------------------------------------------------------
    def version(self) -> str:
        return __version__

    def gpu_list(self) -> list[str]:
        return [g.upper() for g in GPU_SCORES.keys()]

    def game_list(self) -> list[str]:
        return [g.title() for g in GAME_PROFILES.keys()]

    # --- monitoring control ----------------------------------------------
    def start_monitoring(self, game: str = "") -> dict:
        if self._monitoring:
            return {"ok": True, "already": True}
        self._game = (game or "").strip()
        self._mon = HardwareMonitor()
        self._samples.clear()
        self._fps_min = self._fps_max = None
        self._fps_sum = 0.0
        self._fps_n = 0

        # live FPS (optional; needs PresentMon + admin)
        try:
            self._fps_reader = FpsReader()
            if not self._fps_reader.start():
                self._fps_reader = None
        except Exception:
            self._fps_reader = None

        # telemetry logger (clean data for the ML models)
        try:
            self._logger = SessionLogger(game=self._game)
        except Exception:
            self._logger = None

        self._stop.clear()
        self._monitoring = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        return {"ok": True, "fps": self._fps_reader is not None}

    def stop_monitoring(self) -> dict:
        self._stop.set()
        self._monitoring = False
        if self._fps_reader is not None:
            try:
                self._fps_reader.stop()
            except Exception:
                pass
            self._fps_reader = None
        logged = 0
        if self._logger is not None:
            logged = self._logger.rows_written
            try:
                self._logger.close()
            except Exception:
                pass
            self._logger = None
        summary = self._session_summary()
        with self._lock:
            self._latest = {"monitoring": False}
        return {"ok": True, "logged": logged, "summary": summary}

    def set_game(self, game: str) -> None:
        self._game = (game or "").strip()
        if self._logger is not None:
            self._logger.game = self._game

    # --- the polling loop -------------------------------------------------
    def _loop(self) -> None:
        while not self._stop.is_set() and self._mon is not None:
            try:
                sample = self._mon.sample()
                self._samples.append(sample)

                fps = None
                if self._fps_reader is not None:
                    fps = self._fps_reader.fps()
                    if fps is not None:
                        self._fps_min = fps if self._fps_min is None else min(self._fps_min, fps)
                        self._fps_max = fps if self._fps_max is None else max(self._fps_max, fps)
                        self._fps_sum += fps
                        self._fps_n += 1

                diag = None
                if len(self._samples) >= 1:
                    diag = analyze(list(self._samples), fps=fps)

                if self._logger is not None and diag is not None:
                    self._logger.game = self._game
                    try:
                        self._logger.record(sample, fps=fps, diagnosis=diag)
                    except Exception:
                        pass

                snap = self._snapshot(sample, fps, diag)
                with self._lock:
                    self._latest = snap
            except Exception:
                pass
            self._stop.wait(POLL_INTERVAL)

    # --- snapshot building ------------------------------------------------
    def _snapshot(self, sample, fps, diag) -> dict:
        vram_pct = sample.vram_pct if sample.vram_pct is not None else None
        fixes = []
        verdict = ""
        kind = "muted"
        confidence = 0.0
        summary = ""
        if diag is not None:
            verdict = diag.bottleneck.value
            kind = _bottleneck_kind(verdict)
            confidence = round(float(diag.confidence), 2)
            summary = diag.summary
            for fx in diag.fixes:
                fixes.append({
                    "title": fx.title, "reason": fx.reason,
                    "impact": fx.impact, "severity": fx.severity,
                })
        logged = self._logger.rows_written if self._logger else 0
        return {
            "monitoring": True,
            "gpu_name": sample.gpu_name or "No NVIDIA GPU detected",
            "has_gpu": sample.gpu_util_pct is not None,
            "cpu": round(sample.cpu_pct, 0),
            "gpu": round(sample.gpu_util_pct, 0) if sample.gpu_util_pct is not None else None,
            "vram_pct": round(vram_pct, 0) if vram_pct is not None else None,
            "vram_used": round(sample.vram_used_gb, 1) if sample.vram_used_gb is not None else None,
            "vram_total": round(sample.vram_total_gb, 1) if sample.vram_total_gb is not None else None,
            "temp": round(sample.gpu_temp_c, 0) if sample.gpu_temp_c is not None else None,
            "power": round(sample.gpu_power_w, 0) if sample.gpu_power_w is not None else None,
            "clock": round(sample.gpu_clock_mhz, 0) if sample.gpu_clock_mhz is not None else None,
            "ram_used": round(sample.ram_used_gb, 1),
            "ram_total": round(sample.ram_total_gb, 1),
            "fps": fps,
            "fps_min": round(self._fps_min, 0) if self._fps_min is not None else None,
            "fps_avg": round(self._fps_sum / self._fps_n, 0) if self._fps_n else None,
            "fps_max": round(self._fps_max, 0) if self._fps_max is not None else None,
            "verdict": verdict,
            "kind": kind,
            "confidence": confidence,
            "summary": summary,
            "fixes": fixes,
            "logged": logged,
        }

    def get_state(self) -> dict:
        with self._lock:
            return dict(self._latest)

    # --- session summary (instant, no ML needed) --------------------------
    def _session_summary(self) -> dict:
        if not self._fps_n:
            return {}
        return {
            "fps_min": round(self._fps_min, 0) if self._fps_min is not None else None,
            "fps_avg": round(self._fps_sum / self._fps_n, 0) if self._fps_n else None,
            "fps_max": round(self._fps_max, 0) if self._fps_max is not None else None,
            "samples": self._fps_n,
        }

    # --- settings planner -------------------------------------------------
    def run_plan(self, game: str, gpu: str, resolution: str, goal: str) -> dict:
        try:
            pl = plan(game=game.lower(), gpu=gpu.lower(),
                      resolution=resolution, goal=goal)
            return {
                "ok": True,
                "preset": getattr(pl, "preset", ""),
                "summary": getattr(pl, "summary", ""),
                "settings": getattr(pl, "settings", {}),
                "notes": getattr(pl, "notes", ""),
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    # --- ML: personal training -------------------------------------------
    def train_models(self) -> dict:
        """Train the user's personal models on their logged telemetry."""
        try:
            from ..ml.trainer import train_personal_models
            res = train_personal_models()
            return {
                "ok": res.ok,
                "rows_total": res.rows_total,
                "rows_with_fps": res.rows_with_fps,
                "sessions": res.sessions,
                "message": res.message,
                "mae": round(res.fps_report.mae, 1) if (res.fps_report and res.fps_report.trained) else None,
            }
        except Exception as exc:
            return {"ok": False, "message": f"Training failed: {exc}"}

    def ml_status(self) -> dict:
        """Report how much data is collected and whether a model exists."""
        try:
            from ..ml.trainer import (
                _read_rows,
                count_sessions,
                default_telemetry_path,
                load_fps_training_data,
                models_dir,
            )
            from ..ml.fps_model import MIN_ROWS_TO_TRAIN, MODEL_FILENAME
            rows = _read_rows(default_telemetry_path())
            _, y = load_fps_training_data(rows)
            n_fps = 0 if y is None else len(y)
            sessions = count_sessions(rows)
            model_path = models_dir() / MODEL_FILENAME
            return {
                "rows_total": len(rows),
                "rows_with_fps": n_fps,
                "sessions": sessions,
                "needed": MIN_ROWS_TO_TRAIN,
                "ready": n_fps >= MIN_ROWS_TO_TRAIN,
                "trained": model_path.exists(),
            }
        except Exception as exc:
            return {"error": str(exc)}

    # --- PC tweaks advisor ------------------------------------------------
    def list_tweaks(self) -> list[dict]:
        """All PC performance tweaks (with their costs) for the Tweaks tab."""
        try:
            from ..core.tweaks import all_as_dicts
            return all_as_dicts()
        except Exception:
            return []

    def recommended_tweaks(self, bottleneck: str = "") -> list[dict]:
        """Tweaks most relevant to the current verdict (falls back to all)."""
        try:
            from ..core.tweaks import as_dict, recommend_tweaks
            return [as_dict(t) for t in recommend_tweaks(bottleneck)]
        except Exception:
            return self.list_tweaks()

    # --- updater ----------------------------------------------------------
    def check_update(self) -> dict:
        try:
            from ..core import updater
            info = updater.check_for_update()
            if info is None:
                return {"ok": True, "available": False,
                        "message": "You have the latest version."}
            return {
                "ok": True,
                "available": bool(getattr(info, "available", False)),
                "latest": getattr(info, "latest_version", ""),
                "notes": getattr(info, "notes", ""),
                "url": updater.releases_page(),
            }
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def open_releases(self) -> None:
        import webbrowser
        try:
            from ..core import updater
            webbrowser.open(updater.releases_page())
        except Exception:
            pass
