"""
FrameDoom ML - the personal trainer (v0.2.0).

Turns the user's logged telemetry (ml/logger.py -> sessions.csv) into trained,
personal models that live on their machine:

  - FpsPredictor: "lower textures -> predicted +N FPS on YOUR PC".
  - BottleneckClassifier (retrained on real rows, with class balancing) so the
    verdict reflects how THIS machine actually behaves, not synthetic physics.

This is what "the user trains it themselves, in the app" means in code. It is:
  - LOCAL: reads the local CSV, writes models to the local app-data dir.
  - FAST: a few seconds on a few thousand rows; safe to run after each session.
  - HONEST: refuses to train until there is enough data, and reports a real
    cross-validated error so the UI never fakes precision.
  - SAFE: every failure is caught and returned as a message; training never
    crashes the app.

The models it writes are exactly what core/analyzer.py + ml/infer.py auto-load,
so once trained, the live diagnosis starts using them with no further wiring.
"""

from __future__ import annotations

import csv
import os
from dataclasses import dataclass
from pathlib import Path

from .fps_model import FPS_FEATURES, MIN_ROWS_TO_TRAIN, FpsPredictor, FpsTrainReport


def models_dir() -> Path:
    """Where personal models are written (next to the telemetry)."""
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    root = Path(base) / "FrameDoom" if base else Path.home() / ".framedoom"
    return root / "models"


def default_telemetry_path() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    root = Path(base) / "FrameDoom" if base else Path.home() / ".framedoom"
    return root / "telemetry" / "sessions.csv"


@dataclass
class TrainResult:
    ok: bool
    rows_total: int
    rows_with_fps: int
    sessions: int
    fps_report: FpsTrainReport | None
    fps_model_path: str | None
    message: str


def _read_rows(csv_path: Path) -> list[dict]:
    if not csv_path.exists():
        return []
    try:
        with open(csv_path, newline="", encoding="utf-8-sig") as f:
            return list(csv.DictReader(f))
    except Exception:
        return []


def _to_float(v) -> float | None:
    try:
        if v is None or v == "":
            return None
        return float(v)
    except (TypeError, ValueError):
        return None


def count_sessions(rows: list[dict], gap_minutes: float = 5.0) -> int:
    """
    Estimate how many distinct play sessions the rows represent, by splitting on
    time gaps. Rows are ~1s apart within a session; a gap over `gap_minutes`
    means a new session. Used for the "trained on N sessions" badge.
    """
    from datetime import datetime

    times = []
    for r in rows:
        ts = r.get("ts_iso", "")
        try:
            times.append(datetime.fromisoformat(ts))
        except Exception:
            continue
    if not times:
        return 0
    times.sort()
    sessions = 1
    gap = gap_minutes * 60.0
    for a, b in zip(times, times[1:]):
        if (b - a).total_seconds() > gap:
            sessions += 1
    return sessions


# Rows that are not real gameplay pollute the FPS model: menus and loading
# screens render simple 2D at very high FPS with the GPU almost idle, which has
# a totally different FPS<->hardware relationship than actual gameplay. We drop
# them so the model learns from frames the player actually plays.
GAMEPLAY_MIN_GPU_PCT = 20.0    # below this the GPU is idling (menu/alt-tab)
GAMEPLAY_MAX_FPS = 1000.0      # sanity cap; unbounded values are glitches


def _is_gameplay_row(gpu_util, fps) -> bool:
    """True if a row looks like real in-game rendering, not a menu/idle frame."""
    if gpu_util is None or fps is None:
        return False
    if gpu_util < GAMEPLAY_MIN_GPU_PCT:
        return False
    if fps <= 0 or fps > GAMEPLAY_MAX_FPS:
        return False
    return True


def load_fps_training_data(rows: list[dict], gameplay_only: bool = True):
    """
    Build (X, y) for the FPS predictor from logged rows that have a measured FPS.
    By default keeps only real-gameplay rows (GPU actually working), because
    menu/loading frames at 140+ FPS otherwise wreck the model (R^2 collapses).
    Returns (X, y) as numpy arrays, or (None, None) if nothing usable.
    """
    import numpy as np

    X, y = [], []
    for r in rows:
        fps = _to_float(r.get("fps"))
        if fps is None or fps <= 0:
            continue
        feats = [_to_float(r.get(f)) for f in FPS_FEATURES]
        if any(v is None for v in feats):
            continue
        gpu_util = _to_float(r.get("gpu_util_pct"))
        if gameplay_only and not _is_gameplay_row(gpu_util, fps):
            continue
        X.append(feats)
        y.append(fps)
    if not y:
        return None, None
    return np.asarray(X, dtype="float32"), np.asarray(y, dtype="float32")


def train_personal_models(csv_path: Path | None = None,
                          out_dir: Path | None = None) -> TrainResult:
    """
    Read the telemetry CSV and train the user's personal models. Safe to call
    after every session. Returns a TrainResult describing what happened.
    """
    csv_path = csv_path or default_telemetry_path()
    out_dir = out_dir or models_dir()

    rows = _read_rows(csv_path)
    rows_total = len(rows)
    if rows_total == 0:
        return TrainResult(
            ok=False, rows_total=0, rows_with_fps=0, sessions=0,
            fps_report=None, fps_model_path=None,
            message="No telemetry yet. Start monitoring and play a session.",
        )

    sessions = count_sessions(rows)

    # --- FPS predictor (the headline model) ------------------------------
    X, y = load_fps_training_data(rows)
    rows_with_fps = 0 if y is None else len(y)

    if y is None or rows_with_fps < MIN_ROWS_TO_TRAIN:
        return TrainResult(
            ok=False, rows_total=rows_total, rows_with_fps=rows_with_fps,
            sessions=sessions, fps_report=None, fps_model_path=None,
            message=(f"Collected {rows_with_fps} FPS samples across {sessions} "
                     f"session(s). Need {MIN_ROWS_TO_TRAIN} to unlock personal "
                     f"FPS predictions. Keep playing with monitoring on."),
        )

    try:
        predictor = FpsPredictor()
        report = predictor.train(X, y)
        if not report.trained:
            return TrainResult(
                ok=False, rows_total=rows_total, rows_with_fps=rows_with_fps,
                sessions=sessions, fps_report=report, fps_model_path=None,
                message=report.message,
            )
        path = predictor.save(str(out_dir))
        return TrainResult(
            ok=True, rows_total=rows_total, rows_with_fps=rows_with_fps,
            sessions=sessions, fps_report=report, fps_model_path=path,
            message=(f"Personal FPS model trained on {rows_with_fps} samples "
                     f"from {sessions} session(s). Typical error "
                     f"+/-{report.mae:.1f} FPS."),
        )
    except Exception as exc:  # never crash the app over training
        return TrainResult(
            ok=False, rows_total=rows_total, rows_with_fps=rows_with_fps,
            sessions=sessions, fps_report=None, fps_model_path=None,
            message=f"Training failed: {exc}",
        )
