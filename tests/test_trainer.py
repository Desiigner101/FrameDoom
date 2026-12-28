"""
Tests for the personal-model trainer (framedoom.ml.trainer).

The trainer turns the logger's sessions.csv into a trained, personal FPS model.
These tests lock in the three things that keep it honest:

  1. It drops non-gameplay frames (menus/idle at 140+ FPS with the GPU asleep),
     because mixing them in wrecks the FPS<->hardware relationship the model learns.
  2. It refuses to train below MIN_ROWS_TO_TRAIN, so the app never ships a model
     fit on a handful of rows and pretends it is trustworthy.
  3. Given enough real gameplay rows, it trains and writes a model file to disk.

numpy / sklearn are optional at runtime (the core package works without them), so
the training tests SKIP cleanly when those libraries are absent, matching test_ml.py.
"""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from framedoom.ml.fps_model import MIN_ROWS_TO_TRAIN, MODEL_FILENAME
from framedoom.ml.logger import LOG_COLUMNS
from framedoom.ml.trainer import (
    _is_gameplay_row,
    count_sessions,
    load_fps_training_data,
    train_personal_models,
)


def _row(ts_iso="2026-12-28T03:00:00+00:00", game="GTA6", cpu_pct=50.0,
         ram_used_gb=10.0, ram_total_gb=32.0, gpu_util_pct=85.0,
         vram_used_gb=6.0, vram_total_gb=8.0, vram_pct=75.0, gpu_temp_c=70.0,
         gpu_power_w=180.0, gpu_clock_mhz=2400.0, fps=60.0, verdict="GPU_LIMITED",
         confidence=0.9) -> dict:
    """Build one logged row as a dict, matching the logger's columns exactly."""
    return {
        "ts_iso": ts_iso, "game": game, "cpu_pct": cpu_pct,
        "ram_used_gb": ram_used_gb, "ram_total_gb": ram_total_gb,
        "gpu_util_pct": gpu_util_pct, "vram_used_gb": vram_used_gb,
        "vram_total_gb": vram_total_gb, "vram_pct": vram_pct,
        "gpu_temp_c": gpu_temp_c, "gpu_power_w": gpu_power_w,
        "gpu_clock_mhz": gpu_clock_mhz, "fps": fps,
        "verdict": verdict, "confidence": confidence,
    }


def _write_csv(path: Path, rows: list[dict]) -> None:
    """Write rows to a CSV with the logger's header, as the real logger would."""
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=LOG_COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow(r)


def test_load_fps_training_data_drops_idle_rows():
    """Rows with gpu_util_pct < 20 are idle/menu frames and must be dropped when
    gameplay_only=True, even though they have a valid FPS."""
    np = pytest.importorskip("numpy")
    pytest.importorskip("sklearn")

    rows = [
        _row(gpu_util_pct=85.0, fps=60.0),   # real gameplay -> kept
        _row(gpu_util_pct=90.0, fps=58.0),   # real gameplay -> kept
        _row(gpu_util_pct=5.0, fps=240.0),   # idle menu at 240 FPS -> dropped
        _row(gpu_util_pct=0.0, fps=180.0),   # alt-tabbed idle -> dropped
    ]
    X, y = load_fps_training_data(rows, gameplay_only=True)
    assert X is not None and y is not None
    # only the two gameplay rows survive
    assert len(y) == 2
    assert X.shape == (2, 5)
    # the kept FPS values are the gameplay ones, not the 240/180 idle frames
    assert set(round(float(v)) for v in y) == {60, 58}


def test_load_fps_training_data_returns_none_without_valid_fps():
    """No rows with a valid positive FPS -> (None, None), so the caller refuses."""
    pytest.importorskip("numpy")
    pytest.importorskip("sklearn")

    rows = [
        _row(fps=0.0),      # zero FPS is not usable
        _row(fps=-1.0),     # negative is garbage
        _row(fps=""),       # empty string -> parses to None
    ]
    X, y = load_fps_training_data(rows)
    assert X is None
    assert y is None


def test_count_sessions_splits_on_time_gaps():
    """Rows ~1s apart are one session; a gap over 5 minutes starts a new one."""
    # Session 1: three rows one second apart.
    rows = [
        _row(ts_iso="2026-12-28T03:00:00+00:00"),
        _row(ts_iso="2026-12-28T03:00:01+00:00"),
        _row(ts_iso="2026-12-28T03:00:02+00:00"),
        # 10 minute gap -> new session.
        _row(ts_iso="2026-12-28T03:10:02+00:00"),
        _row(ts_iso="2026-12-28T03:10:03+00:00"),
    ]
    assert count_sessions(rows) == 2

    # A single contiguous run is one session.
    contiguous = [
        _row(ts_iso="2026-12-28T04:00:00+00:00"),
        _row(ts_iso="2026-12-28T04:00:01+00:00"),
        _row(ts_iso="2026-12-28T04:00:02+00:00"),
    ]
    assert count_sessions(contiguous) == 1


def test_is_gameplay_row():
    """Idle frames (no/low GPU) and bad FPS are rejected; normal gameplay passes."""
    # Idle: GPU util None or below the 20 percent floor.
    assert _is_gameplay_row(None, 60.0) is False
    assert _is_gameplay_row(5.0, 240.0) is False
    # Bad FPS: None, zero, or negative.
    assert _is_gameplay_row(85.0, None) is False
    assert _is_gameplay_row(85.0, 0.0) is False
    assert _is_gameplay_row(85.0, -3.0) is False
    # A normal gameplay row passes.
    assert _is_gameplay_row(85.0, 60.0) is True


def test_train_personal_models_refuses_with_too_few_rows(tmp_path):
    """A CSV with fewer than MIN_ROWS_TO_TRAIN gameplay rows -> ok=False and a
    message telling the user they need more data."""
    pytest.importorskip("numpy")
    pytest.importorskip("sklearn")

    csv_path = tmp_path / "sessions.csv"
    # Only a handful of gameplay rows, well under the training threshold.
    rows = [_row(gpu_util_pct=85.0, fps=60.0) for _ in range(5)]
    _write_csv(csv_path, rows)

    result = train_personal_models(csv_path=csv_path, out_dir=tmp_path / "models")
    assert result.ok is False
    assert result.fps_model_path is None
    assert str(MIN_ROWS_TO_TRAIN) in result.message


def test_train_personal_models_full_pipeline(tmp_path):
    """With MIN_ROWS_TO_TRAIN+50 real gameplay rows whose FPS correlates with the
    features, training succeeds and writes a model file to out_dir."""
    np = pytest.importorskip("numpy")
    pytest.importorskip("sklearn")

    rng = np.random.default_rng(42)  # deterministic synthetic data
    csv_path = tmp_path / "sessions.csv"
    out_dir = tmp_path / "models"

    n = MIN_ROWS_TO_TRAIN + 50
    rows = []
    for i in range(n):
        gpu_util = float(rng.uniform(40.0, 99.0))   # all real gameplay (>= 20)
        vram_pct = float(rng.uniform(40.0, 95.0))
        cpu = float(rng.uniform(30.0, 90.0))
        temp = float(rng.uniform(55.0, 82.0))
        power = float(rng.uniform(120.0, 260.0))
        # FPS that clearly correlates with load: higher GPU/VRAM load -> lower FPS,
        # plus a touch of deterministic noise so folds are not degenerate.
        noise = float(rng.normal(0.0, 1.5))
        fps = 180.0 - 0.9 * gpu_util - 0.5 * vram_pct + noise
        fps = max(10.0, fps)
        rows.append(_row(
            ts_iso=f"2026-12-28T03:{i // 60:02d}:{i % 60:02d}+00:00",
            cpu_pct=round(cpu, 1), gpu_util_pct=round(gpu_util, 1),
            vram_pct=round(vram_pct, 1), gpu_temp_c=round(temp, 1),
            gpu_power_w=round(power, 1), fps=round(fps, 1),
        ))
    _write_csv(csv_path, rows)

    result = train_personal_models(csv_path=csv_path, out_dir=out_dir)
    assert result.ok is True, result.message
    assert result.rows_with_fps == n
    assert result.fps_report is not None and result.fps_report.trained is True
    assert result.fps_model_path is not None
    assert Path(result.fps_model_path).exists()
    assert Path(out_dir, MODEL_FILENAME).exists()
