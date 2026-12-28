"""
Smoke tests for FrameDoom.

Goal: prove the package imports and the rule-based analyzer runs end-to-end
and returns a well-formed Diagnosis without crashing. These are intentionally
light - they don't touch real hardware (no NVML / GPU required).

Run with:
    pytest
    # or, without an install:
    PYTHONPATH=src pytest
"""

from __future__ import annotations

import framedoom
from framedoom.core import Bottleneck, Diagnosis, Sample, analyze


def _make_sample(**overrides) -> Sample:
    """Build a Sample with sane defaults, overriding individual fields."""
    base = dict(
        ts=0.0,
        cpu_pct=30.0,
        ram_used_gb=8.0,
        ram_total_gb=32.0,
        gpu_name="Test GPU",
        gpu_util_pct=40.0,
        vram_used_gb=4.0,
        vram_total_gb=8.0,
        gpu_temp_c=60.0,
        gpu_power_w=120.0,
        gpu_clock_mhz=1800.0,
    )
    base.update(overrides)
    return Sample(**base)


def test_package_has_version():
    assert isinstance(framedoom.__version__, str)
    assert framedoom.__version__


def test_analyze_empty_window_returns_unknown():
    """An empty window must not crash; it returns an UNKNOWN diagnosis."""
    d = analyze([])
    assert isinstance(d, Diagnosis)
    assert d.bottleneck is Bottleneck.UNKNOWN
    assert d.confidence == 0.0
    assert d.fixes == []
    assert d.stats == {}


def test_analyze_healthy_window_returns_diagnosis():
    """A normal, low-load window should return a valid Diagnosis."""
    window = [_make_sample() for _ in range(6)]
    d = analyze(window)

    assert isinstance(d, Diagnosis)
    assert isinstance(d.bottleneck, Bottleneck)
    assert 0.0 <= d.confidence <= 1.0
    assert isinstance(d.summary, str) and d.summary
    assert isinstance(d.fixes, list)
    assert isinstance(d.stats, dict)
    # Low-load defaults should read as balanced / healthy.
    assert d.bottleneck is Bottleneck.BALANCED


def test_analyze_vram_pinned_is_vram_limited():
    """VRAM at the ceiling should be flagged as VRAM-limited with fixes."""
    window = [_make_sample(vram_used_gb=7.8, vram_total_gb=8.0) for _ in range(6)]
    d = analyze(window)

    assert d.bottleneck is Bottleneck.VRAM_LIMITED
    assert d.fixes, "expected at least one suggested fix"
    assert all(hasattr(f, "title") and hasattr(f, "severity") for f in d.fixes)


def test_analyze_tolerates_missing_gpu_fields():
    """CPU/RAM-only samples (no GPU data) must still return a Diagnosis."""
    window = [
        _make_sample(
            gpu_name=None,
            gpu_util_pct=None,
            vram_used_gb=None,
            vram_total_gb=None,
            gpu_temp_c=None,
            gpu_power_w=None,
            gpu_clock_mhz=None,
        )
        for _ in range(6)
    ]
    d = analyze(window)
    assert isinstance(d, Diagnosis)
    assert isinstance(d.bottleneck, Bottleneck)
