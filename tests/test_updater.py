"""
Tests for the in-app updater's pure logic (no network).

check_for_update / download_update / apply_update all hit the network or the
filesystem, so they're exercised manually; here we lock down the version-compare
and frozen-detection logic that decides WHETHER to offer an update.
"""

from __future__ import annotations

from framedoom.core import updater


def test_parse_version_handles_common_forms():
    assert updater._parse_version("v1.2.3") == (1, 2, 3)
    assert updater._parse_version("1.2.3") == (1, 2, 3)
    assert updater._parse_version("V0.1") == (0, 1, 0)
    assert updater._parse_version("2") == (2, 0, 0)


def test_version_ordering():
    p = updater._parse_version
    assert p("0.2.0") > p("0.1.0")
    assert p("1.0.0") > p("0.9.9")
    assert p("1.2.10") > p("1.2.9")
    assert not (p("0.1.0") > p("0.1.0"))  # equal is not newer


def test_is_frozen_false_from_source():
    # running the test suite from source, never a packaged exe
    assert updater.is_frozen() is False


def test_apply_update_refuses_when_not_frozen(tmp_path):
    # must never try to swap files when running from source
    fake = tmp_path / "new.exe"
    fake.write_bytes(b"MZ")
    assert updater.apply_update(fake) is False


def test_releases_page_points_at_repo():
    url = updater.releases_page()
    assert "Desiigner101/FrameDoom" in url
    assert url.startswith("https://github.com/")
