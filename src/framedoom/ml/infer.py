"""
FrameDoom ML - inference helper that bridges the trained model into live use.

Loads the saved bottleneck classifier once and exposes a tiny predict() that
takes the same averaged stats the rule analyzer uses. Kept separate so the
core package has ZERO hard dependency on sklearn: if the model file or sklearn
isn't present, callers fall back to the rules cleanly.

This is the "ML augments, never blocks" principle in code.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

# default location of the trained model relative to project root
_DEFAULT_MODEL = Path(__file__).resolve().parents[3] / "models" / "bottleneck_clf.joblib"


@lru_cache(maxsize=1)
def _load(model_path: str):
    """Load the classifier once. Returns None if unavailable."""
    try:
        from .model import BottleneckClassifier
        p = Path(model_path)
        if not p.exists():
            return None
        return BottleneckClassifier.load(str(p))
    except Exception:
        return None


def predict_bottleneck(stats: dict[str, float],
                       model_path: str | None = None) -> dict | None:
    """
    stats keys: cpu_pct, gpu_pct, vram_pct, gpu_temp_c, fps
    Returns {bottleneck, confidence, probabilities} or None if no model.
    """
    clf = _load(str(model_path or _DEFAULT_MODEL))
    if clf is None:
        return None
    feats = {
        "cpu_pct": stats.get("cpu_pct", 0.0) or 0.0,
        "gpu_pct": stats.get("gpu_util_pct", stats.get("gpu_pct", 0.0)) or 0.0,
        "vram_pct": stats.get("vram_pct", 0.0) or 0.0,
        "gpu_temp_c": stats.get("gpu_temp_c", 60.0) or 60.0,
        "fps": stats.get("fps", 60.0) or 60.0,
    }
    try:
        return clf.predict(feats)
    except Exception:
        return None
