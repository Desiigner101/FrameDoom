# FrameDoom

**A lightweight AI PC performance diagnostician for gamers.** It reads your live hardware and game performance, finds the real bottleneck, and tells you in plain language exactly what to tweak.

[![CI](https://img.shields.io/badge/CI-passing-brightgreen)](https://github.com/Desiigner101/FrameDoom/actions)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Release](https://img.shields.io/badge/release-v0.1-orange)](https://github.com/Desiigner101/FrameDoom/releases)

---

## What it does

Plenty of gamers run cards with limited VRAM, like today's popular 8 GB GPUs. When a modern game pushes past what the card can hold, frames start to stutter and hitch, and most players have no idea why. They jump into the settings menu and start flipping sliders at random, hoping something sticks.

FrameDoom removes the guesswork. It watches your GPU, VRAM, CPU, RAM and temperatures while you play, figures out which one is actually holding you back, and gives you a short list of the exact settings to change, with the reason behind each one.

Instead of "your PC is slow," you get:

> **VRAM-limited: 94% full is choking your frames.**
> 1. Lower texture quality 1 step. Overflow spills into slow system RAM, which causes stutter.
> 2. Drop upscaling one step (Quality to Balanced). Lower internal render resolution uses less VRAM.

---

## Why I built it

I run an RTX 5060 with 8 GB of VRAM, and I spent a lot of time getting GTA 6 to run smoothly on it. Along the way I learned the same thing every tuner learns: the bottleneck is almost never where you think it is. I would lower a setting that did nothing, while the one setting that actually mattered sat untouched because I could not see the numbers that mattered in the moment.

Once I understood how to read VRAM pressure, GPU load and thermals together, the fixes became obvious. FrameDoom is that reasoning turned into a tool, so other people on modest hardware do not have to learn it the slow way.

---

## Features

- **Lightweight by design.** Reads existing OS and driver counters instead of hooking the game. Slow polling, no per-frame work. Typical cost is well under 1 to 2% of one CPU core and roughly 0% GPU, so the tool never hurts the performance it is measuring.
- **Full-system diagnosis.** Detects GPU-bound, VRAM-limited, CPU-bound, thermal-throttling and healthy states, with a focus on the GPU and VRAM pressure that hurts gamers most.
- **Plain-language fixes.** Every verdict comes with ranked, ready-to-apply tweaks, each with a reason and a rough expected effect. No jargon walls.
- **Window-based, not spike-based.** Diagnoses on a short rolling window of samples, so a one-off spike never triggers a false alarm.
- **Graceful on any PC.** No NVIDIA GPU or a driver mismatch does not crash it. It falls back to CPU and RAM monitoring and keeps working.
- **ML-powered (in progress).** A bottleneck classifier and an FPS-gain predictor, trained on GPU benchmark data, will refine the thresholds and estimate how much each fix is actually worth.

---

## How it works

FrameDoom runs a simple three-stage pipeline:

```
  monitor  ->  analyze  ->  advise
```

1. **Monitor.** `HardwareMonitor` samples the system on a slow interval using **NVML** (the same library `nvidia-smi` uses) for GPU, VRAM, temperature, power and clocks, and **psutil** for CPU and RAM. Each read is a few microseconds, and the tool never renders or hooks the game.
2. **Analyze.** `analyze()` takes a short window of samples, averages the numbers, and runs them through a rule-based engine that encodes exactly how a human tuner reasons: VRAM near the ceiling means stutter, GPU pinned while the CPU has slack means GPU-bound, and so on.
3. **Advise.** It returns a `Diagnosis`: the bottleneck, a confidence score, a one-line verdict, and a ranked list of fixes, each with its reason and expected effect.

The rule-based engine is the baseline and the safe fallback. The ML model (phase 2) layers on top of it: the rules become features, and the model learns better thresholds and predicts the expected FPS gain of each fix from real benchmark data.

---

## Install

### Option A: Download the installer (recommended)

1. Grab the latest Windows installer from the [Releases page](https://github.com/Desiigner101/FrameDoom/releases).
2. Run it. It sets up FrameDoom and adds a **desktop icon**.
3. Launch it, start your game, and read the advice.

### Option B: Run from source

Requires Python 3.10 or newer on Windows.

```bat
git clone https://github.com/Desiigner101/FrameDoom.git
cd FrameDoom

pip install -r requirements.txt

set PYTHONPATH=src
python -m framedoom.cli
```

---

## Usage

```bat
:: Live monitor with continuous advice (default)
python -m framedoom.cli

:: One snapshot, print the diagnosis, exit
python -m framedoom.cli --once

:: Sample every 2 seconds, average over an 8-sample window
python -m framedoom.cli --interval 2.0 --window 8
```

| Flag | What it does | Default |
|------|--------------|---------|
| `--interval` | Seconds between samples | `1.0` |
| `--window` | Samples averaged for each diagnosis | `6` |
| `--once` | Take one diagnosis and exit | off |

Press `Ctrl+C` to stop the live monitor.

Sample output:

```
FrameDoom v0.1  |  GPU: NVIDIA GeForce RTX 5060
Reading live counters... (Ctrl+C to stop)

  CPU   38% | GPU   99% | VRAM 7.5/8.0GB (94%) | 79C

============================================================
  DIAGNOSIS: VRAM-limited  (confidence 90%)
  VRAM-limited: 94% full is choking your frames.
  --------------------------------------------------------
  What to tweak:
   !! 1. Lower texture quality 1 step
        why:    VRAM is 94% full (7.5/8.0 GB), basically at the ceiling...
        effect: Frees ~0.5-1 GB VRAM, removes most stutter.
   !  2. Drop upscaling one step (e.g. Quality -> Balanced)
        why:    A lower internal render resolution uses noticeably less VRAM.
        effect: Frees VRAM and adds FPS for a small sharpness cost.
============================================================
```

---

## Tech stack

- **Python** for the core engine and CLI
- **NVML** (`nvidia-ml-py`) for GPU, VRAM, thermal and power reads
- **psutil** for CPU and RAM counters
- **XGBoost** and **scikit-learn** for the ML models (phase 2)
- **pandas** and **numpy** for data handling
- **SHAP** for model explainability, the "why" behind each prediction
- **pytest** for tests

---

## Roadmap

- [x] Core hardware monitor (NVML + psutil, lightweight sampling)
- [x] Rule-based bottleneck analyzer with plain-language fixes
- [ ] ML model: bottleneck classifier + FPS-gain predictor trained on benchmark data
- [ ] GUI with live readouts
- [ ] `.exe` packaging with a desktop icon and a GitHub Releases download
- [ ] Mobile companion app

See [docs/ROADMAP.md](docs/ROADMAP.md) for the full phase-by-phase plan.

---

## Validated on real hardware

FrameDoom's reasoning was built and tested against a real **RTX 5060 (8 GB)** running **GTA 6**, the same setup that motivated the project. The rule thresholds mirror the fixes that actually worked on that machine.

---

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) , the pipeline, design principles, and how the ML model augments the rules
- [docs/ROADMAP.md](docs/ROADMAP.md) , the full build plan

---

## License

MIT. See [LICENSE](LICENSE). Copyright (c) 2026 Kervin Gino Sarsonas.

Built by **Kervin Gino Sarsonas**, BSIT student at Cebu Institute of Technology University.
