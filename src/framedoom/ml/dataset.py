"""
FrameDoom ML - training data for the bottleneck classifier.

Two sources are supported:

1. Synthetic generator (default, below): produces physically-plausible
   (cpu, gpu, vram, temp, fps) rows with a labeled bottleneck, grounded in
   the same rules a human tuner uses. This lets us train + validate the ML
   pipeline end-to-end today, with zero data collection.

2. Real data hook: `load_real_csv(path)` ingests a Kaggle-style GPU benchmark
   / telemetry CSV and maps its columns to our feature schema. Swap this in
   once a suitable dataset is downloaded to data/raw/.

Why synthetic-first: it de-risks the whole ML pipeline (train, eval, export,
serve) before we depend on any external dataset, and the generator encodes
real bottleneck physics so the learned model is sensible. The real dataset
then improves calibration, not architecture.

Feature schema (all per-window averages):
    cpu_pct, gpu_pct, vram_pct, gpu_temp_c, fps
Label:
    0 BALANCED, 1 VRAM_LIMITED, 2 GPU_BOUND, 3 CPU_BOUND, 4 THERMAL
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

FEATURES = ["cpu_pct", "gpu_pct", "vram_pct", "gpu_temp_c", "fps"]
LABELS = ["BALANCED", "VRAM_LIMITED", "GPU_BOUND", "CPU_BOUND", "THERMAL"]
LABEL_TO_IDX = {name: i for i, name in enumerate(LABELS)}


@dataclass
class Dataset:
    X: np.ndarray            # (n, 5)
    y: np.ndarray            # (n,)
    feature_names: list
    label_names: list


def _clip(a, lo, hi):
    return np.clip(a, lo, hi)


def make_synthetic(n: int = 20000, seed: int = 42) -> Dataset:
    """
    Generate n labeled samples. Each class is drawn from a distribution that
    reflects how that bottleneck actually looks in telemetry, with noise and
    overlap so the model has to learn real boundaries (not trivial rules).
    """
    rng = np.random.default_rng(seed)
    per = n // 5
    rows, labels = [], []

    def add(cpu, gpu, vram, temp, fps, label, k):
        rows.append(np.column_stack([cpu, gpu, vram, temp, fps]))
        labels.append(np.full(k, LABEL_TO_IDX[label]))

    # BALANCED: nothing pinned, comfy temps, good fps
    k = per
    add(_clip(rng.normal(55, 12, k), 10, 85),
        _clip(rng.normal(70, 12, k), 20, 90),
        _clip(rng.normal(65, 10, k), 20, 84),
        _clip(rng.normal(65, 6, k), 40, 80),
        _clip(rng.normal(90, 15, k), 45, 165),
        "BALANCED", k)

    # VRAM_LIMITED: vram at the ceiling, fps hurt by stutter
    k = per
    add(_clip(rng.normal(55, 15, k), 15, 92),
        _clip(rng.normal(80, 12, k), 40, 99),
        _clip(rng.normal(96, 2.5, k), 92, 100),
        _clip(rng.normal(70, 6, k), 45, 82),
        _clip(rng.normal(45, 12, k), 15, 75),
        "VRAM_LIMITED", k)

    # GPU_BOUND: gpu pinned ~99%, cpu has slack, vram ok
    k = per
    add(_clip(rng.normal(50, 12, k), 15, 72),
        _clip(rng.normal(98, 1.5, k), 95, 100),
        _clip(rng.normal(70, 10, k), 30, 88),
        _clip(rng.normal(74, 6, k), 50, 82),
        _clip(rng.normal(55, 12, k), 25, 90),
        "GPU_BOUND", k)

    # CPU_BOUND: cpu pinned, gpu underfed
    k = per
    add(_clip(rng.normal(95, 3, k), 90, 100),
        _clip(rng.normal(55, 12, k), 20, 72),
        _clip(rng.normal(60, 12, k), 20, 85),
        _clip(rng.normal(66, 6, k), 45, 80),
        _clip(rng.normal(60, 15, k), 25, 110),
        "CPU_BOUND", k)

    # THERMAL: gpu hot enough to throttle, fps unstable
    k = n - 4 * per
    add(_clip(rng.normal(55, 15, k), 15, 90),
        _clip(rng.normal(90, 8, k), 60, 100),
        _clip(rng.normal(72, 12, k), 25, 92),
        _clip(rng.normal(86, 3, k), 83, 95),
        _clip(rng.normal(50, 15, k), 20, 95),
        "THERMAL", k)

    X = np.vstack(rows).astype(np.float32)
    y = np.concatenate(labels).astype(np.int64)

    # shuffle
    idx = rng.permutation(len(y))
    return Dataset(X[idx], y[idx], FEATURES, LABELS)


def load_real_csv(path: str, column_map: dict | None = None) -> Dataset:
    """
    Load a real telemetry/benchmark CSV and map it onto our feature schema.

    column_map maps our feature names -> the CSV's column names, plus a
    "label" key. Example:
        {"cpu_pct": "CPU_Load", "gpu_pct": "GPU_Load", ...,
         "label": "bottleneck"}

    Kept minimal on purpose, fill in once a dataset is chosen.
    """
    import pandas as pd

    df = pd.read_csv(path)
    if column_map:
        df = df.rename(columns={v: k for k, v in column_map.items()})
    missing = [f for f in FEATURES if f not in df.columns]
    if missing:
        raise ValueError(f"CSV missing required feature columns: {missing}")

    X = df[FEATURES].to_numpy(dtype=np.float32)
    if "label" in df.columns:
        y = df["label"].map(LABEL_TO_IDX).to_numpy(dtype=np.int64)
    else:
        y = np.full(len(df), -1, dtype=np.int64)  # unlabeled
    return Dataset(X, y, FEATURES, LABELS)
