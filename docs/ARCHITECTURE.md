# FrameDoom Architecture

This document describes how FrameDoom is put together, the design principles behind it, and how the ML model augments the rule-based baseline.

---

## Overview

FrameDoom is a thin, layered pipeline. Each stage has one job and hands a clean object to the next.

```
   +------------------+      +------------------+      +------------------+
   |   1. MONITOR     |      |   2. ANALYZER    |      |    3. ADVISE     |
   |                  |      |                  |      |                  |
   |  HardwareMonitor | ---> |    analyze()     | ---> |   Diagnosis +    |
   |  NVML + psutil   |      |  rules (+ ML)    |      |   ranked Fixes   |
   |                  |      |                  |      |                  |
   |  -> Sample       |      |  window of       |      |  shown by the    |
   |                  |      |  Samples         |      |  CLI / GUI       |
   +------------------+      +------------------+      +------------------+
          ^                          ^                          |
          |                          |                          v
      slow poll              rolling window               +-----------+
     (default 1.0s)          (default 6 samples)          |   USER    |
                                                          +-----------+
```

---

## Stage 1: Monitor

**File:** `src/framedoom/core/monitor.py`

`HardwareMonitor` produces a `Sample`, one point-in-time snapshot of the system:

- **CPU and RAM** come from `psutil`, which is cross-platform and cheap.
- **GPU, VRAM, temperature, power and clocks** come from **NVML** (the NVIDIA Management Library, the same API behind `nvidia-smi`), through the `pynvml` bindings.

Key properties:

- `Sample` is a dataclass. `vram_pct` is a derived property, and `as_dict()` flattens it for logging or future data capture.
- GPU fields are all `Optional`. If there is no NVIDIA GPU, or the driver does not match, the monitor degrades gracefully to CPU and RAM only rather than crashing.
- Each GPU read that can fail on some cards (temperature, power, clock) is wrapped so a transient failure drops that one field for that tick instead of losing the whole sample.
- `stream(interval)` yields a sample forever on a fixed cadence. `close()` shuts NVML down cleanly.

---

## Stage 2: Analyzer

**File:** `src/framedoom/core/analyzer.py`

`analyze(window)` takes a short list of recent `Sample` objects, averages the key metrics, and returns a `Diagnosis`.

Working on a **window** rather than a single sample is deliberate. Game performance is spiky, and one loading hitch should not change the verdict. Averaging the last several seconds smooths that out.

The engine checks bottlenecks in priority order:

1. **VRAM-limited.** VRAM at or above the critical threshold. This is first because, on 8 GB cards, VRAM overflow spilling into system RAM is the number one cause of stutter.
2. **Thermal-throttling.** GPU temperature high enough to drop clocks.
3. **GPU-bound.** GPU pinned near 100% while the CPU has headroom.
4. **CPU-bound.** CPU maxed while the GPU has slack.
5. **Balanced / healthy.** Nothing is pinned.

Each branch returns a `Diagnosis` with:

- `bottleneck`: the category (`Bottleneck` enum)
- `confidence`: a coarse 0 to 1 estimate
- `summary`: a one-line plain-language verdict
- `fixes`: a ranked list of `Fix` objects, each with a title, a reason, an expected impact, and a severity
- `stats`: the averaged numbers the verdict was based on, kept for transparency and as ML features later

The thresholds (`VRAM_CRIT`, `GPU_HOT`, `GPU_BUSY`, and so on) live at the top of the file as named constants, so they are easy to read, tune, and later learn.

---

## Stage 3: Advise

**File:** `src/framedoom/cli.py`

The CLI is the first front end. It:

- prints a compact one-line sample readout every tick,
- prints a full diagnosis once a window has filled and periodically after that,
- supports `--once`, `--interval` and `--window`.

The CLI only formats and displays what the analyzer returns. It holds no diagnostic logic of its own, which keeps the engine reusable by a future GUI, the `.exe`, or a mobile companion without rewriting anything.

---

## Lightweight design principles

The core rule is that FrameDoom must never hurt the performance it is measuring.

- **Read, do not hook.** It reads existing OS and driver counters. It never injects into or renders alongside the game.
- **Poll slowly.** Default sampling is once per second, not per frame.
- **No heavy work in the hot path.** Sampling is a handful of cheap counter reads. Averaging happens only when a diagnosis is produced, over a small window.
- **Fail soft.** Missing hardware or a flaky read never takes the tool down.

The result is a typical cost well under 1 to 2% of one CPU core and roughly 0% GPU.

---

## How the ML model augments the rules

**Location (phase 2):** `src/framedoom/ml/`

The rule-based analyzer is the baseline, and it stays. The ML model is a layer on top, not a replacement:

- **Rules as features.** The averaged stats and the rule verdict become inputs to the model, so the model starts from a strong, human-understandable signal.
- **Bottleneck classifier.** Trained on real GPU benchmark data to refine the coarse thresholds, catching mixed or borderline cases the fixed cutoffs miss.
- **FPS-gain predictor.** Estimates how many frames each suggested fix is actually likely to return, so advice can be ranked by real expected payoff instead of a hand-set severity.
- **Explainability.** SHAP exposes why the model reached each prediction, which keeps the tool honest and teachable rather than a black box.
- **Safe fallback.** If the model is missing or unsure, FrameDoom falls back to the rule-based verdict. It always has a sensible answer.

This split keeps FrameDoom trustworthy from day one while leaving a clear path to make it smarter over time.
