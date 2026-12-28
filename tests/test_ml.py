"""
Tests for the ML pipeline (synthetic dataset -> classifier -> inference bridge).

numpy / sklearn are optional at runtime (the core package works without them),
so these tests SKIP cleanly when those libraries are absent. That keeps CI green
on a minimal install while still exercising the full ML path when deps exist.
"""

from __future__ import annotations

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("sklearn")

from framedoom.ml.dataset import FEATURES, LABELS, make_synthetic
from framedoom.ml.model import BottleneckClassifier


def test_make_synthetic_shapes_and_labels():
    ds = make_synthetic(n=500, seed=0)
    assert ds.X.shape == (500, len(FEATURES))
    assert ds.y.shape == (500,)
    assert ds.feature_names == FEATURES
    assert ds.label_names == LABELS
    # every label index is valid
    assert ds.y.min() >= 0 and ds.y.max() < len(LABELS)


def test_make_synthetic_is_reproducible():
    a = make_synthetic(n=300, seed=7)
    b = make_synthetic(n=300, seed=7)
    assert np.array_equal(a.X, b.X)
    assert np.array_equal(a.y, b.y)


def test_classifier_trains_and_predicts():
    ds = make_synthetic(n=2000, seed=1)
    clf = BottleneckClassifier()
    report = clf.train(ds)
    assert report is not None
    # synthetic classes are well separated; training should fit strongly
    assert report.accuracy > 0.8
    assert report.n_train > 0 and report.n_test > 0

    # a clear VRAM-ceiling sample should classify as VRAM_LIMITED
    out = clf.predict({
        "cpu_pct": 55, "gpu_pct": 85, "vram_pct": 98,
        "gpu_temp_c": 70, "fps": 40,
    })
    assert out["bottleneck"] == "VRAM_LIMITED"
    assert 0.0 <= out["confidence"] <= 1.0


def test_classifier_save_load_roundtrip(tmp_path):
    ds = make_synthetic(n=1000, seed=2)
    clf = BottleneckClassifier()
    clf.train(ds)
    # save() takes a DIRECTORY and returns the written .joblib path
    saved_path = clf.save(str(tmp_path))
    from pathlib import Path
    assert Path(saved_path).exists()

    loaded = BottleneckClassifier.load(saved_path)
    sample = {"cpu_pct": 96, "gpu_pct": 55, "vram_pct": 60,
              "gpu_temp_c": 66, "fps": 60}
    assert loaded.predict(sample)["bottleneck"] == clf.predict(sample)["bottleneck"]


def test_infer_bridge_returns_none_without_model(tmp_path):
    """The inference bridge must fall back to None (not crash) if no model file."""
    from framedoom.ml.infer import predict_bottleneck
    missing = tmp_path / "does_not_exist.joblib"
    assert predict_bottleneck({"cpu_pct": 50}, model_path=str(missing)) is None
