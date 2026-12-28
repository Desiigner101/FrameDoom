"""
FrameDoom ML - bottleneck classifier + FPS-gain estimator.

Design goals:
  - TINY + FAST inference (lightweight rule #1): gradient-boosted trees are
    microseconds per prediction and a few hundred KB on disk.
  - Augments, never replaces, the rule baseline in core/analyzer.py. The rules
    are the safe fallback; the model adds calibrated confidence + a predicted
    FPS gain for each fix.
  - Portable: uses scikit-learn (pure-Python API, ships easily in a PyInstaller
    .exe). XGBoost is an optional upgrade later.

Two heads:
  1. BottleneckClassifier  -> which part is the limiter (+ probabilities)
  2. FpsGainEstimator      -> expected FPS delta from a given fix

The gain estimator is trained on the synthetic generator's physics: e.g.
relieving a VRAM-limited state recovers a large fraction of lost FPS, while a
balanced system gains little. Replaced/refined by real before/after benchmark
pairs when available.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.metrics import accuracy_score, classification_report
from sklearn.model_selection import train_test_split

from .dataset import FEATURES, LABELS, Dataset

MODEL_FILE = "bottleneck_clf.json"      # we persist a compact sklearn dump


@dataclass
class TrainReport:
    accuracy: float
    report: str
    n_train: int
    n_test: int


class BottleneckClassifier:
    """Predicts the bottleneck class and per-class probabilities."""

    def __init__(self) -> None:
        self.clf = GradientBoostingClassifier(
            n_estimators=150, max_depth=3, learning_rate=0.1,
            subsample=0.9, random_state=42,
        )
        self.features = FEATURES
        self.labels = LABELS
        self._fitted = False

    def train(self, ds: Dataset, test_size: float = 0.2) -> TrainReport:
        X_tr, X_te, y_tr, y_te = train_test_split(
            ds.X, ds.y, test_size=test_size, random_state=42, stratify=ds.y)
        self.clf.fit(X_tr, y_tr)
        self._fitted = True
        pred = self.clf.predict(X_te)
        return TrainReport(
            accuracy=float(accuracy_score(y_te, pred)),
            report=classification_report(y_te, pred, target_names=LABELS,
                                         zero_division=0),
            n_train=len(y_tr), n_test=len(y_te),
        )

    def predict(self, feats: dict[str, float]) -> dict:
        """feats: {cpu_pct, gpu_pct, vram_pct, gpu_temp_c, fps}."""
        x = np.array([[feats.get(f, 0.0) for f in self.features]],
                     dtype=np.float32)
        proba = self.clf.predict_proba(x)[0]
        idx = int(np.argmax(proba))
        return {
            "bottleneck": LABELS[idx],
            "confidence": float(proba[idx]),
            "probabilities": {LABELS[i]: float(p) for i, p in enumerate(proba)},
        }

    # --- persistence ------------------------------------------------------
    def save(self, directory: str) -> str:
        import joblib
        Path(directory).mkdir(parents=True, exist_ok=True)
        path = str(Path(directory) / "bottleneck_clf.joblib")
        joblib.dump({"clf": self.clf, "features": self.features,
                     "labels": self.labels}, path)
        return path

    @classmethod
    def load(cls, path: str) -> BottleneckClassifier:
        import joblib
        blob = joblib.load(path)
        obj = cls()
        obj.clf = blob["clf"]
        obj.features = blob["features"]
        obj.labels = blob["labels"]
        obj._fitted = True
        return obj


# --- FPS gain estimation ---------------------------------------------------
# A transparent, physics-grounded estimate of how much FPS a fix recovers,
# as a FRACTION of currently-lost headroom. Learned-model upgrade later; kept
# interpretable now so recommendations stay trustworthy.
GAIN_TABLE = {
    "VRAM_LIMITED": 0.45,   # fixing VRAM overflow recovers a lot
    "GPU_BOUND": 0.30,      # lowering upscaling/res gives solid gains
    "CPU_BOUND": 0.25,
    "THERMAL": 0.20,
    "BALANCED": 0.03,       # little to gain
}


def estimate_fps_gain(bottleneck: str, current_fps: float,
                      target_fps: float = 60.0) -> float:
    """
    Estimate achievable FPS gain from fixing `bottleneck`. We model the fix as
    recovering a fraction of the gap up to a healthy target, never promising
    more than physics allows.
    """
    frac = GAIN_TABLE.get(bottleneck, 0.05)
    headroom = max(0.0, target_fps - current_fps)
    # even above target, a relieved bottleneck can add a little
    base = max(headroom, 0.1 * current_fps)
    return round(base * frac, 1)
