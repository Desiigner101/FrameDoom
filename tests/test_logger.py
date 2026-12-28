"""
Tests for the ML telemetry logger (the real-data foundation).

Pure stdlib (no numpy/sklearn), so these always run in CI.
"""

from __future__ import annotations

import time

from framedoom.core import Sample, analyze
from framedoom.ml.logger import LOG_COLUMNS, SessionLogger


def _sample(**over) -> Sample:
    base = dict(
        ts=time.time(), cpu_pct=60.0, ram_used_gb=16.0, ram_total_gb=32.0,
        gpu_name="Test GPU", gpu_util_pct=91.0, vram_used_gb=7.3,
        vram_total_gb=8.0, gpu_temp_c=57.0, gpu_power_w=87.0,
        gpu_clock_mhz=2805.0,
    )
    base.update(over)
    return Sample(**base)


def test_logger_writes_header_and_rows(tmp_path):
    path = tmp_path / "sessions.csv"
    log = SessionLogger(path=path, game="GTA 6")
    s = _sample()
    diag = analyze([s] * 8, use_ml=False, fps=28)
    for _ in range(3):
        log.record(s, fps=28.0, diagnosis=diag)
    log.close()

    assert log.rows_written == 3
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[0].split(",") == LOG_COLUMNS      # header
    assert len(lines) == 4                           # header + 3 rows
    assert "GTA 6" in lines[1]
    assert "VRAM-limited" in lines[1]               # the weak label


def test_logger_appends_across_sessions(tmp_path):
    path = tmp_path / "sessions.csv"
    s = _sample()
    diag = analyze([s] * 8, use_ml=False, fps=30)

    log1 = SessionLogger(path=path, game="A")
    log1.record(s, fps=30, diagnosis=diag)
    log1.close()

    log2 = SessionLogger(path=path, game="B")
    log2.record(s, fps=30, diagnosis=diag)
    log2.close()

    lines = path.read_text(encoding="utf-8").splitlines()
    # one header + two data rows (second session appended, not re-headered)
    assert len(lines) == 3
    assert lines.count(",".join(LOG_COLUMNS)) == 1


def test_logger_disabled_writes_nothing(tmp_path):
    path = tmp_path / "sessions.csv"
    log = SessionLogger(path=path, game="X", enabled=False)
    log.record(_sample(), fps=60, diagnosis=None)
    log.close()
    assert log.rows_written == 0
    assert not path.exists()


def test_logger_tolerates_missing_fields(tmp_path):
    path = tmp_path / "sessions.csv"
    log = SessionLogger(path=path, game="")
    s = _sample(gpu_util_pct=None, vram_used_gb=None, vram_total_gb=None,
               gpu_temp_c=None, gpu_power_w=None, gpu_clock_mhz=None)
    log.record(s, fps=None, diagnosis=None)
    log.close()
    assert log.rows_written == 1  # must not crash on None fields
