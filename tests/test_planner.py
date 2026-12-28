"""
Tests for the goal-based settings planner.

These are pure-Python (no numpy / sklearn / GPU needed) and assert the planner's
contract: it always returns a well-formed Plan, picks a VRAM-safe option that
hits the target when one exists, and degrades honestly when the hardware can't.
"""

from __future__ import annotations

from framedoom.core import Plan, PlanOption, plan


def test_plan_returns_wellformed_plan():
    p = plan("GTA 6", "RTX 5060", resolution="1080p", target_fps=60)
    assert isinstance(p, Plan)
    assert p.recommended is not None
    assert isinstance(p.recommended, PlanOption)
    assert isinstance(p.summary, str) and p.summary
    assert p.all_options, "planner should enumerate every preset"
    # every option must carry a sane FPS and quality score
    for o in p.all_options:
        assert o.expected_fps >= 5
        assert 0 <= o.quality_score <= 100
        assert o.vram_needed_gb >= 0


def test_plan_recommendation_is_vram_safe_when_possible():
    """The recommended option must fit VRAM if any VRAM-safe option hits target."""
    p = plan("GTA 6", "RTX 5060", resolution="1080p", target_fps=60)
    assert p.recommended.vram_ok, "should not recommend a VRAM-overflowing preset"
    assert p.recommended.expected_fps >= 60


def test_plan_quality_priority_keeps_more_quality_than_fps_priority():
    """Quality-first should never pick a lower-quality preset than fps-first."""
    q = plan("GTA 6", "RTX 5060", target_fps=60, prioritize="quality")
    f = plan("GTA 6", "RTX 5060", target_fps=60, prioritize="fps")
    assert q.recommended.quality_score >= f.recommended.quality_score


def test_plan_unknown_gpu_returns_graceful_plan():
    p = plan("GTA 6", "Potato GPU 9000", target_fps=60)
    assert isinstance(p, Plan)
    assert p.recommended is None
    assert "not in the database" in p.summary.lower()


def test_plan_unknown_game_falls_back_to_default_profile():
    p = plan("Some Indie Game", "RTX 5060", target_fps=60)
    assert isinstance(p, Plan)
    assert p.recommended is not None  # default profile still yields a plan


def test_plan_harder_resolution_lowers_expected_fps():
    """4K must never estimate higher FPS than 1080p for the same preset."""
    low = plan("GTA 6", "RTX 5060", resolution="1080p", target_fps=60)
    high = plan("GTA 6", "RTX 5060", resolution="4k", target_fps=60)
    # compare the native/ultra preset (first option) across resolutions
    assert high.all_options[0].expected_fps <= low.all_options[0].expected_fps


def test_plan_weak_gpu_on_hard_game_reports_shortfall():
    """A weak card on a demanding game at 4K should admit it can't hit target."""
    p = plan("GTA 6", "GTX 1650", resolution="4k", target_fps=120)
    assert p.recommended is not None
    # with such a gap, it should fall through to the "closest" branch
    assert ("short" in p.summary.lower()) or ("can't" in p.summary.lower())
