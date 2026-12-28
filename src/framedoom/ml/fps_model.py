"""
FrameDoom ML - personal FPS predictor (the headline of v0.2.0).

This is the model that turns FrameDoom's advice from "lower textures, should
help" into "lower textures -> predicted +9 FPS on YOUR PC". It learns, from the
user's own logged sessions, how their frame rate responds to hardware state
(CPU/GPU/VRAM load and temperature). Because it trains on THEIR machine and
THEIR games, the numbers are personal, not generic.

Why a regressor (not the classifier): the classifier says WHICH part is the
limiter; this predicts HOW MANY FPS. Together they let us estimate the gain of a
fix: predict FPS now, predict FPS at the relieved state, and report the delta.

Honesty guardrails baked in:
  - Needs a minimum number of real FPS rows before it will train. Below that we
    refuse and the app keeps using the transparent rule-based estimate.
  - Reports a cross-validated error (MAE) so the UI can show how trustworthy the
    predictions are, instead of pretending they're exact.

Lightweight: a small gradient-boosted regressor, microseconds per prediction,
a few hundred KB on disk. Ships inside the PyInstaller .exe with no extra deps
beyond scikit-learn.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

# Features the FPS predictor reads. A superset-friendly subset of what the
# logger records, chosen because they causally drive frame rate.
FPS_FEATURES = [
    "cpu_pct", "gpu_util_pct", "vram_pct", "gpu_temp_c", "gpu_power_w",
]

# Minimum real labeled rows before we trust a trained FPS model. Below this the
# app stays on the rule-based estimate and tells the user to play more.
MIN_ROWS_TO_TRAIN = 150

MODEL_FILENAME = "fps_predictor.joblib"


@dataclass
class FpsTrainReport:
    n_rows: int
    mae: float            # mean absolute error in FPS (cross-validated)
    r2: float             # coefficient of determination (fit quality)
    trained: bool
    message: str


class FpsPredictor:
    """Predicts FPS from hardware state, trained on the user's own telemetry."""

    def __init__(self) -> None:
        # Lazy import so importing this module never hard-requires sklearn.
        from sklearn.ensemble import GradientBoostingRegressor
        self.model = GradientBoostingRegressor(
            n_estimators=200, max_depth=3, learning_rate=0.05,
            subsample=0.9, random_state=42,
        )
        self.features = list(FPS_FEATURES)
        self._fitted = False

    # --- training ---------------------------------------------------------
    def train(self, X: np.ndarray, y: np.ndarray) -> FpsTrainReport:
        """
        Train on (X, y) where X is (n, len(FPS_FEATURES)) and y is measured FPS.
        Returns a report with a cross-validated MAE so the UI can be honest
        about accuracy. Refuses below MIN_ROWS_TO_TRAIN.
        """
        n = len(y)
        if n < MIN_ROWS_TO_TRAIN:
            return FpsTrainReport(
                n_rows=n, mae=float("nan"), r2=float("nan"), trained=False,
                message=(f"Need at least {MIN_ROWS_TO_TRAIN} FPS samples to train "
                         f"a reliable model (have {n}). Play more with monitoring "
                         f"on."),
            )

        from sklearn.metrics import mean_absolute_error, r2_score
        from sklearn.model_selection import cross_val_predict

        # Cross-validated predictions give an honest error estimate (no training
        # on the rows we score). 5-fold unless data is small.
        folds = 5 if n >= 250 else 3
        cv_pred = cross_val_predict(self.model, X, y, cv=folds)
        mae = float(mean_absolute_error(y, cv_pred))
        r2 = float(r2_score(y, cv_pred))

        # Final fit on all data for deployment.
        self.model.fit(X, y)
        self._fitted = True
        return FpsTrainReport(
            n_rows=n, mae=mae, r2=r2, trained=True,
            message=f"Trained on {n} samples. Typical error +/-{mae:.1f} FPS.",
        )

    # --- inference --------------------------------------------------------
    def predict(self, feats: dict[str, float]) -> float | None:
        if not self._fitted:
            return None
        x = np.array([[float(feats.get(f, 0.0) or 0.0) for f in self.features]],
                     dtype=np.float32)
        try:
            return round(float(self.model.predict(x)[0]), 1)
        except Exception:
            return None

    def predict_gain(self, feats: dict[str, float],
                     relieved: dict[str, float]) -> float | None:
        """
        Estimate FPS gain of a fix: predicted FPS in the RELIEVED state minus
        predicted FPS now. `relieved` is `feats` with the bottleneck eased (e.g.
        vram_pct dropped). Returns the delta (can be small or ~0), or None.
        """
        now = self.predict(feats)
        after = self.predict(relieved)
        if now is None or after is None:
            return None
        return round(after - now, 1)

    # --- persistence ------------------------------------------------------
    def save(self, directory: str) -> str:
        import joblib
        Path(directory).mkdir(parents=True, exist_ok=True)
        path = str(Path(directory) / MODEL_FILENAME)
        joblib.dump({"model": self.model, "features": self.features}, path)
        return path

    @classmethod
    def load(cls, path: str) -> "FpsPredictor":
        import joblib
        blob = joblib.load(path)
        obj = cls()
        obj.model = blob["model"]
        obj.features = blob["features"]
        obj._fitted = True
        return obj
