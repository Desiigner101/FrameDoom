"""
Tests for the live FPS reader's math (framedoom.core.fps).

We don't launch PresentMon here; we inject a known frame-time stream straight
into the reader's internal buffer and assert the computed FPS. These lock in two
real bugs we hit against live GTA 6 + VODKA:

  1. Frame-generation / DLSS presents frames in pairs (a real frame + a sub-5ms
     "companion"). Counting every present doubles the FPS. The companion filter
     must drop the sub-threshold presents.
  2. A single big stutter (texture streaming while VRAM-limited) must NOT crater
     the reading. An earlier mean-based build showed 9 FPS when the real rate was
     ~26. The median + outlier trim keeps the number steady.
"""

from __future__ import annotations

import time

from framedoom.core.fps import COMPANION_MS, FpsReader


def _load(reader: FpsReader, ms_values: list[float]) -> None:
    """Inject frame-time samples as if PresentMon had streamed them just now."""
    now = time.time()
    with reader._lock:  # noqa: SLF001 - white-box test of internal buffer
        for ms in ms_values:
            reader._frames.append((now, ms))  # noqa: SLF001


def test_companion_frames_do_not_double_fps() -> None:
    """DLSS 2x pattern: alternating ~0.6ms companion + ~34ms real frame -> ~29 FPS,
    not ~57. The sub-5ms companions must be filtered out."""
    r = FpsReader()
    stream: list[float] = []
    for _ in range(80):
        stream.append(0.6)   # generated companion frame (sub-threshold)
        stream.append(34.0)  # real rendered frame (~29 FPS)
    _load(r, stream)
    fps = r.fps()
    assert fps is not None
    # real cadence is 1000/34 ~= 29.4; must be near that, never ~57
    assert 27.0 <= fps <= 32.0, f"expected ~29 FPS, got {fps}"


def test_single_big_stutter_does_not_crater_fps() -> None:
    """One 400ms hitch in a ~29 FPS stream must not drag the reading to single
    digits. This is the '9 FPS' regression: median + trim keeps it steady."""
    r = FpsReader()
    stream = [34.0] * 60 + [400.0]  # steady ~29 FPS plus one monster stutter
    _load(r, stream)
    fps = r.fps()
    assert fps is not None
    assert fps >= 25.0, f"stutter tanked the reading to {fps} FPS"


def test_returns_none_without_enough_real_frames() -> None:
    """Too few real frames -> None, so the UI shows '--' instead of a bad guess."""
    r = FpsReader()
    _load(r, [0.6, 0.6, 0.6, 34.0])  # only one real frame after filtering
    assert r.fps() is None


def test_companion_threshold_constant() -> None:
    """The companion threshold stays at the validated 5ms boundary."""
    assert COMPANION_MS == 5.0
